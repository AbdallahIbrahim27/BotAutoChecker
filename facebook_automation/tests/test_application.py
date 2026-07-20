"""Integration tests for the orchestration flow, with the browser faked out.

These drive the real :class:`main.Application` methods and substitute only the
Playwright-facing collaborators, so the wiring that H1 (duplicate sends), H2
(reply accounting) and H3 (failure alerts) depend on is exercised for real.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

import pytest

import config
import main
import utils
from health import PageHealth
from logger import HistoryLogger, RepliesLogger
from rotation import MessageRotation
from utils import PageTarget, StatsTracker

TARGET = PageTarget(name="MSA Page", url="https://www.messenger.com/t/1")


class FakeMessenger:
    """Records sends and can simulate a blocked conversation."""

    def __init__(self, block_reason: Optional[str] = None) -> None:
        self.block_reason = block_reason
        self.sent: List[str] = []
        self.opened: List[str] = []

    async def open_conversation(self, url: str) -> None:
        self.opened.append(url)

    async def detect_block(self) -> Optional[str]:
        return self.block_reason

    async def send_message(self, text: str) -> None:
        self.sent.append(text)


class FakeMonitor:
    """Returns a scripted reply after a configurable number of polls."""

    def __init__(self, reply: Optional[str] = None, after_polls: int = 1) -> None:
        self.reply = reply
        self.after_polls = after_polls
        self.polls = 0

    async def incoming_snapshot(self) -> List[str]:
        return ["automated greeting"]

    async def detect_reply(self, baseline: List[str]) -> Optional[str]:
        self.polls += 1
        if self.reply is not None and self.polls >= self.after_polls:
            return self.reply
        return None


class FakeNotifier:
    def __init__(self) -> None:
        self.replies: List[tuple] = []
        self.alerts: List[tuple] = []

    async def notify_reply(self, page_name: str, reply_text: str) -> None:
        self.replies.append((page_name, reply_text))

    async def notify_alert(self, title: str, message: str) -> None:
        self.alerts.append((title, message))


@pytest.fixture
def app(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> main.Application:
    """A real Application with logging, stats and notifications sandboxed."""
    monkeypatch.setattr(config, "WAIT_REPLY", 1)
    monkeypatch.setattr(config, "REPLY_POLL_INTERVAL", 0)

    instance = main.Application.__new__(main.Application)
    instance._log = logging.getLogger("app_test")
    instance._log.handlers = [logging.NullHandler()]
    instance._log.propagate = False
    instance._history = HistoryLogger(config.HISTORY_CSV)
    instance._replies = RepliesLogger(config.REPLIES_CSV)
    instance._notifier = FakeNotifier()
    instance._stats = StatsTracker()
    instance._health = PageHealth(threshold=2)
    instance._pages = [TARGET]
    instance._rotation = MessageRotation({"default": ["q1", "q2"]})
    instance._session = None
    instance._context = None
    instance._page = object()          # non-None; never touched by these paths
    return instance


def install(app: main.Application, messenger: FakeMessenger, monitor: FakeMonitor) -> None:
    """Point Application's per-page collaborators at the fakes."""
    async def open_and_send(target, message):
        started = utils.monotonic()
        await messenger.open_conversation(target.url)
        block = await messenger.detect_block()
        if block is not None:
            return main.SendResult(started=started, baseline=[], skip_reason=block)
        baseline = await monitor.incoming_snapshot()
        await messenger.send_message(message)
        return main.SendResult(started=started, baseline=baseline)

    app._open_and_send = open_and_send                       # type: ignore[assignment]
    app._browser_is_dead = lambda exc: False                 # type: ignore[assignment]
    # *args absorbs the platform now passed as a third argument. Kept loose on
    # purpose: this double exists to stand in for the monitor, not to pin the
    # constructor's arity, and a strict signature here would break every
    # integration test the next time a collaborator gains a parameter.
    main.ReplyMonitor = lambda *args, **kwargs: monitor       # type: ignore[assignment]


@pytest.fixture(autouse=True)
def restore_monitor():
    original = main.ReplyMonitor
    yield
    main.ReplyMonitor = original


# ---------------------------------------------------------------------------
# H1: exactly one send per page per cycle
# ---------------------------------------------------------------------------
async def test_reply_path_sends_once_and_records_everything(app) -> None:
    messenger, monitor = FakeMessenger(), FakeMonitor(reply="Fees are 100k")
    install(app, messenger, monitor)

    await app._process_page(TARGET, "q1")

    assert messenger.sent == ["q1"]
    assert app._stats.sent == 1
    assert app._stats.replies == 1
    assert app._notifier.replies == [("MSA Page", "Fees are 100k")]
    assert "Fees are 100k" in config.REPLIES_CSV.read_text(encoding="utf-8")
    assert "Fees are 100k" in config.HISTORY_CSV.read_text(encoding="utf-8")


async def test_history_write_failure_does_not_resend(app, monkeypatch) -> None:
    """H1's concrete trigger: a locked CSV must not cause a duplicate message."""
    messenger, monitor = FakeMessenger(), FakeMonitor(reply="hello")
    install(app, messenger, monitor)
    monkeypatch.setattr(
        app._history, "log",
        lambda *a, **k: (_ for _ in ()).throw(PermissionError("locked by Excel")),
    )

    with pytest.raises(PermissionError):
        await app._process_page(TARGET, "q1")

    assert messenger.sent == ["q1"]     # exactly one send, not three


