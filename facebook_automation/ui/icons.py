"""Inline SVG icon set.

Replaces the Unicode glyphs the dashboard previously used (``◷ ◎ ▤ ✈ ♥``).
Those were a liability rather than a style choice: they resolve from whatever
font happens to carry them, so they shifted weight, baseline and size between
Windows, macOS and Linux — and several are simply absent from common Windows
fonts, rendering as a tofu box. An inline SVG renders identically everywhere
and inherits its colour from ``currentColor``, so one icon works in both themes
and in every semantic tone without a second asset.

The set is stroke-based at a uniform 1.75px on a 24-unit grid, chosen to sit
alongside DM Sans at the weights Helm uses. Icons are returned as strings so
they compose into the same ``st.markdown(..., unsafe_allow_html=True)`` calls
the components already use.

Usage::

    from ui import icons
    icons.get("send")              # 18px, currentColor
    icons.get("check", size=14)
"""
from __future__ import annotations

# Path data only — the wrapper supplies sizing, colour and stroke attributes,
# so weight can never drift between one icon and the next.
_PATHS = {
    # -- navigation ---------------------------------------------------------
    "dashboard":  '<rect x="3" y="3" width="7" height="9" rx="1.5"/>'
                  '<rect x="14" y="3" width="7" height="5" rx="1.5"/>'
                  '<rect x="14" y="12" width="7" height="9" rx="1.5"/>'
                  '<rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "send":       '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4Z"/>',
    "inbox":      '<path d="M22 12h-6l-2 3h-4l-2-3H2"/>'
                  '<path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89'
                  'A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11Z"/>',
    "pages":      '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>'
                  '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>',
    "analytics":  '<path d="M3 3v16a2 2 0 0 0 2 2h16"/>'
                  '<path d="m19 9-5 5-4-4-3 3"/>',
    "settings":   '<circle cx="12" cy="12" r="3"/>'
                  '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
                  'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09'
                  'A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83'
                  'l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09'
                  'A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83'
                  'l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09'
                  'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83'
                  'l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09'
                  'a1.65 1.65 0 0 0-1.51 1Z"/>',
    "logs":       '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/>'
                  '<path d="M14 2v6h6"/><path d="M8 13h8"/><path d="M8 17h5"/>',

    # -- metrics ------------------------------------------------------------
    "target":     '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/>'
                  '<circle cx="12" cy="12" r="1.4"/>',
    "clock":      '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "pulse":      '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "trend_up":   '<path d="m3 17 6-6 4 4 8-8"/><path d="M17 7h4v4"/>',
    "trend_down": '<path d="m3 7 6 6 4-4 8 8"/><path d="M17 17h4v-4"/>',
    "layers":     '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91'
                  'a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
                  '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>'
                  '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    "calendar":   '<rect x="3" y="4" width="18" height="18" rx="2"/>'
                  '<path d="M16 2v4M8 2v4M3 10h18"/>',
    "bars":       '<path d="M12 20V10M18 20V4M6 20v-4"/>',
    "heart":      '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3'
                  'c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5'
                  'c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
    "hourglass":  '<path d="M5 22h14M5 2h14"/>'
                  '<path d="M17 22v-4.17a2 2 0 0 0-.59-1.42L12 12l-4.41 4.41A2 2 0 0 0 7 17.83V22"/>'
                  '<path d="M7 2v4.17a2 2 0 0 0 .59 1.42L12 12l4.41-4.41A2 2 0 0 0 17 6.17V2"/>',

    # -- status -------------------------------------------------------------
    "check":      '<path d="M20 6 9 17l-5-5"/>',
    "x":          '<path d="M18 6 6 18M6 6l12 12"/>',
    "alert":      '<path d="M12 9v4M12 17h.01"/>'
                  '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3'
                  'L13.71 3.86a2 2 0 0 0-3.42 0Z"/>',
    "flag":       '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1Z"/>'
                  '<path d="M4 22v-7"/>',
    "minus":      '<path d="M5 12h14"/>',
    "shield":     '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01'
                  'C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72'
                  'a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1Z"/>',
    "key":        '<path d="m15.5 7.5 3 3L22 7l-3-3"/>'
                  '<path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/>',

    # -- controls -----------------------------------------------------------
    "play":       '<path d="M6 3.5 20 12 6 20.5Z"/>',
    "stop":       '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "refresh":    '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/>'
                  '<path d="M21 3v5h-5"/>'
                  '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/>'
                  '<path d="M8 16H3v5"/>',
    "moon":       '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "sun":        '<circle cx="12" cy="12" r="4"/>'
                  '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41'
                  'M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    "search":     '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "trash":      '<path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
                  '<path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>'
                  '<path d="M10 11v6M14 11v6"/>',
    "archive":    '<rect x="2" y="3" width="20" height="5" rx="1"/>'
                  '<path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
    "info":       '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
    "link":       '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
                  '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "power":      '<path d="M12 2v10"/><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/>',
    "database":   '<ellipse cx="12" cy="5" rx="9" ry="3"/>'
                  '<path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
}

# Semantic aliases, so a view asks for what a thing *means* rather than what it
# looks like. Renaming an icon then touches one line here, not every caller.
_ALIASES = {
    "sent": "send", "reply": "check", "replies": "inbox", "rate": "target",
    "pending": "hourglass", "healthy": "heart", "error": "x", "warning": "alert",
    "skipped": "minus", "up": "trend_up", "down": "trend_down",
    "total": "layers", "days": "calendar", "busiest": "bars",
    "connected": "link", "monitoring": "pulse", "credentials": "key",
    "configured": "layers", "active": "target", "degraded": "alert",
}


def get(name: str, size: int = 18, stroke: float = 1.75) -> str:
    """Return inline SVG markup for *name*, coloured by ``currentColor``.

    An unknown name returns an empty string rather than raising — a missing
    icon should leave a small gap in a dashboard, not take the page down.
    """
    key = _ALIASES.get(name, name)
    path = _PATHS.get(key)
    if path is None:
        return ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true" focusable="false" '
        f'style="display:block;flex:none">{path}</svg>'
    )


def exists(name: str) -> bool:
    """Whether *name* resolves to an icon."""
    return _ALIASES.get(name, name) in _PATHS


def names() -> list:
    """Every canonical icon name, for tests and tooling."""
    return sorted(_PATHS)
