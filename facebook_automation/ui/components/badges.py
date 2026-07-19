"""Status badges.

Every status the product can show is enumerated here with a fixed tone, so the
same concept never appears green on one screen and grey on another. Callers ask
for a semantic status, not a colour.
"""
from __future__ import annotations

from html import escape

from ui.analytics import (HEALTH_DEGRADED, HEALTH_DOWN, HEALTH_HEALTHY,
                          HEALTH_UNKNOWN)

# status key -> (label, tone, icon, pulsing)
_STATUS = {
    "connected":    ("Connected", "success", "", False),
    "disconnected": ("Disconnected", "danger", "", False),
    "monitoring":   ("Monitoring", "success", "", True),
    "stopped":      ("Stopped", "danger", "", False),
    "sending":      ("Sending", "primary", "", True),
    "reply":        ("Reply received", "success", "", False),
    "waiting":      ("Waiting", "warning", "", False),
    "no_reply":     ("No reply", "warning", "", False),
    "error":        ("Error", "danger", "", False),
    "skipped":      ("Skipped", "neutral", "", False),
    "idle":         ("Idle", "neutral", "", False),
    "inactive":     ("Inactive", "neutral", "", False),
    "archived":     ("Archived", "neutral", "", False),
}

_HEALTH_TONE = {
    HEALTH_HEALTHY: ("Healthy", "success"),
    HEALTH_DEGRADED: ("Degraded", "warning"),
    HEALTH_DOWN: ("Down", "danger"),
    HEALTH_UNKNOWN: ("No data", "neutral"),
}


def badge(status: str, label: str | None = None) -> str:
    """Return badge markup for a known *status* key."""
    text, tone, _icon, pulsing = _STATUS.get(
        status, (status.replace("_", " ").title(), "neutral", "", False)
    )
    dot_class = "dot dot-live" if pulsing else "dot"
    return (
        f'<span class="badge badge-{tone}">'
        f'<span class="{dot_class}"></span>{escape(label or text)}</span>'
    )


def health_badge(health: str) -> str:
    """Return a badge for a :mod:`ui.analytics` health value."""
    text, tone = _HEALTH_TONE.get(health, ("Unknown", "neutral"))
    return f'<span class="badge badge-{tone}"><span class="dot"></span>{text}</span>'


def custom_badge(text: str, tone: str = "neutral", dot: bool = True) -> str:
    """Return a badge with arbitrary text in one of the semantic tones."""
    marker = '<span class="dot"></span>' if dot else ""
    return f'<span class="badge badge-{tone}">{marker}{escape(text)}</span>'


def runner_badge(running: bool) -> str:
    """Badge describing whether the automation loop is active."""
    return badge("monitoring" if running else "stopped")


def outcome_badge(outcome: str) -> str:
    """Badge for a history row's outcome."""
    return badge({"Reply": "reply", "No reply": "no_reply",
                  "Skipped": "skipped", "Error": "error"}.get(outcome, "idle"))
