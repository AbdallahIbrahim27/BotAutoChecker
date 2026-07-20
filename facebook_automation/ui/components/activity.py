"""Live activity feed."""
from __future__ import annotations

from html import escape
from typing import Sequence

import streamlit as st

from ui import icons
from ui.analytics import ActivityEvent, relative_time
from ui.components.cards import empty_state

# kind -> (glyph, text colour, tint, verb)
_KIND = {
    "reply":    ("check",   "var(--success)",    "var(--success-tint)", "Reply from"),
    "no_reply": ("warning", "var(--warning)",    "var(--warning-tint)", "No reply from"),
    "skipped":  ("skipped", "var(--text-muted)", "var(--neutral-tint)", "Skipped"),
    "error":    ("error",   "var(--danger)",     "var(--danger-tint)",  "Error on"),
}

_MAX_DETAIL = 110


def render(events: Sequence[ActivityEvent], limit: int = 12) -> None:
    """Render the feed, newest first."""
    if not events:
        empty_state(
            "No activity yet",
            "Events appear here as messages are sent and replies arrive.",
            "clock",
        )
        return

    rows = []
    for event in list(events)[:limit]:
        glyph, colour, tint, verb = _KIND.get(event.kind, _KIND["error"])
        detail = event.detail.replace("\n", " ").strip()
        if len(detail) > _MAX_DETAIL:
            detail = detail[: _MAX_DETAIL - 1] + "…"
        rows.append(
            f"""<div class="feed-i">
  <span class="feed-ico" style="background:{tint};color:{colour}">{icons.get(glyph, size=14)}</span>
  <div class="feed-b">
    <div class="feed-t">{verb} <b>{escape(event.page)}</b></div>
    <div class="feed-m">{escape(detail)}</div>
  </div>
  <div class="feed-m" style="white-space:nowrap;padding-top:.1rem">
    {escape(relative_time(event.timestamp))}</div>
</div>"""
        )

    st.markdown(
        f'<div class="card" style="padding:.5rem .85rem">'
        f'<div class="feed">{"".join(rows)}</div></div>',
        unsafe_allow_html=True,
    )
