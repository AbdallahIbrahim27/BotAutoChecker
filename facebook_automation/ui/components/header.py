"""Top header: identity, live status, and the global controls."""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Optional

import streamlit as st

from ui.components.badges import badge, custom_badge


def _uptime(seconds: Optional[float]) -> str:
    """Render a runner uptime compactly."""
    if not seconds or seconds <= 0:
        return ""
    minutes, _ = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"up {hours}h {minutes:02d}m"
    return f"up {minutes}m"


def render(
    title: str,
    subtitle: str,
    running: bool,
    connected: bool,
    last_sync: Optional[str],
    uptime: Optional[float] = None,
) -> None:
    """Render the header bar.

    Status is split into two independent signals on purpose: *connected* is
    whether the machine can reach Facebook at all, *running* is whether our loop
    is active. Collapsing them into one indicator hides which of the two broke.
    """
    sync = escape(last_sync) if last_sync else "never"
    up = _uptime(uptime)
    up_html = f'<span class="hdr-sub">· {up}</span>' if up else ""

    st.markdown(
        f"""<div class="hdr">
  <div class="hdr-l">
    <div class="hdr-logo">◆</div>
    <div style="min-width:0">
      <div class="hdr-title">{escape(title)}</div>
      <div class="hdr-sub">{escape(subtitle)}</div>
    </div>
  </div>
  <div class="hdr-r">
    {badge("connected" if connected else "disconnected")}
    {badge("monitoring" if running else "stopped")}
    {custom_badge(f"synced {sync}", "neutral", dot=False)}
    {up_html}
  </div>
</div>""",
        unsafe_allow_html=True,
    )


def controls(running: bool) -> dict:
    """Render the global action row; return which buttons were pressed."""
    start_col, stop_col, refresh_col, theme_col, spacer = st.columns(
        [1.1, 1.1, 1.1, 1.1, 5.6], gap="small"
    )
    with start_col:
        start = st.button("▶  Start", type="primary", disabled=running,
                          width="stretch", key="hdr_start")
    with stop_col:
        stop = st.button("■  Stop", disabled=not running, width="stretch",
                         key="hdr_stop")
    with refresh_col:
        refresh = st.button("↻  Refresh", width="stretch", key="hdr_refresh")
    with theme_col:
        dark = bool(st.session_state.get("dark_mode", False))
        toggle = st.button("☀  Light" if dark else "☾  Dark", width="stretch",
                           key="hdr_theme")
    with spacer:
        st.empty()
    return {"start": start, "stop": stop, "refresh": refresh, "theme": toggle}


def now_label() -> str:
    """Timestamp string for the 'last sync' indicator."""
    return datetime.now().strftime("%H:%M:%S")
