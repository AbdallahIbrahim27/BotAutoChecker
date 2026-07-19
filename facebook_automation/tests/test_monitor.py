"""Tests for reply detection.

The in-page JavaScript needs a real browser, so these tests drive
:class:`ReplyMonitor` against a fake page that returns the payload the JS would
produce. That covers the Python-side contract: which bubbles count as new, and
what happens when the reader reports the read is untrustworthy.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List


import config
from monitor import ReplyMonitor


class FakePage:
    """Stands in for a Playwright ``Page``, returning a canned evaluate payload."""

    def __init__(self, payload: Any, raises: Exception | None = None) -> None:
        self.payload = payload
        self.raises = raises
        self.calls = 0

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        return self.payload


def ok_payload(bubbles: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"ok": True, "reason": "", "bubbles": bubbles}


def bubble(text: str, incoming: bool, top: int = 0) -> Dict[str, Any]:
    return {"text": text, "incoming": incoming, "top": top}


def monitor_for(payload: Any, log: logging.Logger, raises=None) -> ReplyMonitor:
    return ReplyMonitor(FakePage(payload, raises), log)   # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Baseline snapshot
# ---------------------------------------------------------------------------
async def test_snapshot_returns_only_incoming(log: logging.Logger) -> None:
    monitor = monitor_for(
        ok_payload([
            bubble("automated greeting", True, 10),
            bubble("my question", False, 20),
        ]),
        log,
    )
    assert await monitor.incoming_snapshot() == ["automated greeting"]


# ---------------------------------------------------------------------------
# Reply detection
# ---------------------------------------------------------------------------
async def test_new_incoming_message_is_a_reply(log: logging.Logger) -> None:
    monitor = monitor_for(
        ok_payload([
            bubble("automated greeting", True, 10),
            bubble("my question", False, 20),
            bubble("Tuition fees are 100k", True, 30),
        ]),
        log,
    )
    assert await monitor.detect_reply(["automated greeting"]) == "Tuition fees are 100k"


async def test_baseline_greeting_is_not_a_reply(log: logging.Logger) -> None:
    """Pages show an automated greeting on open; it must not count as an answer."""
    monitor = monitor_for(
        ok_payload([bubble("automated greeting", True, 10), bubble("q", False, 20)]),
        log,
    )
    assert await monitor.detect_reply(["automated greeting"]) is None


async def test_outgoing_messages_are_never_replies(log: logging.Logger) -> None:
    monitor = monitor_for(ok_payload([bubble("my own question", False, 10)]), log)
    assert await monitor.detect_reply([]) is None


async def test_most_recent_reply_is_returned(log: logging.Logger) -> None:
    monitor = monitor_for(
        ok_payload([
            bubble("first answer", True, 10),
            bubble("second answer", True, 20),
        ]),
        log,
    )
    assert await monitor.detect_reply([]) == "second answer"


async def test_repeated_text_beyond_baseline_count_is_detected(
    log: logging.Logger,
) -> None:
    """M6: a page repeating an earlier line verbatim is still a new reply.

    Set-membership comparison treated the second occurrence as 'already seen'
    and reported no reply, so a bot answering the same question the same way
    twice looked dead the second time.
    """
    monitor = monitor_for(
        ok_payload([
            bubble("Will calling you", True, 10),
            bubble("Will calling you", True, 30),
        ]),
        log,
    )
    assert await monitor.detect_reply(["Will calling you"]) == "Will calling you"


async def test_baseline_multiplicity_is_respected(log: logging.Logger) -> None:
    """Two baseline copies plus two present copies means nothing new."""
    monitor = monitor_for(
        ok_payload([
            bubble("hello", True, 10),
            bubble("hello", True, 20),
        ]),
        log,
    )
    assert await monitor.detect_reply(["hello", "hello"]) is None


async def test_comparison_tolerates_whitespace_and_case(log: logging.Logger) -> None:
    monitor = monitor_for(ok_payload([bubble("  HELLO   there ", True, 10)]), log)
    assert await monitor.detect_reply(["hello there"]) is None


async def test_reply_text_is_flattened_to_one_line(log: logging.Logger) -> None:
    monitor = monitor_for(
        ok_payload([bubble("line one\n\n  line two  \nline three", True, 10)]), log
    )
    assert await monitor.detect_reply([]) == "line one line two line three"


# ---------------------------------------------------------------------------
# M6: untrustworthy reads are rejected, loudly
# ---------------------------------------------------------------------------
async def test_rejected_read_returns_nothing_and_warns(
    log: logging.Logger, caplog
) -> None:
    """A layout change must produce a warning, not UI chrome logged as a reply."""
    logger = logging.getLogger("monitor_reject")
    logger.propagate = True
    monitor = monitor_for(
        {"ok": False, "reason": "composer is 40px wide", "bubbles": []}, logger
    )
    with caplog.at_level(logging.WARNING, logger="monitor_reject"):
        assert await monitor.read_bubbles() == []
        assert await monitor.detect_reply([]) is None
    assert any("composer is 40px wide" in r.getMessage() for r in caplog.records)


async def test_evaluate_failure_is_tolerated(log: logging.Logger) -> None:
    monitor = monitor_for(None, log, raises=RuntimeError("execution context destroyed"))
    assert await monitor.read_bubbles() == []
    assert await monitor.detect_reply([]) is None


async def test_malformed_payload_is_tolerated(log: logging.Logger) -> None:
    assert await monitor_for("not a dict", log).read_bubbles() == []
    assert await monitor_for(None, log).read_bubbles() == []


async def test_limits_are_passed_to_the_page(log: logging.Logger) -> None:
    """The sanity thresholds must reach the in-page reader to have any effect."""
    captured: Dict[str, Any] = {}

    class CapturingPage:
        async def evaluate(self, script: str, arg: Any = None) -> Any:
            captured.update(arg or {})
            return ok_payload([])

    monitor = ReplyMonitor(CapturingPage(), log)   # type: ignore[arg-type]
    await monitor.read_bubbles()
    assert captured["minComposerWidth"] == config.MIN_COMPOSER_WIDTH
    assert captured["maxBubbles"] == config.MAX_PLAUSIBLE_BUBBLES


def test_shared_javascript_is_used_by_both_readers() -> None:
    """M7: diagnose must run the same traversal as production, not a copy."""
    from monitor import DUMP_JS, _READ_BUBBLES_JS, _TRAVERSAL_JS

    assert _TRAVERSAL_JS in _READ_BUBBLES_JS
    assert _TRAVERSAL_JS in DUMP_JS
