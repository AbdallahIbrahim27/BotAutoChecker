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
from monitor import Baseline, ReplyMonitor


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
    snapshot = await monitor.incoming_snapshot()
    assert snapshot.texts == ["automated greeting"]
    assert snapshot.trusted is True


async def test_snapshot_of_a_rejected_read_is_marked_untrusted(
    log: logging.Logger,
) -> None:
    """An empty snapshot must not be able to masquerade as an empty thread."""
    monitor = monitor_for(
        {"ok": False, "reason": "composer not found", "bubbles": []}, log)
    snapshot = await monitor.incoming_snapshot()
    assert snapshot.texts == []
    assert snapshot.trusted is False


# ---------------------------------------------------------------------------
# Position, not history: the phantom-reply regression
# ---------------------------------------------------------------------------
async def test_thread_history_is_not_a_reply_when_the_baseline_came_back_empty(
    log: logging.Logger,
) -> None:
    """The Dar El Tarbiah bug, reproduced exactly.

    The pre-send read returned nothing because the thread had not rendered yet.
    Every message already in the conversation then looked new, and the newest of
    them - a school's contact details from three days earlier - was logged as an
    18-second reply, giving a silent page a 100% reply rate on the dashboard.
    """
    monitor = monitor_for(
        ok_payload([
            bubble("For inquiries, Kindly call: 01144448207", True, 10),
            bubble("Hello, tell me about the American section", False, 20),
            bubble("What are the tuition fees for the next academic year?", False, 30),
            bubble("Hello, tell me about the American section", False, 40),
        ]),
        log,
    )
    empty_baseline = Baseline(
        texts=[], trusted=False,
        sent_text="Hello, tell me about the American section")
    assert await monitor.detect_reply(empty_baseline) is None


async def test_a_message_below_our_own_is_a_reply(log: logging.Logger) -> None:
    monitor = monitor_for(
        ok_payload([
            bubble("old page message", True, 10),
            bubble("my question", False, 20),
            bubble("the actual answer", True, 30),
        ]),
        log,
    )
    baseline = Baseline(texts=[], trusted=False, sent_text="my question")
    assert await monitor.detect_reply(baseline) == "the actual answer"


async def test_the_last_send_anchors_when_the_same_text_was_sent_before(
    log: logging.Logger,
) -> None:
    """Each cycle re-sends the same message, so identical outgoing bubbles pile up.

    Anchoring on the first would treat the previous cycle's answer as this
    cycle's, reporting a reply that never came.
    """
    monitor = monitor_for(
        ok_payload([
            bubble("tell me about the IGCSE section", False, 10),
            bubble("Our IGCSE section follows the British system", True, 20),
            bubble("tell me about the IGCSE section", False, 30),
        ]),
        log,
    )
    baseline = Baseline(
        texts=[], trusted=False, sent_text="tell me about the IGCSE section")
    assert await monitor.detect_reply(baseline) is None


async def test_position_beats_a_baseline_that_would_cancel_a_real_reply(
    log: logging.Logger,
) -> None:
    """A page may answer with the exact words it used before we sent."""
    monitor = monitor_for(
        ok_payload([
            bubble("How can I help?", True, 10),
            bubble("my question", False, 20),
            bubble("How can I help?", True, 30),
        ]),
        log,
    )
    baseline = Baseline(texts=["How can I help?"], sent_text="my question")
    assert await monitor.detect_reply(baseline) == "How can I help?"


async def test_unanchored_untrusted_baseline_refuses_to_guess(
    log: logging.Logger,
) -> None:
    """No anchor and no reliable baseline: report nothing, do not invent."""
    monitor = monitor_for(ok_payload([bubble("some page message", True, 10)]), log)
    baseline = Baseline(texts=[], trusted=False, sent_text="never rendered")
    assert await monitor.detect_reply(baseline) is None


async def test_unanchored_but_trusted_baseline_still_detects(
    log: logging.Logger,
) -> None:
    """Falling back is fine when the pre-send read actually succeeded."""
    monitor = monitor_for(ok_payload([bubble("a new answer", True, 10)]), log)
    baseline = Baseline(texts=[], trusted=True, sent_text="not in the thread")
    assert await monitor.detect_reply(baseline) == "a new answer"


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
