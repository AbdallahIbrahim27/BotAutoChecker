"""Application entry point and orchestration loop.

Runs forever: for every page in ``data/pages.csv`` it opens the conversation,
sends that page's next message, waits for a reply window, records the outcome and
notifies on replies. Each page has its own pool of messages in ``data/messages.txt``
(a ``[Page Name]`` section, or the shared ``[default]`` section) and rotates
through it independently, so every cycle sends a page a different message than the
one before. After each full pass it sleeps for ``SEND_INTERVAL`` seconds. The
browser is restarted automatically if it crashes, and the loop pauses while the
internet connection is down.

Message rotation lives in :mod:`rotation` and per-page health tracking in
:mod:`health`; this module sequences them and owns the browser lifecycle.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass
from typing import List, Optional

from playwright.async_api import (
    BrowserContext,
    Page,
    async_playwright,
)

import config
import platforms
import utils
from health import PageHealth, Transition
from logger import HistoryLogger, RepliesLogger, get_logger
from login import ProfileLock, ProfileLocked, SessionManager
from messenger import ConversationClient, MessageBlocked
from monitor import Baseline, ReplyMonitor
from notifier import Notifier
from rotation import MessageRotation
from utils import PageTarget, StatsTracker


def _is_browser_dead(exc: BaseException) -> bool:
    """Heuristically decide whether *exc* means the browser/context died.

    Kept as a fallback only: it matches on third-party exception *text*, which
    Playwright rewords between releases without that counting as a breaking
    change. :meth:`Application._browser_is_dead` consults the live objects first
    and only falls back to this.
    """
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    markers = ("targetclosed", "browser has been closed", "connection closed",
               "target page, context or browser has been closed")
    return "targetclosed" in name or any(marker in text for marker in markers)


@dataclass
class SendResult:
    """Outcome of the retryable "open the conversation and send" step.

    ``skip_reason`` set means the page could not be messaged and nothing was
    sent. Otherwise the message *is* on its way and no part of this operation
    may be retried.
    """

    started: float
    baseline: Baseline
    skip_reason: Optional[str] = None


class Application:
    """Wires the modules together and runs the perpetual automation loop."""

    def __init__(self) -> None:
        self._log: logging.Logger = get_logger()
        self._history = HistoryLogger()
        self._replies = RepliesLogger()
        self._notifier = Notifier(self._log)
        # Counters are cumulative across restarts; a restart used to silently
        # reset the dashboard's totals to zero.
        self._stats = StatsTracker.load()
        self._health = PageHealth()

        self._pages: List[PageTarget] = []
        self._rotation: Optional[MessageRotation] = None

        self._session: Optional[SessionManager] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._profile_lock = ProfileLock()

    # -- public entry point -------------------------------------------------
    async def run(self) -> None:
        """Load data, then loop forever processing pages and sleeping between cycles."""
        self._load_inputs()
        breakdown = utils.platforms_in_use(self._pages)
        self._log.info(
            "Loaded %d target(s) across %s, and %d message pool(s) "
            "(%d messages total).",
            len(self._pages),
            ", ".join(f"{p.label}: {n}" for p, n in breakdown.items()) or "no platform",
            len(self._rotation.pools),
            self._rotation.total_messages,
        )
        self._prune_old_logs()

        # Guard the Chromium profile before launching: main.py, diagnose.py and
        # a dashboard-launched runner all share one profile directory and
        # concurrent use corrupts it, forcing a full re-login through 2FA.
        try:
            self._profile_lock.acquire()
        except ProfileLocked as exc:
            self._log.error("%s", exc)
            print(f"\n{exc}\n")
            return

        try:
            async with async_playwright() as playwright:
                await self._loop(playwright)
        finally:
            self._profile_lock.release()

    async def _loop(self, playwright) -> None:
        """Run cycles until interrupted, backing off through repeated failures."""
        consecutive_failures = 0
        try:
            while True:
                try:
                    self._reload_inputs_if_changed()
                    await self._ensure_browser(playwright)
                    await self._run_cycle()
                    consecutive_failures = 0
                    self._stats.cycle_done()
                    self._stats.save()
                    self._log.info(
                        "Cycle %d finished (%s). Sleeping %d seconds.",
                        self._stats.cycles,
                        self._stats.summary(),
                        config.SEND_INTERVAL,
                    )
                    await asyncio.sleep(config.SEND_INTERVAL)
                except (KeyboardInterrupt, asyncio.CancelledError):
                    raise
                except Exception as exc:  # noqa: BLE001 - keep the loop alive
                    consecutive_failures += 1
                    if consecutive_failures >= config.MAX_CONSECUTIVE_FAILURES:
                        # Circuit breaker: a permanently broken run (checkpointed
                        # account, changed markup) must stop rather than retry
                        # forever, generating a screenshot per attempt.
                        await self._notifier.notify_alert(
                            "Automation halted",
                            f"{consecutive_failures} consecutive cycles failed. "
                            f"Last error: {exc}",
                        )
                        self._log.critical(
                            "Halting after %d consecutive failed cycles.",
                            consecutive_failures,
                        )
                        raise
                    delay = utils.backoff_delay(consecutive_failures)
                    if self._browser_is_dead(exc):
                        self._log.error("Browser crashed: %s. Restarting...", exc)
                        await self._restart_browser(playwright, delay)
                    else:
                        self._log.error(
                            "Cycle error (%d/%d): %s. Retrying in %.0fs.",
                            consecutive_failures,
                            config.MAX_CONSECUTIVE_FAILURES,
                            exc,
                            delay,
                        )
                        await asyncio.sleep(delay)
        except (KeyboardInterrupt, asyncio.CancelledError):
            self._log.info("Shutdown requested by user.")
        finally:
            await self._shutdown()

    # -- data ---------------------------------------------------------------
    def _load_inputs(self) -> None:
        """Read and validate ``pages.csv`` and ``messages.txt``."""
        rotation = MessageRotation(utils.read_message_pools(config.MESSAGES_FILE))
        pages = utils.read_pages(config.PAGES_CSV, logger=self._log)
        self._validate(rotation, pages)
        self._pages = pages
        self._rotation = rotation

    def _validate(self, rotation: MessageRotation, pages: List[PageTarget]) -> None:
        """Ensure every page resolves to a non-empty pool; warn on single-message pools.

        A page is served by its own ``[Page Name]`` section if present, otherwise
        by the ``[default]`` section. If a page has neither, there is nothing to
        send it, so fail fast with an actionable message instead of erroring mid-cycle.
        """
        names = [target.name for target in pages]
        missing = rotation.missing_pages(names)
        if missing:
            raise ValueError(
                "messages.txt has no messages for: " + ", ".join(missing)
                + ". Add a [Page Name] section for each, or a [default] section."
            )
        rotation.warn_on_single_message_pools(names, self._log)

    def _reload_inputs_if_changed(self) -> None:
        """Re-read the data files so edits apply without restarting the run.

        The dashboard offers editors for both files, and requiring a restart to
        pick up a new page meant killing the browser and forfeiting the cycle in
        flight. A file that fails validation is rejected and the previous good
        configuration stays live, so a bad edit degrades to "no change" rather
        than crashing the run.
        """
        if self._rotation is None:
            return
        previous_rotation = self._rotation
        previous_pages = self._pages
        try:
            self._load_inputs()
        except (OSError, ValueError) as exc:
            self._log.error(
                "Could not reload configuration (%s). Continuing with the "
                "previously loaded pages and messages.",
                exc,
            )
            self._rotation = previous_rotation
            self._pages = previous_pages
            return

        self._rotation.adopt_indices_from(previous_rotation)
        if len(self._pages) != len(previous_pages):
            self._log.info(
                "Reloaded configuration: now monitoring %d page(s).", len(self._pages)
            )

    def _prune_old_logs(self) -> None:
        """Apply the retention window to the CSV logs and screenshot directory."""
        self._history.prune()
        self._replies.prune()
        utils.prune_screenshots(logger=self._log)

    # -- browser lifecycle --------------------------------------------------
    def _browser_is_dead(self, exc: BaseException) -> bool:
        """Whether the browser is unusable, preferring live state over message text."""
        try:
            if self._page is None or self._page.is_closed():
                return True
            if self._context is not None:
                browser = self._context.browser
                if browser is not None and not browser.is_connected():
                    return True
        except Exception:  # pragma: no cover - objects already torn down
            return True
        return _is_browser_dead(exc)

    async def _ensure_browser(self, playwright) -> None:
        """Launch the browser and log in if there is no live context yet.

        Any partially-initialized context from a previous failed attempt is torn
        down first so the persistent profile is never left locked. If login
        itself fails, the freshly-opened context is closed before the error is
        propagated, again to release the profile lock for the next attempt.
        """
        if self._context is not None and self._page is not None and not self._page.is_closed():
            return
        await self._close_context()
        self._session = SessionManager(playwright, self._log)
        self._context = await self._session.launch()
        try:
            # Only the platforms actually referenced by pages.csv, so a
            # Messenger-only setup is never prompted for an Instagram login.
            required = list(utils.platforms_in_use(self._pages))
            self._page = await self._session.ensure_login(self._context, required)
        except Exception:
            await self._close_context()
            raise

    async def _restart_browser(self, playwright, delay: float) -> None:
        """Close the dead context (if any) and relaunch from scratch."""
        await self._close_context()
        await asyncio.sleep(delay)
        try:
            await self._ensure_browser(playwright)
        except Exception as exc:  # pragma: no cover - relaunch failure
            self._log.error("Failed to restart browser: %s", exc)

    async def _close_context(self) -> None:
        """Persist the session and tear down the current context safely.

        The storage state is only saved when a real (logged-in) page exists, so
        a failed login attempt never clobbers a previously-good session file.
        """
        if self._context is not None:
            if self._page is not None and self._session is not None:
                try:
                    await self._session.save_storage_state(self._context)
                except Exception as exc:
                    self._log.debug("Could not save storage state on close: %s", exc)
            try:
                await self._context.close()
            except Exception as exc:
                self._log.debug("Could not close browser context cleanly: %s", exc)
        self._context = None
        self._page = None

    # -- one full pass over all pages --------------------------------------
    async def _run_cycle(self) -> None:
        """Process every page once, with retry and per-page error isolation."""
        assert self._page is not None
        assert self._rotation is not None
        for target in self._pages:
            await utils.wait_for_connection(self._log)
            message = self._rotation.next_message(target.name)
            self._log.info(
                "[%s · %s] message [%d/%d]: %s",
                target.platform_label,
                target.name,
                self._rotation.position(target.name),
                len(self._rotation.pool_for(target.name)),
                message,
            )
            try:
                await self._process_page(target, message)
            except Exception as exc:  # noqa: BLE001 - page-level isolation
                if self._browser_is_dead(exc):
                    raise  # bubble up so the main loop restarts the browser
                self._log.error("Giving up on '%s' after retries: %s", target.name, exc)
                await utils.take_screenshot(self._page, f"error_{target.name}", self._log)
                self._history.log(target.name, "Error", str(exc)[:200], 0.0)
                self._stats.errors += 1
            self._stats.save()

    async def _on_retry(self, exc: Exception, attempt: int) -> None:
        """Screenshot and reload the page after a failed attempt.

        Reloading gives the next attempt a clean DOM to work with, which clears
        most transient rendering and stale-element failures.
        """
        if self._page is None or self._browser_is_dead(exc):
            return
        await utils.take_screenshot(self._page, f"retry_{attempt}", self._log)
        try:
            await self._page.reload(wait_until="domcontentloaded", timeout=config.NAV_TIMEOUT)
        except Exception:
            self._log.debug("Page reload during retry failed; next attempt will renavigate.")

    # -- single page --------------------------------------------------------
    async def _process_page(self, target: PageTarget, message: str) -> None:
        """Open one conversation, send *message* and detect a reply.

        Only the open-and-send step is retried. Everything after a successful
        send runs exactly once: retrying the whole operation meant that a failure
        *after* the message had gone out - a locked history CSV was enough -
        re-opened the conversation and sent the same message again, up to
        ``RETRY_COUNT`` times.
        """
        assert self._page is not None
        monitor = ReplyMonitor(self._page, self._log, target.platform)

        result = await utils.async_retry(
            lambda: self._open_and_send(target, message),
            attempts=config.RETRY_COUNT,
            delay=config.RETRY_DELAY,
            logger=self._log,
            name=target.name,
            on_retry=self._on_retry,
            give_up=self._browser_is_dead,
        )

        if result.skip_reason is not None:
            self._handle_skip(target, result.skip_reason, result.started)
            return

        # --- past this line the message has been sent; never retry below ---
        self._announce("Message sent successfully.")
        self._stats.sent += 1
        self._log.info("Message sent to '%s'.", target.name)

        reply = await self._await_reply(monitor, result.baseline)
        elapsed = utils.monotonic() - result.started
        if reply:
            await self._handle_reply(target, reply, elapsed)
        else:
            await self._handle_no_reply(target, elapsed)

    async def _open_and_send(self, target: PageTarget, message: str) -> SendResult:
        """Retryable step: open the conversation, check it, snapshot and send."""
        assert self._page is not None
        client = ConversationClient(self._page, self._log, target.platform)
        monitor = ReplyMonitor(self._page, self._log, target.platform)
        started = utils.monotonic()

        await client.open_conversation(target.url)

        block_reason = await client.detect_block()
        if block_reason is not None:
            return SendResult(
                started=started, baseline=Baseline(), skip_reason=block_reason)

        # Snapshot incoming messages BEFORE sending so any automated greeting
        # already in the thread is not later mistaken for a reply. The message
        # goes in too: it is the anchor the detector uses to tell an answer from
        # thread history, and it is what makes detection correct even when this
        # snapshot comes back empty because the thread has not rendered yet.
        baseline = await monitor.incoming_snapshot(sent_text=message)

        try:
            await client.send_message(message)
        except MessageBlocked as exc:
            return SendResult(started=started, baseline=baseline, skip_reason=str(exc))

        return SendResult(started=started, baseline=baseline)

    async def _await_reply(
        self, monitor: ReplyMonitor, baseline: Baseline
    ) -> Optional[str]:
        """Poll the thread for up to ``WAIT_REPLY`` seconds and return the first reply.

        The previous implementation slept the full window and then read once, so
        every page cost a flat 60 seconds even when it answered in two. Polling
        returns as soon as a reply appears; the worst case is unchanged.
        """
        deadline = utils.monotonic() + config.WAIT_REPLY
        while True:
            remaining = deadline - utils.monotonic()
            if remaining <= 0:
                return None
            await asyncio.sleep(min(config.REPLY_POLL_INTERVAL, remaining))
            reply = await monitor.detect_reply(baseline)
            if reply:
                return reply

    def _handle_skip(self, target: PageTarget, reason: str, started: float) -> None:
        """Record and report a page that cannot be messaged."""
        elapsed = utils.monotonic() - started
        self._announce(f"Skipping {target.name}: {reason}")
        self._log.warning("Skipping '%s' - %s", target.name, reason)
        self._history.log(target.name, f"Skipped ({reason})", "", elapsed)
        self._health.record_skip(target.name)
        self._stats.skipped += 1

    async def _handle_reply(self, target: PageTarget, reply: str, elapsed: float) -> None:
        """Persist, announce and notify a received reply immediately."""
        self._announce("Reply received")
        self._announce(reply)

        # Save the raw reply right away so it is never lost. The reply counter is
        # incremented unconditionally: deriving it from whether the write
        # succeeded meant a suppressed or failed row silently under-counted real
        # replies.
        self._replies.save(target.name, reply)
        self._history.log(target.name, "Reply", reply, elapsed)
        self._stats.replies += 1

        transition = self._health.record_reply(target.name)
        if transition is Transition.RECOVERED:
            await self._notifier.notify_alert(
                "Page is responding again",
                f"{target.name} replied after being silent.",
            )
        await self._notifier.notify_reply(target.name, reply)

    async def _handle_no_reply(self, target: PageTarget, elapsed: float) -> None:
        """Record silence and alert if the page has crossed the silence threshold."""
        self._announce("No reply.")
        self._history.log(target.name, "No reply", "", elapsed)
        self._stats.no_reply += 1

        transition = self._health.record_no_reply(target.name)
        if transition is Transition.WENT_DOWN:
            cycles = self._health.consecutive_no_reply(target.name)
            await self._notifier.notify_alert(
                "Page stopped responding",
                f"{target.name} has not replied for {cycles} consecutive cycles.",
            )

    # -- output -------------------------------------------------------------
    def _announce(self, text: str) -> None:
        """Print operator-facing text and mirror it to the log.

        ``print`` alone was invisible when the dashboard starts the runner as a
        subprocess without capturing stdout, which hid the primary confirmations.
        """
        print(text)
        self._log.debug("%s", text)

    # -- shutdown -----------------------------------------------------------
    async def _shutdown(self) -> None:
        """Persist stats/session and close the browser on exit."""
        self._stats.save()
        self._log.info("Final statistics: %s", self._stats.summary())
        down = self._health.down_pages()
        if down:
            self._log.warning(
                "Pages still unresponsive at shutdown: %s",
                ", ".join(f"{name} ({cycles} cycles)" for name, cycles in down.items()),
            )
        await self._close_context()
        print("\nStopped. Statistics saved to logs/stats.json")


def main() -> None:
    """Synchronous wrapper so the project can be launched with ``python main.py``."""
    # Force line-buffered stdout so user-facing messages ("Message sent
    # successfully.", "Reply received", login prompts) appear immediately even
    # when output is redirected to a file or a launcher rather than a terminal.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:  # pragma: no cover - older/unsupported streams
        pass

    try:
        asyncio.run(Application().run())
    except KeyboardInterrupt:
        print("\nInterrupted. Goodbye.")


if __name__ == "__main__":
    main()
