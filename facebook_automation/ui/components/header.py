"""Top header: identity, live status, the clock, and the global controls."""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Optional

import streamlit as st

from ui import icons
from ui.components.badges import badge, custom_badge


def _uptime(seconds: Optional[float]) -> str:
    """Render a runner uptime compactly."""
    if not seconds or seconds <= 0:
        return ""
    minutes, _ = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"up {days}d {hours:02d}h"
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
    platform: str = "Messenger",
) -> None:
    """Render the header bar.

    Status is split into three independent signals on purpose. *connected* is
    whether we can reach the data at all, *platform* is which surface is being
    monitored, and *running* is whether our own loop is alive. Collapsing them
    into a single indicator is what makes an outage ambiguous — you can see
    that something is wrong but not which layer broke.
    """
    sync = escape(last_sync) if last_sync else "never"
    up = _uptime(uptime)
    up_html = (f'<span class="hdr-clock">{escape(up)}</span>' if up else "")
    now = datetime.now()

    st.markdown(
        f"""<div class="hdr">
  <div class="hdr-l">
    <div class="hdr-logo">H</div>
    <div style="min-width:0">
      <div class="hdr-title">{escape(title)}</div>
      <div class="hdr-sub">{escape(subtitle)}</div>
    </div>
  </div>
  <div class="hdr-r">
    {custom_badge(platform, "secondary", dot=False)}
    {badge("connected" if connected else "disconnected")}
    {badge("monitoring" if running else "stopped")}
    {up_html}
    <span class="hdr-clock" title="Current time">{now.strftime('%H:%M')}</span>
    <span class="hdr-clock" title="Data last re-read">sync {escape(sync)}</span>
  </div>
</div>""",
        unsafe_allow_html=True,
    )


def _label(icon: str, text: str) -> str:
    """A button label with a leading icon, aligned on the text baseline."""
    return f"{icon}  {text}"


def controls(running: bool) -> dict:
    """Render the global action row; return which buttons were pressed."""
    start_col, stop_col, refresh_col, theme_col, spacer = st.columns(
        [1.15, 1.15, 1.15, 1.25, 5.3], gap="small"
    )
    with start_col:
        start = st.button("Start monitoring", type="primary", disabled=running,
                          width="stretch", key="hdr_start",
                          help="Launch the automation as a background process")
    with stop_col:
        stop = st.button("Stop", disabled=not running, width="stretch",
                         key="hdr_stop", help="Signal the runner to shut down cleanly")
    with refresh_col:
        refresh = st.button("Refresh", width="stretch", key="hdr_refresh",
                            help="Clear the analytics cache and re-read from disk")
    with theme_col:
        dark = bool(st.session_state.get("dark_mode", True))
        toggle = st.button("Light theme" if dark else "Dark theme",
                           width="stretch", key="hdr_theme",
                           help="Switch between the light and dark palette")
    with spacer:
        st.empty()
    return {"start": start, "stop": stop, "refresh": refresh, "theme": toggle}


def now_label() -> str:
    """Timestamp string for the 'last sync' indicator."""
    return datetime.now().strftime("%H:%M:%S")
