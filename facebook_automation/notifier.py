"""User notifications: console, system sound and desktop toast.

All notification side effects are best-effort. A missing optional dependency
(``plyer``) or an unavailable audio device must never crash the automation, so
every external call is guarded and offloaded to a worker thread to avoid
blocking the asyncio event loop.
"""
from __future__ import annotations

import asyncio
import logging
import sys

import config


class Notifier:
    """Emit a sound and a desktop notification when a reply arrives."""

    def __init__(self, logger: logging.Logger) -> None:
        self._log = logger

    async def notify_reply(self, page_name: str, reply_text: str) -> None:
        """Play a sound and show a desktop toast for a received reply.

        The blocking pieces (audio playback, toast rendering) run in threads so
        the caller's event loop keeps moving.
        """
        title = f"Reply from {page_name}"
        message = reply_text if len(reply_text) <= 200 else reply_text[:197] + "..."
        await asyncio.gather(
            asyncio.to_thread(self._play_sound),
            asyncio.to_thread(self._desktop_notification, title, message),
        )

    # -- internal helpers ---------------------------------------------------
    def _play_sound(self) -> None:
        """Play a short notification tone, falling back to the terminal bell."""
        try:
            if sys.platform.startswith("win"):
                import winsound

                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                return
            # POSIX terminals: emit the ASCII bell character.
            sys.stdout.write("\a")
            sys.stdout.flush()
        except Exception as exc:  # pragma: no cover - audio is non-critical
            self._log.debug("Notification sound failed: %s", exc)

    def _desktop_notification(self, title: str, message: str) -> None:
        """Show a native desktop notification via ``plyer`` if available."""
        try:
            from plyer import notification

            notification.notify(
                title=title,
                message=message,
                app_name=config.APP_NAME,
                timeout=8,
            )
        except Exception as exc:  # pragma: no cover - desktop env may vary
            self._log.debug("Desktop notification unavailable: %s", exc)
