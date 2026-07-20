"""Settings — runtime configuration, data retention and destructive actions."""
from __future__ import annotations

import streamlit as st

import config
import service
from ui.components import cards, dialogs
from ui.views.context import DashboardData

_SETTINGS = [
    ("SEND_INTERVAL", "Seconds to sleep after each full pass over pages", "s"),
    ("WAIT_REPLY", "Maximum seconds to wait for a reply (polled)", "s"),
    ("REPLY_POLL_INTERVAL", "Seconds between thread re-reads while waiting", "s"),
    ("RETRY_COUNT", "Attempts before giving up on a page", ""),
    ("TIMEOUT", "Default Playwright timeout", "ms"),
    ("NO_REPLY_ALERT_THRESHOLD", "Silent cycles before a page is reported down", ""),
    ("MAX_CONSECUTIVE_FAILURES", "Failed cycles before the run halts and alerts", ""),
    ("MAX_SCREENSHOTS", "Newest screenshots kept on disk", ""),
    ("LOG_RETENTION_DAYS", "Age at which history and reply rows are dropped", "d"),
]


def _config_table() -> None:
    """Show the effective configuration and how to override it."""
    rows = []
    for name, description, unit in _SETTINGS:
        value = getattr(config, name, "—")
        rows.append(
            f'<tr>'
            f'<td style="padding:.5rem .7rem;font-family:var(--mono);font-size:.78rem;'
            f'color:var(--primary);white-space:nowrap">FBA_{name}</td>'
            f'<td style="padding:.5rem .7rem;font-size:.82rem;font-weight:620;'
            f'color:var(--text);white-space:nowrap">{value}{unit}</td>'
            f'<td style="padding:.5rem .7rem;font-size:.8rem;color:var(--text-muted)">'
            f'{description}</td>'
            f'</tr>'
        )
    st.markdown(
        f"""<div class="card" style="padding:.4rem">
  <table style="width:100%;border-collapse:collapse">
    <thead><tr style="border-bottom:1px solid var(--border)">
      <th style="text-align:left;padding:.5rem .7rem;font-size:.7rem;
                 text-transform:uppercase;letter-spacing:.06em;
                 color:var(--text-subtle)">Environment variable</th>
      <th style="text-align:left;padding:.5rem .7rem;font-size:.7rem;
                 text-transform:uppercase;letter-spacing:.06em;
                 color:var(--text-subtle)">Value</th>
      <th style="text-align:left;padding:.5rem .7rem;font-size:.7rem;
                 text-transform:uppercase;letter-spacing:.06em;
                 color:var(--text-subtle)">Meaning</th>
    </tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</div>""",
        unsafe_allow_html=True,
    )


def _danger_zone(data: DashboardData) -> None:
    """Render the four destructive maintenance actions."""
    cards.section("Danger zone", "Irreversible data operations")

    running_warning = (
        "The automation is running and will keep appending new rows. "
        "Stop it first if you want a clean slate."
        if data.running else None
    )

    cards.info_card(
        "Everything here is archived before deletion",
        "A timestamped copy is written to <code>logs/archive/</code> first, so an "
        "accidental confirmation can still be recovered. These files hold "
        "conversation content from third-party pages that exists nowhere else.",
        icon="flag", tone="warning",
    )
    st.markdown("<div style='height:.7rem'></div>", unsafe_allow_html=True)

    history_rows = len(data.history)
    reply_rows = len(data.replies)

    col_a, col_b = st.columns(2, gap="medium")

    with col_a:
        result = dialogs.destructive_action(
            key="clear_history",
            button_label=f"Clear message history  ({history_rows:,} rows)",
            question="Are you sure you want to permanently delete all sent "
                     "message history?",
            detail=f"This removes all {history_rows:,} rows from history.csv, "
                   "including every send, no-reply and error record. Charts and "
                   "page analytics derived from it will reset.",
            confirm_label="Yes, delete history",
            on_confirm=service.clear_history,
            warning=running_warning,
        )
        _report(result)

        result = dialogs.destructive_action(
            key="clear_cache",
            button_label="Clear analytics cache",
            question="Clear the cached analytics?",
            detail="Discards the memoised DataFrames so every chart and table is "
                   "recomputed from the CSV logs on the next render. No data is "
                   "deleted — this is safe.",
            confirm_label="Yes, clear cache",
            on_confirm=_clear_cache,
        )
        _report(result)

    with col_b:
        result = dialogs.destructive_action(
            key="clear_replies",
            button_label=f"Clear received replies  ({reply_rows:,} rows)",
            question="Are you sure you want to permanently delete all received "
                     "replies?",
            detail=f"This removes all {reply_rows:,} rows from replies.csv. The "
                   "message history is left untouched.",
            confirm_label="Yes, delete replies",
            on_confirm=service.clear_replies,
            warning=running_warning,
        )
        _report(result)

        result = dialogs.destructive_action(
            key="clear_everything",
            button_label="Clear everything",
            question="Are you sure you want to permanently delete all data?",
            detail=f"This clears message history ({history_rows:,} rows), received "
                   f"replies ({reply_rows:,} rows), the error log, the analytics "
                   "cache and the cumulative statistics. Everything is archived "
                   "first, but the dashboard will start from zero.",
            confirm_label="Yes, delete everything",
            on_confirm=_clear_everything,
            warning=running_warning,
        )
        _report(result)

    _archive_list()


