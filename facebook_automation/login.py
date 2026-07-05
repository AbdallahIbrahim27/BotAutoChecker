"""Browser session management and first-time login.

The :class:`SessionManager` launches a *persistent* Chromium context (so
cookies, cache and local storage survive between runs) and additionally exports
a portable ``storage_state.json`` snapshot. On the very first run it opens the
browser, lets the user log in by hand and waits until authentication succeeds.
Subsequent runs detect the existing session and never prompt again unless it
has expired.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from playwright.async_api import BrowserContext, Page, Playwright

import config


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
        # These are deliberately ``print`` calls: they are primary instructions
        # to the human operator, not diagnostic logging.
        print("\n" + "=" * 60)
        print(" FACEBOOK LOGIN REQUIRED")
        print("=" * 60)
        print(" A Chromium window is open. Please log in to Facebook there.")
        print(" Complete any two-factor or checkpoint prompts as well.")
        print(f" Waiting up to {config.LOGIN_WAIT_TIMEOUT} seconds for login...")
        print("=" * 60 + "\n")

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
