"""User notifications: console, system sound and desktop toast.

All notification side effects are best-effort. A missing optional dependency
(``plyer``) or an unavailable audio device must never crash the automation, so
every external call is guarded and offloaded to a worker thread to avoid
blocking the asyncio event loop.

Two kinds of event are reported. A *reply* confirms a page answered. An *alert*
reports the condition this tool exists to catch — a page that has stopped
answering, or the run itself failing repeatedly. Alerts previously had no
channel at all: the healthy case rang a bell and the failure case only appended
a CSV row, so an overnight outage went unnoticed until someone read the logs.
"""
from __future__ import annotations

import asyncio
import logging
import sys

import config

# Longest notification body a desktop toast will render sensibly.
_MAX_NOTIFICATION_CHARS = 200


class Notifier:
    """Emit a sound and a desktop notification for replies and for failures."""

    def __init__(self, logger: logging.Logger) -> None:
        self._log = logger

    async def notify_reply(self, page_name: str, reply_text: str) -> None:
        """Play a sound and show a desktop toast for a received reply.

        The blocking pieces (audio playback, toast rendering) run in threads so
        the caller's event loop keeps moving.
        """
        await self._dispatch(f"Reply from {page_name}", reply_text)

    async def notify_alert(self, title: str, message: str) -> None:
        """Report a failure condition through the same channels as a reply.

        Used for a page that has gone silent across consecutive cycles and for
        the run halting after repeated failures — the events an operator
        actually needs to be interrupted for.
        """
        self._log.warning("ALERT - %s: %s", title, message)
        print(f"\n!! {title}: {message}\n")
        await self._dispatch(title, message)

    # -- internal helpers ---------------------------------------------------
    async def _dispatch(self, title: str, body: str) -> None:
        """Fan the notification out to sound and desktop toast concurrently."""
        message = self._truncate(body)
        await asyncio.gather(
            asyncio.to_thread(self._play_sound),
            asyncio.to_thread(self._desktop_notification, title, message),
        )

    @staticmethod
    def _truncate(text: str) -> str:
        """Shorten *text* to what a toast can display."""
        if len(text) <= _MAX_NOTIFICATION_CHARS:
            return text
        return text[: _MAX_NOTIFICATION_CHARS - 3] + "..."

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
