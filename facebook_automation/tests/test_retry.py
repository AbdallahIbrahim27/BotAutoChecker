"""Tests for the retry helper and the send/observe split (H1).

The duplicate-send bug lived in the boundary between "what gets retried" and
"what runs once", so these tests pin that boundary directly.
"""
from __future__ import annotations

import asyncio
import logging
from typing import List

import pytest

import main
import utils
from utils import PageTarget


# ---------------------------------------------------------------------------
# async_retry
# ---------------------------------------------------------------------------
async def test_returns_first_success_without_retrying(log: logging.Logger) -> None:
    calls = 0

    async def succeed() -> str:
        nonlocal calls
        calls += 1
        return "ok"

    assert await utils.async_retry(succeed, attempts=3, delay=0, logger=log) == "ok"
    assert calls == 1


async def test_retries_until_success(log: logging.Logger) -> None:
    calls = 0

    async def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError("transient")
        return "ok"

    assert await utils.async_retry(flaky, attempts=3, delay=0, logger=log) == "ok"
    assert calls == 3


async def test_reraises_last_error_after_exhausting_attempts(log: logging.Logger) -> None:
    async def always_fail() -> None:
        raise RuntimeError("permanent")

    with pytest.raises(RuntimeError, match="permanent"):
        await utils.async_retry(always_fail, attempts=3, delay=0, logger=log)


async def test_cancellation_is_never_swallowed(log: logging.Logger) -> None:
    async def cancelled() -> None:
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await utils.async_retry(cancelled, attempts=3, delay=0, logger=log)


async def test_give_up_predicate_skips_remaining_attempts(log: logging.Logger) -> None:
    """M14: a dead browser must abort immediately, not burn every retry."""
    calls = 0

    async def dead_browser() -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError("Target page, context or browser has been closed")

    with pytest.raises(RuntimeError):
        await utils.async_retry(
            dead_browser, attempts=5, delay=0, logger=log,
            give_up=main._is_browser_dead,
        )
    assert calls == 1


async def test_on_retry_hook_receives_each_failure(log: logging.Logger) -> None:
    seen: List[int] = []

    async def record(exc: Exception, attempt: int) -> None:
        seen.append(attempt)

    async def always_fail() -> None:
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        await utils.async_retry(
            always_fail, attempts=3, delay=0, logger=log, on_retry=record
        )
    assert seen == [1, 2, 3]


async def test_failing_on_retry_hook_does_not_mask_the_error(log: logging.Logger) -> None:
    async def broken_hook(exc: Exception, attempt: int) -> None:
        raise ValueError("screenshot failed")

    async def always_fail() -> None:
        raise RuntimeError("original")

    with pytest.raises(RuntimeError, match="original"):
        await utils.async_retry(
            always_fail, attempts=2, delay=0, logger=log, on_retry=broken_hook
        )


# ---------------------------------------------------------------------------
# H1: the send/observe boundary
# ---------------------------------------------------------------------------
class RecordingApp:
    """A minimal stand-in exercising Application's retry boundary."""

    def __init__(self, fail_after_send: bool = False) -> None:
        self.sends = 0
        self.observations = 0
        self.fail_after_send = fail_after_send
        self.log = logging.getLogger("retry_boundary")
        self.log.handlers = [logging.NullHandler()]

    async def open_and_send(self, target: PageTarget, message: str) -> main.SendResult:
        self.sends += 1
        return main.SendResult(started=0.0, baseline=[])

    async def observe(self) -> None:
        self.observations += 1
        if self.fail_after_send:
            raise PermissionError("history.csv is open in Excel")

    async def process(self, target: PageTarget, message: str) -> None:
        """Mirrors Application._process_page's structure."""
        result = await utils.async_retry(
            lambda: self.open_and_send(target, message),
            attempts=3, delay=0, logger=self.log, name=target.name,
        )
        if result.skip_reason is not None:
            return
        await self.observe()      # deliberately outside the retry boundary


async def test_post_send_failure_does_not_resend() -> None:
    """The core H1 regression: a locked CSV must not cause a second send.

    Retrying the whole open-send-observe unit meant any failure after the
    message had gone out re-opened the conversation and sent it again, up to
    RETRY_COUNT times - spamming a client's Page.
    """
    app = RecordingApp(fail_after_send=True)
    target = PageTarget(name="MSA Page", url="https://www.messenger.com/t/1")

    with pytest.raises(PermissionError):
        await app.process(target, "hello")

    assert app.sends == 1          # exactly one message left the composer
    assert app.observations == 1


async def test_skipped_page_never_reaches_the_observe_step() -> None:
    app = RecordingApp()

    async def blocked(target, message):
        app.sends += 1
        return main.SendResult(started=0.0, baseline=[], skip_reason="Message unavailable")

    app.open_and_send = blocked   # type: ignore[assignment]
    await app.process(PageTarget(name="X", url="https://www.messenger.com/t/1"), "hi")
    assert app.observations == 0


# ---------------------------------------------------------------------------
# M14: browser-death classification
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "message",
    [
        "Target page, context or browser has been closed",
        "Browser has been closed",
        "connection closed while reading from the driver",
    ],
)
def test_browser_death_markers_recognised(message: str) -> None:
    assert main._is_browser_dead(RuntimeError(message)) is True


@pytest.mark.parametrize(
    "message",
    ["Timeout 30000ms exceeded", "strict mode violation", "net::ERR_NAME_NOT_RESOLVED"],
)
def test_ordinary_errors_are_not_browser_death(message: str) -> None:
    assert main._is_browser_dead(RuntimeError(message)) is False


def test_targetclosed_recognised_by_type_name() -> None:
    class TargetClosedError(Exception):
        pass

    assert main._is_browser_dead(TargetClosedError("gone")) is True
