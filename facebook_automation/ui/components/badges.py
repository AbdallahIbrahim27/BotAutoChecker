"""Status badges.

Every status the product can show is enumerated here with a fixed tone, so the
same concept never appears green on one screen and grey on another. Callers ask
for a semantic status, not a colour.
"""
from __future__ import annotations

from html import escape

from ui.analytics import (HEALTH_DEGRADED, HEALTH_DOWN, HEALTH_HEALTHY,
                          HEALTH_UNKNOWN)

# status key -> (label, tone, pulsing)
#
# Every status the product can show is enumerated here exactly once. The point
# is that a concept cannot drift between screens: "Stopped" is danger-toned
# everywhere or nowhere. `pulsing` is reserved for genuinely live states — it is
# the only animation on an idle page, so spending it on anything static would
# cost it its meaning.
_STATUS = {
    # connection / lifecycle
    "connected":    ("Connected", "success", False),
    "disconnected": ("Disconnected", "danger", False),
    "monitoring":   ("Monitoring", "success", True),
    "stopped":      ("Stopped", "danger", False),
    "idle":         ("Idle", "neutral", False),
    "inactive":     ("Inactive", "neutral", False),
    # in-flight
    "sending":      ("Sending", "secondary", True),
    "waiting":      ("Waiting", "warning", True),
    # outcomes
    "reply":        ("Reply received", "success", False),
    "success":      ("Success", "success", False),
    "no_reply":     ("No reply", "warning", False),
    "failed":       ("Failed", "danger", False),
    "error":        ("Error", "danger", False),
    "skipped":      ("Skipped", "neutral", False),
    "archived":     ("Archived", "neutral", False),
}

_HEALTH_TONE = {
    HEALTH_HEALTHY: ("Healthy", "success"),
    HEALTH_DEGRADED: ("Degraded", "warning"),
    HEALTH_DOWN: ("Down", "danger"),
    HEALTH_UNKNOWN: ("No data", "neutral"),
}


def badge(status: str, label: str | None = None) -> str:
    """Return badge markup for a known *status* key.

    An unknown status degrades to a neutral badge with a title-cased label
    rather than raising — a status we forgot to enumerate should look plain,
    not take the page down.
    """
    text, tone, pulsing = _STATUS.get(
        status, (status.replace("_", " ").title(), "neutral", False)
    )
    dot_class = "dot dot-live" if pulsing else "dot"
    # role="status" so a screen reader announces state changes (a page going
    # down, monitoring starting) without the user having to hunt for them.
    return (
        f'<span class="badge badge-{tone}" role="status">'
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


# Platform -> badge tone. Instagram takes the violet secondary rather than the
# lime primary, so the two products are distinguishable at a glance without
# either looking more important than the other.
_PLATFORM_TONE = {
    "messenger": ("Messenger", "info"),
    "instagram": ("Instagram", "secondary"),
}


def platform_badge(platform_key: str) -> str:
    """Badge naming the product a conversation lives on."""
    label, tone = _PLATFORM_TONE.get(
        platform_key, (platform_key.title() or "Unknown", "neutral"))
    return f'<span class="badge badge-{tone}">{escape(label)}</span>'
