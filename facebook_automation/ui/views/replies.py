"""Received Replies — what the monitored chatbots actually said."""
from __future__ import annotations

import streamlit as st

from ui import analytics
from ui.analytics import format_duration
from ui.components import cards, charts, tables
from ui.views.context import DashboardData


def render(data: DashboardData) -> None:
    """Render the replies screen."""
    cards.section("Replies received", "Answers captured from monitored pages")

    t = data.totals
    responders = sum(1 for p in data.pages if p.replies > 0)
    cards.kpi_row([
        dict(label="Total Replies", value=f"{t.replies:,}", icon="check", tone="success",
             subtitle="all time"),
        dict(label="Today", value=f"{data.today.replies:,}", icon="replies", tone="success",
             subtitle="since midnight",
             delta=analytics.trend(data.today.replies, data.yesterday.replies)),
        dict(label="Reply Rate", value=f"{t.reply_rate:.1f}%", icon="rate",
             tone="success" if t.reply_rate >= 70 else "warning",
             subtitle="of all sends"),
        dict(label="Avg Response", value=format_duration(t.avg_response), icon="clock",
             tone="primary", subtitle="send to reply detected"),
    ], columns=4)

    if not data.has_history:
        st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
        cards.empty_state(
            "No replies have been received",
            "Once a monitored page answers one of your messages it will appear here.",
            "inbox",
        )
        return

    # --- distribution + responders ---------------------------------------
    cards.section("Responsiveness", f"{responders} page(s) currently replying")
    left, right = st.columns([1.4, 1], gap="medium")
    with left:
        cards.chart_card(
            "Response time", "Distribution of send-to-reply durations",
            charts.response_distribution(
                analytics.response_time_distribution(data.history)),
        )
    with right:
        cards.chart_card("Top responders", "Ranked by replies received",
                         charts.top_pages(data.pages, height=280))

    cards.section("All replies", "Searchable log of every captured answer")
    tables.replies_table(data.replies, key="rep")
