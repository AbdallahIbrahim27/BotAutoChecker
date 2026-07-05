"""Local Streamlit control panel for the Facebook Messenger automation.

Run it on your own machine (where there is a display) with::

    streamlit run dashboard.py

Design: the automation itself is **not** executed inside Streamlit. Streamlit's
script re-runs on every interaction and an infinite asyncio loop would block it,
so instead this dashboard launches ``main.py`` as a separate background process.
That keeps the visible Chromium window, manual login and desktop notifications
working exactly as when run from the terminal. The dashboard then reads the
files ``main.py`` writes (``stats.json``, ``history.csv``, ``replies.csv``,
``errors.log``) to show live status.

The running process is tracked via a small PID file so the dashboard can be
closed and reopened without losing control of an active run.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd
import streamlit as st

import config

try:
    import psutil
except ImportError:  # pragma: no cover - psutil is listed in requirements
    psutil = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform.startswith("win")
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
PID_FILE: Path = config.LOGS_DIR / ".runner.pid"
MAIN_SCRIPT: Path = config.BASE_DIR / "main.py"


# ---------------------------------------------------------------------------
# Background-process control
# ---------------------------------------------------------------------------
def read_pid() -> Optional[int]:
    """Return the tracked runner PID, or ``None`` if there is no PID file."""
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError):
        return None


def clear_pid() -> None:
    """Remove the PID file if present."""
    try:
        PID_FILE.unlink()
    except FileNotFoundError:
        pass


def _pid_alive(pid: int) -> bool:
    """Return ``True`` if *pid* is a live process (psutil preferred)."""
    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
        except psutil.Error:
            return False
    # Fallback without psutil: ask the OS task list (never use os.kill on
    # Windows for liveness - there signal 0 still terminates the process).
    if IS_WINDOWS:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True, text=True,
        )
        return str(pid) in out.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_running() -> bool:
    """Whether the tracked automation process is currently alive."""
    pid = read_pid()
    if pid is None:
        return False
    if _pid_alive(pid):
        return True
    clear_pid()
    return False


def _wait_exit(pid: int, timeout: float) -> bool:
    """Poll until *pid* exits or *timeout* seconds elapse."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.4)
    return not _pid_alive(pid)


def _kill_tree(pid: int) -> None:
    """Force-terminate *pid* and all of its children (e.g. the Chromium tree)."""
    if psutil is not None:
        try:
            parent = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return
        procs = parent.children(recursive=True) + [parent]
        for proc in procs:
            try:
                proc.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(procs, timeout=5)
        for proc in alive:
            try:
                proc.kill()
            except psutil.Error:
                pass
        return
    # Fallback: taskkill the whole tree on Windows.
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def start_runner() -> Tuple[bool, str]:
    """Launch ``main.py`` as a background process if not already running."""
    if is_running():
        return False, "Automation is already running."
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    creationflags = CREATE_NEW_PROCESS_GROUP if IS_WINDOWS else 0
    try:
        proc = subprocess.Popen(
            [sys.executable, str(MAIN_SCRIPT)],
            cwd=str(config.BASE_DIR),
            creationflags=creationflags,
        )
    except Exception as exc:  # pragma: no cover - launch failure
        return False, f"Failed to start: {exc}"
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    return True, f"Started automation (PID {proc.pid})."


def stop_runner() -> Tuple[bool, str]:
    """Stop the background process gracefully, then force-kill if needed."""
    pid = read_pid()
    if pid is None or not _pid_alive(pid):
        clear_pid()
        return False, "Automation is not running."

    # Attempt a graceful shutdown first so main.py can close the browser cleanly.
    try:
        if IS_WINDOWS:
            os.kill(pid, signal.CTRL_BREAK_EVENT)
        else:
            os.kill(pid, signal.SIGINT)
    except Exception:
        pass
    _wait_exit(pid, timeout=12)

    if _pid_alive(pid):
        _kill_tree(pid)
        _wait_exit(pid, timeout=5)

    clear_pid()
    return True, "Stopped automation."


