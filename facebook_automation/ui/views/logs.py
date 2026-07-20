"""Logs — the error log and the full event stream."""
from __future__ import annotations

import streamlit as st

import config
import service
from ui import analytics
from ui.components import activity, cards
from ui.views.context import DashboardData

_LEVELS = ("CRITICAL", "ERROR", "WARNING")


def _level_counts(text: str) -> dict:
    """Count log lines by severity."""
    return {level: text.count(f"| {level}") for level in _LEVELS}


def render(data: DashboardData) -> None:
    """Render the logs screen."""
    cards.section("Logs", "Diagnostics written by the automation")

    raw = service.tail(config.ERROR_LOG, lines=1000)
    counts = _level_counts(raw)

    cards.kpi_row([
        dict(label="Critical", value=str(counts["CRITICAL"]), icon="error",
             tone="danger" if counts["CRITICAL"] else "neutral",
             subtitle="halting failures"),
        dict(label="Errors", value=str(counts["ERROR"]), icon="warning",
             tone="danger" if counts["ERROR"] else "neutral",
             subtitle="recorded in errors.log"),
        dict(label="Warnings", value=str(counts["WARNING"]), icon="flag",
             tone="warning" if counts["WARNING"] else "neutral",
             subtitle="including skipped pages"),
        dict(label="Log Size", value=_size(), icon="total", tone="neutral",
             subtitle="rotates at 2 MB"),
    ], columns=4)

    tab_events, tab_errors = st.tabs(["Event stream", "errors.log"])

    with tab_events:
        cards.section("All events", "Newest first, from the message history")
        if not data.has_history:
            cards.empty_state(
                "No events recorded yet",
                "Events appear as the automation sends messages and reads replies.",
                "clock",
            )
        else:
            limit = st.slider("Events to show", 10, 200, 50, step=10,
                              key="log_limit")
            activity.render(
                analytics.activity_feed(data.history, limit=limit), limit=limit
            )

    with tab_errors:
        cards.section("Error log", "Last 1000 lines")
        if not raw.strip():
            cards.empty_state(
                "No errors logged",
                "Warnings and errors from the automation will appear here.",
                "check",
            )
        else:
            st.code(raw, language="text")


def _size() -> str:
    """Human-readable size of the error log."""
    try:
        kb = config.ERROR_LOG.stat().st_size / 1024
    except OSError:
        return "0 KB"
    return f"{kb / 1024:.1f} MB" if kb >= 1024 else f"{kb:.0f} KB"
