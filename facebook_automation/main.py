"""Application entry point and orchestration loop.

Runs forever: for every page in ``data/pages.csv`` it opens the conversation,
sends that page's next message, waits for a reply window, records the outcome and
notifies on replies. Each page has its own pool of messages in ``data/messages.txt``
(a ``[Page Name]`` section, or the shared ``[default]`` section) and rotates
through it independently, so every cycle sends a page a different message than the
one before. After each full pass it sleeps for ``SEND_INTERVAL`` seconds. The
browser is restarted automatically if it crashes, and the loop pauses while the
internet connection is down.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from typing import Dict, List, Optional

from playwright.async_api import (
    BrowserContext,
    Error as PlaywrightError,
    Page,
    async_playwright,
)

import config
import utils
from logger import HistoryLogger, RepliesLogger, get_logger
from login import SessionManager
from messenger import MessageBlocked, MessengerClient
from monitor import ReplyMonitor
from notifier import Notifier
from utils import PageTarget, StatsTracker


def _is_browser_dead(exc: BaseException) -> bool:
    """Heuristically decide whether *exc* means the browser/context died."""
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    markers = ("targetclosed", "browser has been closed", "connection closed",
               "target page, context or browser has been closed")
    return "targetclosed" in name or any(marker in text for marker in markers)


class Application:
    """Wires the modules together and runs the perpetual automation loop."""

    def __init__(self) -> None:
        self._log: logging.Logger = get_logger()
        self._history = HistoryLogger()
        self._replies = RepliesLogger()
        self._notifier = Notifier(self._log)
        self._stats = StatsTracker()

        self._pages: List[PageTarget] = []
        self._message_pools: Dict[str, List[str]] = {}  # section key -> messages
        self._message_indices: Dict[str, int] = {}      # page name -> last index used

        self._session: Optional[SessionManager] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    # -- public entry point -------------------------------------------------
    async def run(self) -> None:
        """Load data, then loop forever processing pages and sleeping between cycles."""
        self._load_inputs()
        self._validate_message_pools()
        self._log.info(
            "Loaded %d page(s) and %d message pool(s) (%d messages total).",
            len(self._pages),
            len(self._message_pools),
            sum(len(messages) for messages in self._message_pools.values()),
        )

        async with async_playwright() as playwright:
            try:
                while True:
                    try:
                        await self._ensure_browser(playwright)
                        await self._run_cycle()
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
                        if _is_browser_dead(exc):
                            self._log.error("Browser crashed: %s. Restarting...", exc)
                            await self._restart_browser(playwright)
                        else:
                            self._log.error(
                                "Cycle error: %s. Recovering and retrying...", exc
                            )
                            await asyncio.sleep(config.RESTART_DELAY)
            except (KeyboardInterrupt, asyncio.CancelledError):
                self._log.info("Shutdown requested by user.")
            finally:
                await self._shutdown()

    # -- data ---------------------------------------------------------------
    def _load_inputs(self) -> None:
        """Read and validate ``pages.csv`` and ``messages.txt`` up front."""
        self._message_pools = utils.read_message_pools(config.MESSAGES_FILE)
        self._pages = utils.read_pages(config.PAGES_CSV)

    def _validate_message_pools(self) -> None:
        """Ensure every page resolves to a non-empty pool; warn on single-message pools.

        A page is served by its own ``[Page Name]`` section if present, otherwise
        by the ``[default]`` section. If a page has neither, there is nothing to
        send it, so fail fast with an actionable message instead of erroring mid-cycle.
        """
        has_default = utils.DEFAULT_MESSAGE_KEY in self._message_pools
        missing = [
            target.name
            for target in self._pages
            if target.name.strip().lower() not in self._message_pools and not has_default
        ]
        if missing:
            raise ValueError(
                "messages.txt has no messages for: " + ", ".join(missing)
                + ". Add a [Page Name] section for each, or a [default] section."
            )
        for target in self._pages:
            if len(self._pool_for(target.name)) == 1:
                self._log.warning(
                    "Only one message for '%s'; it will repeat every cycle. Add "
                    "more lines under its section for per-cycle variety.",
                    target.name,
                )

    def _pool_for(self, page_name: str) -> List[str]:
        """Return the rotation pool for *page_name* (its own section or the default)."""
        key = page_name.strip().lower()
        return self._message_pools.get(key) or self._message_pools[utils.DEFAULT_MESSAGE_KEY]

    def _next_message_for(self, page_name: str) -> str:
        """Advance *page_name*'s rotation and return its message for this cycle.

        Each page steps through its own pool independently and wraps around, so a
        page never receives the same message two cycles in a row (given >= 2 messages).
        """
        pool = self._pool_for(page_name)
        index = (self._message_indices.get(page_name, -1) + 1) % len(pool)
        self._message_indices[page_name] = index
        return pool[index]

    # -- browser lifecycle --------------------------------------------------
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
            self._page = await self._session.ensure_login(self._context)
        except Exception:
            await self._close_context()
            raise

    async def _restart_browser(self, playwright) -> None:
        """Close the dead context (if any) and relaunch from scratch."""
        await self._close_context()
        await asyncio.sleep(config.RESTART_DELAY)
        try:
            await self._ensure_browser(playwright)
        except Exception as exc:  # pragma: no cover - relaunch failure
            self._log.error("Failed to restart browser: %s", exc)
            await asyncio.sleep(config.RESTART_DELAY)

    async def _close_context(self) -> None:
        """Persist the session and tear down the current context safely.

        The storage state is only saved when a real (logged-in) page exists, so
        a failed login attempt never clobbers a previously-good session file.
        """
        if self._context is not None:
            if self._page is not None and self._session is not None:
                try:
                    await self._session.save_storage_state(self._context)
                except Exception:
                    pass
            try:
                await self._context.close()
            except Exception:
                pass
        self._context = None
        self._page = None

    # -- one full pass over all pages --------------------------------------
    async def _run_cycle(self) -> None:
        """Process every page once, with retry and per-page error isolation."""
        assert self._page is not None
        for target in self._pages:
            await utils.wait_for_connection(self._log)
            message = self._next_message_for(target.name)
            self._log.info(
                "[%s] message [%d/%d]: %s",
                target.name,
                self._message_indices[target.name] + 1,
                len(self._pool_for(target.name)),
                message,
            )
            try:
                await utils.async_retry(
                    lambda t=target, m=message: self._process_page(t, m),
                    attempts=config.RETRY_COUNT,
                    delay=config.RETRY_DELAY,
                    logger=self._log,
                    name=target.name,
                    on_retry=self._on_retry,
                )
            except Exception as exc:  # noqa: BLE001 - page-level isolation
                if _is_browser_dead(exc):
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
        if self._page is None or _is_browser_dead(exc):
            return
        await utils.take_screenshot(self._page, f"retry_{attempt}", self._log)
        try:
            await self._page.reload(wait_until="domcontentloaded", timeout=config.NAV_TIMEOUT)
        except Exception:
            self._log.debug("Page reload during retry failed; next attempt will renavigate.")

    # -- single page --------------------------------------------------------
    async def _process_page(self, target: PageTarget, message: str) -> None:
        """Open one conversation, send *message* and detect a reply."""
        assert self._page is not None
        messenger = MessengerClient(self._page, self._log)
        monitor = ReplyMonitor(self._page, self._log)
        started = utils.monotonic()

        await messenger.open_conversation(target.url)

        block_reason = await messenger.detect_block()
        if block_reason is not None:
            self._handle_skip(target, block_reason, started)
            return

        # Snapshot incoming messages BEFORE sending so any automated greeting
        # already in the thread is not later mistaken for a reply.
        baseline = await monitor.incoming_snapshot()

        try:
            await messenger.send_message(message)
        except MessageBlocked as exc:
            self._handle_skip(target, str(exc), started)
            return

        # Primary user-facing confirmation.
        print("Message sent successfully.")
        self._stats.sent += 1
        self._log.info("Message sent to '%s'.", target.name)

        # Specification: wait exactly WAIT_REPLY seconds, then read the thread.
        await asyncio.sleep(config.WAIT_REPLY)
        reply = await monitor.detect_reply(baseline)

        elapsed = utils.monotonic() - started
        if reply:
            await self._handle_reply(target, reply, elapsed)
        else:
            print("No reply.")
            self._history.log(target.name, "No reply", "", elapsed)
            self._stats.no_reply += 1

    def _handle_skip(self, target: PageTarget, reason: str, started: float) -> None:
        """Record and report a page that cannot be messaged."""
        elapsed = utils.monotonic() - started
        print(f"Skipping {target.name}: {reason}")
        self._log.warning("Skipping '%s' - %s", target.name, reason)
        self._history.log(target.name, f"Skipped ({reason})", "", elapsed)
        self._stats.skipped += 1

    async def _handle_reply(self, target: PageTarget, reply: str, elapsed: float) -> None:
        """Persist, announce and notify a received reply immediately."""
        # Primary user-facing output.
        print("Reply received")
        print(reply)

        # Save the raw reply right away so it is never lost.
        self._replies.save(target.name, reply)
        logged = self._history.log(target.name, "Reply", reply, elapsed)
        if logged:
            self._stats.replies += 1
        else:
            self._log.info("Duplicate reply from '%s' not re-logged.", target.name)

        await self._notifier.notify_reply(target.name, reply)

    # -- shutdown -----------------------------------------------------------
    async def _shutdown(self) -> None:
        """Persist stats/session and close the browser on exit."""
        self._stats.save()
        self._log.info("Final statistics: %s", self._stats.summary())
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
