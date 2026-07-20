"""Send Messages — the outbound history and the message pool editor."""
from __future__ import annotations

import streamlit as st

import config
import service
from ui import analytics
from ui.components import cards, tables
from ui.views.context import DashboardData


def render(data: DashboardData) -> None:
    """Render the outbound messages screen."""
    cards.section("Messages sent", "Every outbound attempt and its outcome")

    t = data.totals
    cards.kpi_row([
        dict(label="Total Sent", value=f"{t.sends:,}", icon="sent", tone="primary",
             subtitle="all time"),
        dict(label="Today", value=f"{data.today.sends:,}", icon="up", tone="primary",
             subtitle="since midnight",
             delta=analytics.trend(data.today.sends, data.yesterday.sends)),
        dict(label="Skipped", value=f"{t.skipped:,}", icon="skipped", tone="neutral",
             subtitle="page could not be messaged"),
        dict(label="Errors", value=f"{t.errors:,}", icon="error",
             tone="danger" if t.errors else "neutral", subtitle="failed attempts"),
    ], columns=4)

    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
    tables.history_table(data.history, key="msg")

    # --- message pool editor ---------------------------------------------
    cards.section("Message pool", "data/messages.txt")
    st.caption(
        "One message per line. Start a section with `[Page Name]` (matching "
        "pages.csv) to give that page its own questions; lines under `[default]` "
        "are used for any other page. Each page rotates through its own list, "
        "sending a different message each cycle. Changes are picked up at the "
        "start of the next cycle — no restart needed."
    )

    current = ""
    if config.MESSAGES_FILE.exists():
        current = config.MESSAGES_FILE.read_text(encoding="utf-8")

    edited = st.text_area("Messages", value=current, height=280,
                          label_visibility="collapsed", key="msg_editor")

    save_col, _ = st.columns([1.4, 5], gap="small")
    with save_col:
        if st.button("Save messages", type="primary", width="stretch"):
            ok, message = service.save_messages(edited)
            (st.success if ok else st.error)(message)
            if ok:
                st.rerun()