async def test_repeated_identical_reply_counts_every_time(app) -> None:
    """H2: the same canned answer on a later cycle is still a reply."""
    for _ in range(3):
        messenger, monitor = FakeMessenger(), FakeMonitor(reply="Will calling you")
        install(app, messenger, monitor)
        await app._process_page(TARGET, "q1")

    assert app._stats.replies == 3
    history = config.HISTORY_CSV.read_text(encoding="utf-8")
    assert history.count("Will calling you") == 3


# ---------------------------------------------------------------------------
# M10: polling returns early
# ---------------------------------------------------------------------------
async def test_reply_detected_on_first_poll_returns_immediately(app) -> None:
    messenger, monitor = FakeMessenger(), FakeMonitor(reply="fast", after_polls=1)
    install(app, messenger, monitor)
    await app._process_page(TARGET, "q1")
    assert monitor.polls == 1          # did not sleep out the whole window


async def test_no_reply_polls_until_the_window_closes(app) -> None:
    messenger, monitor = FakeMessenger(), FakeMonitor(reply=None)
    install(app, messenger, monitor)
    await app._process_page(TARGET, "q1")
    assert monitor.polls >= 1
    assert app._stats.no_reply == 1
    assert app._stats.replies == 0


# ---------------------------------------------------------------------------
# H3: alerting on transitions
# ---------------------------------------------------------------------------
async def test_alert_fires_when_page_goes_silent(app) -> None:
    for _ in range(2):                 # threshold is 2
        messenger, monitor = FakeMessenger(), FakeMonitor(reply=None)
        install(app, messenger, monitor)
        await app._process_page(TARGET, "q1")

    assert len(app._notifier.alerts) == 1
    title, message = app._notifier.alerts[0]
    assert "stopped responding" in title
    assert "MSA Page" in message


async def test_no_duplicate_alerts_while_still_down(app) -> None:
    for _ in range(6):
        messenger, monitor = FakeMessenger(), FakeMonitor(reply=None)
        install(app, messenger, monitor)
        await app._process_page(TARGET, "q1")
    assert len(app._notifier.alerts) == 1     # one per outage, not per cycle


async def test_recovery_is_announced(app) -> None:
    for _ in range(2):
        messenger, monitor = FakeMessenger(), FakeMonitor(reply=None)
        install(app, messenger, monitor)
        await app._process_page(TARGET, "q1")

    messenger, monitor = FakeMessenger(), FakeMonitor(reply="back online")
    install(app, messenger, monitor)
    await app._process_page(TARGET, "q1")

    titles = [title for title, _ in app._notifier.alerts]
    assert "Page stopped responding" in titles
    assert "Page is responding again" in titles


# ---------------------------------------------------------------------------
# Skips
# ---------------------------------------------------------------------------
async def test_blocked_page_is_skipped_without_sending(app) -> None:
    messenger = FakeMessenger(block_reason="Message unavailable")
    monitor = FakeMonitor()
    install(app, messenger, monitor)

    await app._process_page(TARGET, "q1")

    assert messenger.sent == []
    assert app._stats.skipped == 1
    assert app._stats.sent == 0
    assert "Skipped (Message unavailable)" in config.HISTORY_CSV.read_text(encoding="utf-8")


async def test_skip_does_not_trigger_a_down_alert(app) -> None:
    """A broken link is a config problem, not evidence the chatbot died."""
    for _ in range(4):
        messenger = FakeMessenger(block_reason="You can't message this Page")
        install(app, messenger, FakeMonitor())
        await app._process_page(TARGET, "q1")
    assert app._notifier.alerts == []


# ---------------------------------------------------------------------------
# M15: hot reload
# ---------------------------------------------------------------------------
def test_reload_picks_up_new_pages(app, messages_file: Path) -> None:
    config.PAGES_CSV.write_text(
        "PageName,MessengerURL\n"
        "MSA Page,https://www.messenger.com/t/1\n"
        "New Page,https://www.messenger.com/t/2\n",
        encoding="utf-8",
    )
    app._reload_inputs_if_changed()
    assert [p.name for p in app._pages] == ["MSA Page", "New Page"]


def test_reload_preserves_rotation_position(app, messages_file: Path) -> None:
    config.PAGES_CSV.write_text(
        "PageName,MessengerURL\nMSA Page,https://www.messenger.com/t/1\n",
        encoding="utf-8",
    )
    app._rotation = MessageRotation(utils.read_message_pools(messages_file))
    app._rotation.next_message("MSA Page")            # index 0 consumed

    app._reload_inputs_if_changed()
    assert app._rotation.next_message("MSA Page") == "How do I apply?"   # index 1


def test_bad_reload_keeps_the_previous_configuration(app, messages_file: Path) -> None:
    """A broken edit must degrade to 'no change', never crash the run."""
    config.PAGES_CSV.write_text(
        "PageName,MessengerURL\nMSA Page,https://www.messenger.com/t/1\n",
        encoding="utf-8",
    )
    app._reload_inputs_if_changed()
    good_pages = app._pages

    config.PAGES_CSV.write_text("PageName,MessengerURL\nBroken,ftp://nope/\n", encoding="utf-8")
    app._reload_inputs_if_changed()                   # must not raise

    assert app._pages == good_pages
