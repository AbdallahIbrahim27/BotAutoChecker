"""Live activity feed."""
from __future__ import annotations

from html import escape
from typing import Sequence

import streamlit as st

from ui.analytics import ActivityEvent, relative_time
from ui.components.cards import empty_state

# kind -> (glyph, text colour, tint, verb)
_KIND = {
    "reply":    ("✓", "var(--success-600)", "var(--success-50)", "Reply from"),
    "no_reply": ("!", "var(--warning-600)", "var(--warning-50)", "No reply from"),
    "skipped":  ("–", "var(--text-muted)",  "var(--surface-hover)", "Skipped"),
    "error":    ("×", "var(--danger-600)",  "var(--danger-50)", "Error on"),
}

_MAX_DETAIL = 110


def render(events: Sequence[ActivityEvent], limit: int = 12) -> None:
    """Render the feed, newest first."""
    if not events:
        empty_state(
            "No activity yet",
            "Events appear here as messages are sent and replies arrive.",
            "◷",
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
  <span class="feed-ico" style="background:{tint};color:{colour}">{glyph}</span>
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
