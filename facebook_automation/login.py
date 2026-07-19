"""Browser session management and first-time login.

The :class:`SessionManager` launches a *persistent* Chromium context (so
cookies, cache and local storage survive between runs) and additionally exports
a portable ``storage_state.json`` snapshot. On the very first run it opens the
browser, lets the user log in by hand and waits until authentication succeeds.
Subsequent runs detect the existing session and never prompt again unless it
has expired.

Only one process may use the Chromium profile at a time — ``main.py``,
``diagnose.py`` and a dashboard-launched runner all point at the same directory,
and concurrent access corrupts it, forcing a full re-login through 2FA. The
profile is therefore guarded by a kernel advisory lock (:class:`ProfileLock`)
rather than by a documented convention.
"""
from __future__ import annotations

import asyncio
import logging
import os
from types import TracebackType
from typing import Optional, Type

from playwright.async_api import BrowserContext, Page, Playwright

import config


class ProfileLocked(RuntimeError):
    """Raised when another process already holds the browser profile."""


class ProfileLock:
    """Exclusive advisory lock over the Chromium profile directory.

    Uses the platform's kernel-level file lock (``msvcrt`` on Windows,
    ``fcntl`` elsewhere). The advantage over a PID file is that the OS releases
    the lock automatically when the holding process exits for any reason, so a
    crash cannot leave a stale lock that blocks every future run — there is no
    staleness heuristic to get wrong.

    Usable as a context manager::

        with ProfileLock():
            ...
    """

    def __init__(self, path=None) -> None:
        self._path = path or config.PROFILE_LOCK_PATH
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        """Take the lock, or raise :class:`ProfileLocked` if another run holds it."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            self._lock_fd(fd)
        except OSError as exc:
            os.close(fd)
            raise ProfileLocked(
                "Another process is already using the browser profile at "
                f"{config.USER_DATA_DIR}. Stop the running automation (or the "
                "dashboard's runner, or diagnose.py) before starting this one."
            ) from exc
        os.truncate(fd, 0)
        os.write(fd, str(os.getpid()).encode("ascii"))
        self._fd = fd

    def release(self) -> None:
        """Release the lock if held. Safe to call more than once."""
        if self._fd is None:
            return
        try:
            self._unlock_fd(self._fd)
        except OSError:  # pragma: no cover - lock already gone
            pass
        try:
            os.close(self._fd)
        except OSError:  # pragma: no cover
            pass
        self._fd = None

    # -- platform specifics -------------------------------------------------
    @staticmethod
    def _lock_fd(fd: int) -> None:
        """Take a non-blocking exclusive lock on *fd*, raising ``OSError`` if busy."""
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_fd(fd: int) -> None:
        """Release the lock held on *fd*."""
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)

    # -- context manager ----------------------------------------------------
    def __enter__(self) -> "ProfileLock":
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.release()


class SessionManager:
    """Own the lifecycle of the persistent browser context and the FB session."""

    def __init__(self, playwright: Playwright, logger: logging.Logger) -> None:
        self._pw = playwright
        self._log = logger
        self._context: Optional[BrowserContext] = None

    @property
    def session_exists(self) -> bool:
        """Whether a previously saved storage-state snapshot is present."""
        return config.STORAGE_STATE_PATH.exists()

    # -- launch -------------------------------------------------------------
    async def launch(self) -> BrowserContext:
        """Launch a persistent Chromium context configured for Messenger.

        The context reuses ``session/user_data`` so cookies and local storage
        persist across runs. A light stealth init script hides the most obvious
        ``navigator.webdriver`` automation flag.
        """
        config.USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._log.info("Launching Chromium (headless=%s)...", config.HEADLESS)

        context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(config.USER_DATA_DIR),
            headless=config.HEADLESS,
            args=config.BROWSER_ARGS,
            ignore_default_args=config.IGNORE_DEFAULT_ARGS,
            user_agent=config.USER_AGENT,
            no_viewport=True,
        )
        context.set_default_timeout(config.TIMEOUT)
        context.set_default_navigation_timeout(config.NAV_TIMEOUT)
        await self._apply_stealth(context)
        self._context = context
        return context

    async def _apply_stealth(self, context: BrowserContext) -> None:
        """Inject a small script to reduce obvious automation fingerprints."""
        await context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )

    # -- login --------------------------------------------------------------
    async def ensure_login(self, context: BrowserContext) -> Page:
        """Return an authenticated page, prompting for manual login if needed.

        If the persistent context already carries a valid session the user is
        never prompted. Otherwise the browser is left open for manual login and
        the method blocks until the authentication cookie appears, after which
        the storage state is exported.
        """
        page = context.pages[0] if context.pages else await context.new_page()
        await self._safe_goto(page, config.HOME_URL)

        if await self._is_logged_in(context):
            self._log.info("Existing Facebook session detected - no login needed.")
            await self.save_storage_state(context)
            return page

        await self._prompt_manual_login(page, context)
        return page

    async def _prompt_manual_login(self, page: Page, context: BrowserContext) -> None:
        """Drive the interactive first-time login flow."""
        await self._safe_goto(page, config.LOGIN_URL)
        minutes = config.LOGIN_WAIT_TIMEOUT // 60
        # These are deliberately ``print`` calls: they are primary instructions
        # to the human operator, not diagnostic logging. They are mirrored to the
        # log so they are still visible when the runner is started headlessly by
        # the dashboard, where stdout is not attached to a console.
        banner = [
            "=" * 60,
            " FACEBOOK LOGIN REQUIRED",
            "=" * 60,
            " A Chromium window is open. Please log in to Facebook there.",
            " Complete any two-factor or checkpoint prompts as well.",
            f" Waiting up to {config.LOGIN_WAIT_TIMEOUT} seconds ({minutes} min) for login...",
            "=" * 60,
        ]
        print("\n" + "\n".join(banner) + "\n")
        self._log.warning("Manual Facebook login required; waiting up to %d seconds.",
                          config.LOGIN_WAIT_TIMEOUT)

        await self._wait_for_login(context)

        await self.save_storage_state(context)
        print("\nLogin successful. Session saved - future runs will reuse it.\n")
        self._log.info("Manual login completed and session persisted.")

    async def _wait_for_login(self, context: BrowserContext) -> None:
        """Poll until the auth cookie appears or the timeout elapses."""
        waited = 0
        interval = 2
        while waited < config.LOGIN_WAIT_TIMEOUT:
            if await self._is_logged_in(context):
                return
            await asyncio.sleep(interval)
            waited += interval
        raise TimeoutError(
            "Timed out waiting for manual Facebook login. "
            "Please run the program again and complete the login."
        )

    async def _is_logged_in(self, context: BrowserContext) -> bool:
        """Return ``True`` when the Facebook authentication cookie is present."""
        try:
            cookies = await context.cookies()
        except Exception:  # pragma: no cover - context may be mid-navigation
            return False
        return any(cookie.get("name") == config.AUTH_COOKIE for cookie in cookies)

    # -- persistence --------------------------------------------------------
    async def save_storage_state(self, context: BrowserContext) -> None:
        """Export the context's cookies/local storage to ``storage_state.json``."""
        config.SESSION_DIR.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(config.STORAGE_STATE_PATH))
        self._log.debug("Storage state written to %s", config.STORAGE_STATE_PATH)

    # -- helpers ------------------------------------------------------------
    async def _safe_goto(self, page: Page, url: str) -> None:
        """Navigate to *url*, tolerating slow networks without raising."""
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=config.NAV_TIMEOUT)
        except Exception as exc:  # pragma: no cover - transient navigation issues
            self._log.warning("Initial navigation to %s was slow: %s", url, exc)