# ---------------------------------------------------------------------------
# Data loading helpers
# ---------------------------------------------------------------------------
def load_stats() -> dict:
    """Return the contents of ``stats.json`` (empty dict if missing/invalid)."""
    try:
        return json.loads(config.STATS_JSON.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_csv(path: Path) -> pd.DataFrame:
    """Return a CSV as a DataFrame, or an empty frame if missing/unreadable."""
    try:
        return pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def tail(path: Path, lines: int = 200) -> str:
    """Return the last *lines* lines of a text file (empty string if missing)."""
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    return "\n".join(content.splitlines()[-lines:])


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
def render() -> None:
    """Render the full dashboard."""
    st.set_page_config(page_title=config.APP_NAME, page_icon="💬", layout="wide")
    st.title("💬 Facebook Messenger Automation")
    st.caption(
        "Local control panel. The automation runs as a background process on "
        "this machine so the browser window, manual login and notifications work."
    )

    running = is_running()

    # --- Status + controls ------------------------------------------------
    status_col, start_col, stop_col = st.columns([3, 1, 1])
    with status_col:
        if running:
            st.success(f"● RUNNING  (PID {read_pid()})")
        else:
            st.error("● STOPPED")
    with start_col:
        if st.button("▶ Start", type="primary", disabled=running, use_container_width=True):
            ok, msg = start_runner()
            (st.toast if hasattr(st, "toast") else st.write)(msg)
            time.sleep(1.0)
            st.rerun()
    with stop_col:
        if st.button("■ Stop", disabled=not running, use_container_width=True):
            ok, msg = stop_runner()
            (st.toast if hasattr(st, "toast") else st.write)(msg)
            time.sleep(1.0)
            st.rerun()

    if not running and read_pid() is None:
        st.info(
            "On the first start, a Chromium window opens for you to log into "
            "Facebook manually. After that the session is reused automatically."
        )

    # --- Sidebar ----------------------------------------------------------
    with st.sidebar:
        st.header("View")
        if st.button("🔄 Refresh now", use_container_width=True):
            st.rerun()
        auto = st.checkbox("Auto-refresh", value=running)
        interval = st.slider("Interval (seconds)", 2, 30, 5)
        st.divider()
        st.header("Configuration")
        st.write(
            {
                "SEND_INTERVAL (s)": config.SEND_INTERVAL,
                "WAIT_REPLY (s)": config.WAIT_REPLY,
                "HEADLESS": config.HEADLESS,
                "RETRY_COUNT": config.RETRY_COUNT,
                "TIMEOUT (ms)": config.TIMEOUT,
            }
        )
        st.caption("Edit these in config.py, then restart the automation.")

    monitor_tab, data_tab, logs_tab = st.tabs(["📊 Monitor", "✏️ Data", "📜 Logs"])

    # --- Monitor tab ------------------------------------------------------
    with monitor_tab:
        stats = load_stats()
        cols = st.columns(6)
        cols[0].metric("Cycles", stats.get("cycles", 0))
        cols[1].metric("Sent", stats.get("sent", 0))
        cols[2].metric("Replies", stats.get("replies", 0))
        cols[3].metric("No reply", stats.get("no_reply", 0))
        cols[4].metric("Skipped", stats.get("skipped", 0))
        cols[5].metric("Errors", stats.get("errors", 0))
        if stats.get("started_at"):
            st.caption(
                f"Started: {stats.get('started_at')}  |  "
                f"Last update: {stats.get('last_updated', '-')}"
            )

        st.subheader("Replies received")
        replies = load_csv(config.REPLIES_CSV)
        if replies.empty:
            st.write("No replies recorded yet.")
        else:
            st.dataframe(replies.iloc[::-1], use_container_width=True, hide_index=True)

        st.subheader("History")
        history = load_csv(config.HISTORY_CSV)
        if history.empty:
            st.write("No history yet.")
        else:
            st.dataframe(history.iloc[::-1], use_container_width=True, hide_index=True)

    # --- Data tab ---------------------------------------------------------
    with data_tab:
        st.info("Changes take effect the next time you start the automation.")

        st.subheader("Messages (data/messages.txt)")
        st.caption(
            "One message per line. Start a section with [Page Name] (matching "
            "pages.csv) to give that page its own questions; lines under [default] "
            "are used for any other page. Each page rotates through its own list, "
            "sending a different message each cycle."
        )
        current_msg = ""
        if config.MESSAGES_FILE.exists():
            current_msg = config.MESSAGES_FILE.read_text(encoding="utf-8")
        new_msg = st.text_area("Messages (one per line)", value=current_msg, height=160)
        if st.button("💾 Save messages"):
            config.MESSAGES_FILE.write_text(new_msg.strip() + "\n", encoding="utf-8")
            st.success("Saved messages.txt")

        st.subheader("Pages (data/pages.csv)")
        pages_df = load_csv(config.PAGES_CSV)
        if pages_df.empty:
            pages_df = pd.DataFrame(columns=["PageName", "MessengerURL"])
        edited = st.data_editor(
            pages_df,
            num_rows="dynamic",
            use_container_width=True,
            key="pages_editor",
            column_config={
                "PageName": st.column_config.TextColumn("PageName", required=True),
                "MessengerURL": st.column_config.TextColumn("MessengerURL", required=True),
            },
        )
        if st.button("💾 Save pages"):
            cleaned = edited.dropna(how="all")
            cleaned.to_csv(config.PAGES_CSV, index=False)
            st.success(f"Saved pages.csv ({len(cleaned)} row(s))")

    # --- Logs tab ---------------------------------------------------------
    with logs_tab:
        st.subheader("errors.log (last 200 lines)")
        st.code(tail(config.ERROR_LOG) or "No errors logged.", language="text")

    # --- Auto-refresh -----------------------------------------------------
    if auto:
        time.sleep(interval)
        st.rerun()


if __name__ == "__main__":
    render()
