"""Analytics — the deeper charts that do not belong on the overview."""
from __future__ import annotations

import streamlit as st

from ui import analytics
from ui.analytics import format_duration
from ui.components import cards, charts
from ui.views.context import DashboardData


def render(data: DashboardData) -> None:
    """Render the analytics screen."""
    cards.section("Analytics", "Trends and distributions across the full history")

    if not data.has_history:
        cards.empty_state(
            "Not enough data to analyse",
            "Analytics appear once the automation has completed at least one cycle.",
            "analytics",
        )
        return

    t = data.totals
    busiest = data.daily.loc[data.daily["Sent"].idxmax()] if not data.daily.empty else None
    cards.kpi_row([
        dict(label="Days Tracked", value=str(len(data.daily)), icon="days",
             tone="primary", subtitle="including idle days"),
        dict(label="Busiest Day", value=str(busiest["Sent"]) if busiest is not None else "0",
             icon="busiest", tone="primary",
             subtitle=str(busiest["Date"]) if busiest is not None else "—"),
        dict(label="Avg Response", value=format_duration(t.avg_response), icon="clock",
             tone="primary", subtitle="send to reply detected"),
        dict(label="Success Rate", value=f"{t.reply_rate:.1f}%", icon="rate",
             tone="success" if t.reply_rate >= 70 else "warning",
             subtitle=f"{t.replies:,} of {t.sends:,} sends"),
    ], columns=4)

    # --- time series ------------------------------------------------------
    cards.section("Over time", "Daily volume")
    left, right = st.columns(2, gap="medium")
    with left:
        cards.chart_card("Messages sent over time", "Outbound volume per day",
                    charts.messages_over_time(data.daily))
    with right:
        cards.chart_card("Replies over time", "Answers captured per day",
                    charts.replies_over_time(data.daily))

    cards.chart_card("Daily monitoring activity",
                "Sends and replies with the reply-rate trend",
                charts.daily_monitoring(data.daily, height=320))

    # --- distributions ----------------------------------------------------
    cards.section("Distribution", "Where activity concentrates")
    heat_col, gauge_col = st.columns([1.7, 1], gap="medium")
    with heat_col:
        cards.chart_card("Messages by hour", "Sends by weekday and hour of day",
                    charts.hourly_heatmap(analytics.hourly_matrix(data.history)))
    with gauge_col:
        cards.chart_card("Success rate", "Share of sends that produced a reply",
                    charts.success_gauge(t.reply_rate))

    # --- per page ---------------------------------------------------------
    cards.section("By page", "Comparative performance")
    a, b = st.columns(2, gap="medium")
    with a:
        cards.chart_card("Messages per page", "Total outbound volume",
                    charts.messages_per_page(data.pages))
    with b:
        cards.chart_card("Reply rate per page", "Green ≥70%, amber ≥35%",
                    charts.reply_rate_per_page(data.pages))

    c, d = st.columns(2, gap="medium")
    with c:
        cards.chart_card("Top performing pages", "Ranked by replies received",
                    charts.top_pages(data.pages))
    with d:
        cards.chart_card("Reply vs no reply", "Outcome breakdown",
                    charts.reply_breakdown(t.replies, t.no_replies, t.skipped,
                                           t.errors))
