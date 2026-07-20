"""Local control panel for the Facebook Messenger automation.

Run it on your own machine (where there is a display) with::

    streamlit run dashboard.py

Design: the automation itself is **not** executed inside Streamlit. Streamlit's
script re-runs on every interaction and an infinite asyncio loop would block it,
so this dashboard launches ``main.py`` as a separate background process. That
keeps the visible Chromium window, manual login and desktop notifications
working exactly as when run from the terminal, and the dashboard reads the files
that process writes to show live status.

**This is a privileged control surface**: it can start and stop the runner,
rewrite the list of URLs an authenticated browser visits, and delete stored
conversation content. It binds to localhost (see ``.streamlit/config.toml``)
and, when ``FBA_DASHBOARD_TOKEN`` is set, requires that token first.

This module is deliberately thin — routing and chrome only. Process control and
data access live in :mod:`service`; everything visual lives under :mod:`ui`.
Functions that tests and older callers referenced are re-exported at the bottom.
"""
from __future__ import annotations

import hmac
import time

import streamlit as st

import config
import service
from ui import theme
from ui.components import header as header_component
from ui.components import sidebar as sidebar_component
from ui.views import analytics_view, logs, messages, overview, pages_view, replies
from ui.views import settings as settings_view
from ui.views.context import load

APP_VERSION = "2.0.0"

# Nav label -> (view module, page subtitle)
ROUTES = {
    "Dashboard":        (overview, "Live overview of every monitored page"),
    "Send Messages":    (messages, "Outbound history and the message pool"),
    "Received Replies": (replies, "Answers captured from monitored pages"),
    "Pages":            (pages_view, "Per-page analytics and target list"),
    "Analytics":        (analytics_view, "Trends across the full history"),
    "Settings":         (settings_view, "Configuration and data management"),
    "Logs":             (logs, "Diagnostics and the event stream"),
}


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def require_token() -> bool:
    """Gate the dashboard behind ``FBA_DASHBOARD_TOKEN`` when one is configured.

    Streamlit ships no authentication primitive, and this page can start
    processes, rewrite the target list and delete data. With no token set the
    dashboard relies solely on the localhost bind, which is fine for single-user
    desktop use; setting one makes exposing the port safe.
    """
    expected = config.DASHBOARD_TOKEN
    if not expected:
        return True
    if st.session_state.get("_authenticated"):
        return True

    _, middle, _ = st.columns([1, 1.4, 1])
    with middle:
        st.markdown("<div style='height:14vh'></div>", unsafe_allow_html=True)
        st.markdown(
            '<div class="card" style="text-align:center">'
            '<div class="hdr-logo" style="margin:0 auto .8rem">◆</div>'
            '<div style="font-size:1.05rem;font-weight:650;color:var(--text)">'
            'Authentication required</div>'
            '<div class="kpi-sub" style="margin-top:.25rem">'
            'Set by FBA_DASHBOARD_TOKEN in this environment.</div></div>',
            unsafe_allow_html=True,
        )
        supplied = st.text_input("Access token", type="password",
                                 label_visibility="collapsed",
                                 placeholder="Access token")
        if st.button("Unlock", type="primary", width="stretch"):
            # Constant-time comparison: a plain == leaks the secret's length and
            # prefix through response timing.
            if hmac.compare_digest(supplied, expected):
                st.session_state["_authenticated"] = True
                st.rerun()
            else:
                st.error("Incorrect token.")
    return False


# ---------------------------------------------------------------------------
# Chrome
# ---------------------------------------------------------------------------
def _platform_label(data) -> str:
    """Name the platform(s) being monitored, for the header badge.

    Shows the single platform when only one is configured, and a count when
    targets span both - the operator needs to know at a glance that an
    Instagram outage is in scope, not just a Messenger one.
    """
    counts = getattr(data, "platform_counts", {}) or {}
    if not counts:
        return "No targets"
    if len(counts) == 1:
        return next(iter(counts)).title()
    return " · ".join(f"{n} {key}" for key, n in sorted(counts.items()))


def _handle_controls(actions: dict) -> None:
    """Apply whichever global control was pressed."""
    if actions["theme"]:
        st.session_state["dark_mode"] = not st.session_state.get("dark_mode", True)
        st.rerun()
    if actions["refresh"]:
        st.cache_data.clear()
        st.session_state["last_sync"] = header_component.now_label()
        st.rerun()
    if actions["start"]:
        ok, message = service.start_runner()
        st.toast(message, icon="▶" if ok else "!")
        time.sleep(1.0)
        st.rerun()
    if actions["stop"]:
        ok, message = service.stop_runner()
        st.toast(message, icon="■" if ok else "!")
        time.sleep(1.0)
        st.rerun()


def _auto_refresh(running: bool) -> None:
    """Optional polling refresh, controlled from the sidebar."""
    with st.sidebar:
        st.markdown("<div style='height:.5rem'></div>", unsafe_allow_html=True)
        auto = st.toggle("Auto-refresh", value=running, key="auto_refresh")
        if auto:
            interval = st.select_slider(
                "Every", options=[5, 10, 15, 30, 60], value=10, key="auto_interval",
                format_func=lambda s: f"{s}s",
            )
            st.caption(f"Refreshing every {interval}s")
    if st.session_state.get("auto_refresh"):
        time.sleep(st.session_state.get("auto_interval", 10))
        st.session_state["last_sync"] = header_component.now_label()
        st.rerun()


def render() -> None:
    """Render the whole dashboard."""
    st.set_page_config(
        page_title="BotChecker · Helm",
        page_icon="◆",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # Dark is the default: helm.vision is a dark product and this dashboard
    # is meant to read as part of it, so dark is the intended appearance
    # rather than an opt-in. theme.is_dark() owns that default.
    dark = theme.is_dark()
    theme.inject(dark)

    if not require_token():
        return

    data = load()
    active = sidebar_component.render(
        active=st.session_state.get("active_page", "Dashboard"),
        dark=dark, running=data.running, version=APP_VERSION,
        active_pages=data.active_pages,
    )
    st.session_state["active_page"] = active

    view, subtitle = ROUTES.get(active, ROUTES["Dashboard"])

    header_component.render(
        title=active,
        subtitle=subtitle,
        running=data.running,
        connected=service.file_mtime(config.HISTORY_CSV) > 0 or data.active_pages > 0,
        last_sync=st.session_state.get("last_sync") or header_component.now_label(),
        uptime=data.uptime,
        platform=_platform_label(data),
    )
    _handle_controls(header_component.controls(data.running))

    view.render(data)
    _auto_refresh(data.running)


# ---------------------------------------------------------------------------
# Backwards-compatible re-exports
# ---------------------------------------------------------------------------
# Process control and data access moved to service.py. These aliases keep older
# imports (and the existing test-suite) working without a churn of call sites.
read_pid = service.read_pid
clear_pid = service.clear_pid
is_running = service.is_running
start_runner = service.start_runner
stop_runner = service.stop_runner
save_messages = service.save_messages
save_pages = service.save_pages
load_stats = service.load_stats
tail = service.tail
load_csv = service.read_csv
psutil = service.psutil
PID_FILE = service.PID_FILE
MAIN_SCRIPT = service.MAIN_SCRIPT
_read_record = service._read_record
_write_record = service._write_record
_is_tracked_runner = service._is_tracked_runner
_pid_alive = service._pid_alive


if __name__ == "__main__":
    render()
