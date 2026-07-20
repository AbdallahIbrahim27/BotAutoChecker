"""Dashboard — KPIs, charts, page health and the live activity feed."""
from __future__ import annotations

import streamlit as st

from ui import analytics
from ui.analytics import format_duration
from ui.components import activity, cards, charts, tables
from ui.views.context import DashboardData


def _kpi_specs(data: DashboardData) -> list[dict]:
    """Build the eight headline cards."""
    t, today, yday = data.totals, data.today, data.yesterday
    configured = len(data.configured)
    inactive = configured - data.active_pages
    healthy = sum(1 for p in data.pages if p.health == analytics.HEALTH_HEALTHY)

    # Only the "today" cards carry a trend. Putting a day-over-day delta beside
    # an all-time total reads as though the total moved by that much, which it
    # did not — the comparison and the number would be measuring different things.
    tracked = [p for p in data.pages if p.configured]
    healthy = sum(1 for p in tracked if p.health == analytics.HEALTH_HEALTHY)

    return [
        dict(label="Total Pages", value=str(configured), icon="total", tone="primary",
             subtitle=f"{data.active_pages} active"
                      + (f" · {inactive} inactive" if inactive else "")),
        dict(label="Messages Sent", value=f"{t.sends:,}", icon="sent", tone="primary",
             subtitle="all time"),
        dict(label="Replies Received", value=f"{t.replies:,}", icon="check",
             tone="success", subtitle="all time"),
        dict(label="Reply Rate", value=f"{t.reply_rate:.1f}%", icon="rate",
             tone="success" if t.reply_rate >= 70 else
                  "warning" if t.reply_rate >= 35 else "danger",
             subtitle=f"{t.replies:,} of {t.sends:,} sends"),
        dict(label="Pending Replies", value=f"{t.pending:,}", icon="clock",
             tone="warning", subtitle="sends with no answer"),
        dict(label="Healthy Pages", value=f"{healthy}/{len(tracked)}", icon="healthy",
             tone="success" if tracked and healthy == len(tracked) else "warning",
             subtitle="of configured pages"),
        dict(label="Today's Messages", value=f"{today.sends:,}", icon="up",
             tone="primary", subtitle="vs yesterday",
             delta=analytics.trend(today.sends, yday.sends)),
        dict(label="Today's Replies", value=f"{today.replies:,}", icon="replies",
             tone="success", subtitle="vs yesterday",
             delta=analytics.trend(today.replies, yday.replies)),
    ]


def render(data: DashboardData) -> None:
    """Render the main dashboard."""
    cards.section("Overview", "Key metrics across every monitored page")
    cards.kpi_row(_kpi_specs(data), columns=4)

    if not data.has_history:
        cards.section("Getting started")
        cards.empty_state(
            "No monitoring data yet",
            "Press Start in the header to begin. Once the first cycle completes, "
            "metrics and charts will populate automatically.",
            "clock",
        )
        return

    # --- charts row 1 -----------------------------------------------------
    cards.section("Activity", "Sends and replies over time")
    wide, narrow = st.columns([2.1, 1], gap="medium")
    with wide:
        cards.chart_card("Daily monitoring activity",
                         "Sends and replies with the reply-rate trend",
                         charts.daily_monitoring(data.daily))
    with narrow:
        cards.chart_card(
            "Outcome breakdown", "Share of sends that were answered",
            charts.reply_breakdown(data.totals.replies, data.totals.no_replies,
                                   data.totals.skipped, data.totals.errors),
        )

    # --- charts row 2 -----------------------------------------------------
    left, mid, right = st.columns(3, gap="medium")
    with left:
        cards.chart_card("Messages per page", "Total outbound volume",
                         charts.messages_per_page(data.pages, height=280))
    with mid:
        cards.chart_card("Reply rate per page", "Green ≥70%, amber ≥35%",
                         charts.reply_rate_per_page(data.pages, height=280))
    with right:
        cards.chart_card("Overall success rate", "Across every send",
                         charts.success_gauge(data.totals.reply_rate, height=280))

    # --- attempt-level timeline -------------------------------------------
    # Sits above the aggregates on purpose: it is the only chart that shows
    # individual attempts, and a correlated outage is visible here as a shape
    # long before it moves a daily total.
    cards.chart_card(
        "Recent activity timeline",
        "Every recent attempt, by page and outcome",
        charts.activity_timeline(data.history),
    )

    # --- page health + activity ------------------------------------------
    health_col, feed_col = st.columns([1.5, 1], gap="medium")
    with health_col:
        cards.section("Page health", "Worst first")
        tables.page_summary_table(data.pages, key="ov_pages")
    with feed_col:
        cards.section(
            "Recent activity",
            f"avg response {format_duration(data.totals.avg_response)}",
        )
        activity.render(analytics.activity_feed(data.history, limit=40), limit=10)