def _clear_cache() -> service.ClearResult:
    """Drop the memoised frames."""
    st.cache_data.clear()
    return service.ClearResult(True, "Analytics cache cleared.")


def _clear_everything() -> service.ClearResult:
    """Run every clear action in sequence and summarise the result."""
    results = [
        service.clear_history(),
        service.clear_replies(),
        service.clear_logs(),
        service.reset_statistics(),
    ]
    st.cache_data.clear()
    failures = [r.message for r in results if not r.ok]
    if failures:
        return service.ClearResult(False, " ".join(failures))
    return service.ClearResult(
        True, "Cleared history, replies, error log, statistics and cache."
    )


def _report(result) -> None:
    """Surface a ClearResult, mentioning where the archive went."""
    if result is None:
        return
    if result.ok:
        note = f" Archived to `{result.archived.name}`." if result.archived else ""
        st.success(result.message + note)
        st.rerun()
    else:
        st.error(result.message)


def _archive_list() -> None:
    """List existing archives so recovery is discoverable."""
    archives = service.archived_files()
    if not archives:
        return
    with st.expander(f"Archived copies ({len(archives)})", expanded=False):
        st.caption(f"Stored in `{service.ARCHIVE_DIR}`")
        for path in archives[:20]:
            size_kb = path.stat().st_size / 1024
            st.markdown(
                f'<div style="display:flex;justify-content:space-between;'
                f'padding:.32rem 0;border-bottom:1px solid var(--border);'
                f'font-size:.82rem">'
                f'<span style="font-family:var(--mono);color:var(--text)">{path.name}</span>'
                f'<span style="color:var(--text-subtle)">{size_kb:,.1f} KB</span></div>',
                unsafe_allow_html=True,
            )


def render(data: DashboardData) -> None:
    """Render the settings screen."""
    cards.section("Configuration", "Effective values for this run")
    st.caption(
        "Defaults live in `config.py`. Override any of them with the matching "
        "environment variable, then restart the automation — for example "
        "`FBA_WAIT_REPLY=90`. An invalid value fails at startup with a clear "
        "message rather than silently reverting."
    )
    _config_table()

    cards.section("Session", "Paths and runtime state")
    left, right = st.columns(2, gap="medium")
    with left:
        cards.info_card(
            "Data locations",
            f"History &nbsp;<code>{config.HISTORY_CSV.name}</code><br>"
            f"Replies &nbsp;<code>{config.REPLIES_CSV.name}</code><br>"
            f"Session &nbsp;<code>{config.SESSION_DIR}</code>",
            icon="total", tone="primary",
        )
    with right:
        cards.info_card(
            "Credentials warning",
            "The session directory holds live Facebook cookies. Never copy, zip "
            "or share it. Use <code>python scripts/package.py</code> to build a "
            "distributable, or set <code>FBA_SESSION_DIR</code> to move it "
            "outside the project.",
            icon="credentials", tone="danger",
        )

    _danger_zone(data)
