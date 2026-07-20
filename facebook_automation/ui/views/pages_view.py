"""Pages — per-page analytics cards and the target list editor."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
import service
from ui import analytics
from ui.components import cards, tables
from ui.views.context import DashboardData


def render(data: DashboardData) -> None:
    """Render the pages screen."""
    down = [p for p in data.pages if p.health == analytics.HEALTH_DOWN]
    degraded = [p for p in data.pages if p.health == analytics.HEALTH_DEGRADED]

    cards.section("Monitored pages", f"{len(data.pages)} page(s) tracked")
    cards.kpi_row([
        dict(label="Configured", value=str(len(data.configured)), icon="total",
             tone="primary", subtitle="rows in pages.csv"),
        dict(label="Active", value=str(data.active_pages), icon="active", tone="primary",
             subtitle=" · ".join(f"{n} {k}" for k, n in
                                 sorted(data.platform_counts.items()))
                      or "with a valid URL"),
        dict(label="Degraded", value=str(len(degraded)), icon="warning",
             tone="warning" if degraded else "neutral",
             subtitle="missed the last send"),
        dict(label="Down", value=str(len(down)), icon="error",
             tone="danger" if down else "neutral",
             subtitle="silent 2+ runs in a row"),
    ], columns=4)

    if down:
        st.markdown("<div style='height:.5rem'></div>", unsafe_allow_html=True)
        cards.info_card(
            "Pages needing attention",
            "These have not replied for two or more consecutive sends: "
            + ", ".join(f"<b>{p.name}</b>" for p in down),
            icon="warning", tone="danger",
        )

    # --- per-page cards ---------------------------------------------------
    if data.pages:
        cards.section("Page analytics", "Worst health first")
        cards.page_card_grid(data.pages, columns=3)
    else:
        cards.empty_state(
            "No pages configured",
            "Add a page below with its Messenger conversation URL to start "
            "monitoring it.",
            "total",
        )

    # --- league table -----------------------------------------------------
    if data.pages:
        cards.section("Comparison", "All pages side by side")
        tables.page_summary_table(data.pages, key="pg_tbl")

    # --- target editor ----------------------------------------------------
    cards.section("Target list", "data/pages.csv")
    st.caption(
        "Paste the conversation link and the platform is detected from it — "
        "`facebook.com` / `messenger.com` links are monitored as Messenger, "
        "`instagram.com/direct/t/…` links as Instagram. No extra column needed. "
        "Links must be https on one of those hosts: the browser opening them "
        "carries your live sessions, so any other address is refused. "
        "A row with a blank URL is kept but not monitored."
    )

    frame = service.read_csv(config.PAGES_CSV)
    if frame.empty:
        frame = pd.DataFrame(columns=["PageName", "MessengerURL"])

    edited = st.data_editor(
        frame,
        num_rows="dynamic",
        width="stretch",
        key="pages_editor",
        column_config={
            "PageName": st.column_config.TextColumn("Page name", required=True,
                                                    width="medium"),
            "MessengerURL": st.column_config.TextColumn(
                "Conversation URL", width="large",
                help="Messenger: https://www.messenger.com/t/<id>  ·  "
                     "Instagram: https://www.instagram.com/direct/t/<id>",
            ),
        },
    )

    save_col, _ = st.columns([1.4, 5], gap="small")
    with save_col:
        if st.button("Save pages", type="primary", width="stretch"):
            ok, message = service.save_pages(edited)
            (st.success if ok else st.error)(message)
            if ok:
                st.rerun()
