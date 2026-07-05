"""Messenger conversation interaction: open, detect blockers and send.

This module knows how to drive a single open conversation as a human would:
navigate to it, decide whether it can actually receive a message, locate the
composer and dispatch text. Reply detection lives in :mod:`monitor`.
"""
from __future__ import annotations

import logging
from typing import Optional

from playwright.async_api import Locator, Page

import config


class MessageBlocked(Exception):
    """Raised when a conversation cannot receive a message.

    Carries the human-readable reason (for example ``"Message unavailable"`` or
    ``"composer not found"``) so the caller can record it and skip the page.
    """


class MessengerClient:
    """Drive one Messenger conversation on the supplied Playwright page."""

    def __init__(self, page: Page, logger: logging.Logger) -> None:
        self._page = page
        self._log = logger

    async def open_conversation(self, url: str) -> None:
        """Navigate to *url* and wait for the conversation UI to render.

        Messenger is a single-page app that keeps long-poll connections open, so
        it never reaches a true ``networkidle`` state. Waiting for that would
        always burn the full timeout, so instead we wait for the composer to
        appear (the signal that a messageable conversation has rendered) and fall
        back to a short fixed settle when it does not (for example on a blocked
        page that has no composer).
        """
        self._log.info("Opening conversation: %s", url)
        await self._page.goto(url, wait_until="domcontentloaded", timeout=config.NAV_TIMEOUT)
        composer_selector = ", ".join(config.COMPOSER_SELECTORS)
        try:
            await self._page.wait_for_selector(
                composer_selector, state="visible", timeout=config.READY_TIMEOUT
            )
        except Exception:
            self._log.debug("Composer did not render for %s; settling briefly.", url)
            await self._page.wait_for_timeout(2000)

    async def detect_block(self) -> Optional[str]:
        """Return the blocking phrase if the page cannot be messaged, else ``None``."""
        try:
            body_text = await self._page.inner_text("body", timeout=config.TIMEOUT)
        except Exception:
            return None
        haystack = body_text.lower()
        for phrase in config.BLOCK_PHRASES:
            if phrase.lower() in haystack:
                return phrase
        return None

    async def find_composer(self) -> Optional[Locator]:
        """Return the first visible message composer locator, or ``None``."""
        for selector in config.COMPOSER_SELECTORS:
            locator = self._page.locator(selector).first
            try:
                await locator.wait_for(state="visible", timeout=5000)
                return locator
            except Exception:
                continue
        return None

    async def send_message(self, text: str) -> None:
        """Type *text* into the composer and send it.

        Uses ``keyboard.insert_text`` so multi-line messages are inserted
        verbatim (a literal newline does not submit the message), then presses
        ``Enter`` once to send. Raises :class:`MessageBlocked` when no composer
        is available, which means the page cannot be messaged.
        """
        composer = await self.find_composer()
        if composer is None:
            raise MessageBlocked("composer not found (page cannot be messaged)")

        await composer.click()
        await self._clear_composer(composer)
        await self._page.keyboard.insert_text(text)
        await self._page.keyboard.press("Enter")

        await self._confirm_sent(composer)

    async def _clear_composer(self, composer: Locator) -> None:
        """Best-effort clearing of any draft text already in the composer."""
        try:
            await composer.press("Control+A")
            await composer.press("Delete")
        except Exception:
            self._log.debug("Could not pre-clear composer; continuing.")

    async def _confirm_sent(self, composer: Locator) -> None:
        """Verify the composer emptied out, indicating the message was sent."""
        try:
            await self._page.wait_for_timeout(800)
            remaining = (await composer.inner_text()).strip()
            if remaining:
                self._log.warning(
                    "Composer still contains text after send; message may not "
                    "have been delivered."
                )
        except Exception:
            # Inability to read the composer back is not fatal.
            self._log.debug("Could not confirm composer state after send.")
