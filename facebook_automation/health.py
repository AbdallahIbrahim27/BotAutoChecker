"""Per-page health tracking and alert transitions.

This is the signal the tool exists to produce. Sending a message and reading a
reply is only the measurement; what an operator needs to know is *when a page
stopped answering* and *when it recovered*.

Alerting on transitions rather than on every event is deliberate. A page that
has been silent for six hours should produce one alert, not one per cycle —
otherwise the notification stream becomes noise and gets ignored, which is the
same as having no alerting at all.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional

import config


class Transition(Enum):
    """A change in a page's health worth reporting."""

    WENT_DOWN = "went_down"
    RECOVERED = "recovered"


@dataclass
class _PageState:
    """Mutable per-page counters."""

    consecutive_no_reply: int = 0
    alerted: bool = False
    ever_replied: bool = False


@dataclass
class PageHealth:
    """Track consecutive silence per page and report only state changes."""

    threshold: int = -1
    _states: Dict[str, _PageState] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.threshold < 0:
            self.threshold = config.NO_REPLY_ALERT_THRESHOLD

    def _state(self, page_name: str) -> _PageState:
        return self._states.setdefault(page_name, _PageState())

    def record_reply(self, page_name: str) -> Optional[Transition]:
        """Record that *page_name* answered.

        Returns :attr:`Transition.RECOVERED` only if the page was previously
        reported as down, so a healthy page never generates notifications.
        """
        state = self._state(page_name)
        was_alerted = state.alerted
        state.consecutive_no_reply = 0
        state.alerted = False
        state.ever_replied = True
        return Transition.RECOVERED if was_alerted else None

    def record_no_reply(self, page_name: str) -> Optional[Transition]:
        """Record that *page_name* stayed silent for a cycle.

        Returns :attr:`Transition.WENT_DOWN` on the cycle where the consecutive
        silence count first reaches the threshold, and ``None`` on every cycle
        after that — the page is already known to be down.
        """
        state = self._state(page_name)
        state.consecutive_no_reply += 1
        if state.alerted or state.consecutive_no_reply < self.threshold:
            return None
        state.alerted = True
        return Transition.WENT_DOWN

    def record_skip(self, page_name: str) -> None:
        """Record that *page_name* could not be messaged at all.

        A skipped page is a configuration or permission problem rather than an
        unresponsive chatbot, so it does not feed the silence counter — that
        would misreport "your bot is down" when the real cause is a broken link.
        """
        self._state(page_name).consecutive_no_reply = 0

    def consecutive_no_reply(self, page_name: str) -> int:
        """How many consecutive cycles *page_name* has stayed silent."""
        return self._state(page_name).consecutive_no_reply

    def is_down(self, page_name: str) -> bool:
        """Whether *page_name* is currently in the alerted (down) state."""
        return self._state(page_name).alerted

    def down_pages(self) -> Dict[str, int]:
        """Return ``{page name: consecutive silent cycles}`` for every down page."""
        return {
            name: state.consecutive_no_reply
            for name, state in self._states.items()
            if state.alerted
        }
