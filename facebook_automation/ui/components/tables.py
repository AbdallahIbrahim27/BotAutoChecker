"""Data tables.

Built on ``st.dataframe`` with ``column_config`` rather than AG Grid. AG Grid
renders inside its own iframe with its own theme, so it cannot inherit this
app's CSS custom properties — it would read as a different product embedded in
the page. The native table follows the app theme, and the search and pagination
it lacks are supplied here, giving the same capability with one design language.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd
import streamlit as st

from ui.components.cards import empty_state

PAGE_SIZES = [10, 25, 50, 100]


def _search(frame: pd.DataFrame, query: str, columns: list[str]) -> pd.DataFrame:
    """Case-insensitive substring filter across *columns*."""
    if not query.strip():
        return frame
    needle = query.strip().lower()
    mask = pd.Series(False, index=frame.index)
    for column in columns:
        if column in frame.columns:
            mask |= frame[column].astype(str).str.lower().str.contains(needle, na=False)
    return frame[mask]


def toolbar(
    frame: pd.DataFrame,
    key: str,
    search_columns: list[str],
    extra_filter: Optional[dict] = None,
) -> tuple:
    """Render search / filter / page-size controls; return (filtered, page_size).

    *extra_filter* maps a label to the column it filters, rendered as a
    multiselect of that column's distinct values.
    """
    columns = st.columns([3, 2, 1.2] if extra_filter else [4, 1.2], gap="small")

    with columns[0]:
        query = st.text_input(
            "Search", placeholder="Search…", key=f"{key}_q",
            label_visibility="collapsed",
        )

    filtered = _search(frame, query, search_columns)

    if extra_filter:
        label, column = next(iter(extra_filter.items()))
        with columns[1]:
            if column in frame.columns:
                options = sorted(frame[column].dropna().astype(str).unique())
                chosen = st.multiselect(
                    label, options, key=f"{key}_f",
                    placeholder=f"All {label.lower()}", label_visibility="collapsed",
                )
                if chosen:
                    filtered = filtered[filtered[column].astype(str).isin(chosen)]

    with columns[-1]:
        size = st.selectbox("Rows", PAGE_SIZES, index=1, key=f"{key}_n",
                            label_visibility="collapsed")
    return filtered, size


def paginate(frame: pd.DataFrame, size: int, key: str) -> pd.DataFrame:
    """Render pagination controls and return the current page's rows."""
    total = len(frame)
    pages = max(1, (total + size - 1) // size)
    state_key = f"{key}_page"
    current = min(st.session_state.get(state_key, 1), pages)

    if pages > 1:
        prev_col, label_col, next_col = st.columns([1, 3, 1], gap="small")
        with prev_col:
            if st.button("Prev", key=f"{key}_prev", disabled=current <= 1,
                         width="stretch"):
                st.session_state[state_key] = current - 1
                st.rerun()
        with label_col:
            start = (current - 1) * size + 1
            end = min(current * size, total)
            st.markdown(
                f'<div style="text-align:center;font-size:.8rem;'
                f'color:var(--text-subtle);padding-top:.45rem">'
                f'{start}–{end} of {total} · page {current}/{pages}</div>',
                unsafe_allow_html=True,
            )
        with next_col:
            if st.button("Next", key=f"{key}_next", disabled=current >= pages,
                         width="stretch"):
                st.session_state[state_key] = current + 1
                st.rerun()
    elif total:
        st.markdown(
            f'<div style="font-size:.8rem;color:var(--text-subtle);'
            f'padding:.3rem 0">{total} row(s)</div>',
            unsafe_allow_html=True,
        )

    offset = (current - 1) * size
    return frame.iloc[offset:offset + size]


def history_table(history: pd.DataFrame, key: str = "hist") -> None:
    """Searchable, filterable, paginated view of the message history."""
    if history.empty:
        empty_state(
            "No messages have been sent yet",
            "Start the automation from the header to begin monitoring your pages.",
            "sent",
        )
        return

    view = history[["Timestamp", "Page", "Outcome", "Reply", "ExecutionTime"]].copy()
    view = view.sort_values("Timestamp", ascending=False)
    filtered, size = toolbar(view, key, ["Page", "Reply", "Outcome"],
                             {"Outcome": "Outcome"})

    if filtered.empty:
        empty_state("No matching rows", "Try a different search term or filter.", "search")
        return

    page = paginate(filtered, size, key)
    st.dataframe(
        page,
        width="stretch",
        hide_index=True,
        column_config={
            "Timestamp": st.column_config.DatetimeColumn(
                "When", format="DD MMM  HH:mm:ss", width="small"),
            "Page": st.column_config.TextColumn("Page", width="medium"),
            "Outcome": st.column_config.TextColumn("Status", width="small"),
            "Reply": st.column_config.TextColumn("Reply", width="large"),
            "ExecutionTime": st.column_config.NumberColumn(
                "Duration", format="%.1f s", width="small"),
        },
    )


def replies_table(replies: pd.DataFrame, key: str = "rep") -> None:
    """Searchable, paginated view of received replies."""
    if replies.empty:
        empty_state(
            "No replies have been received",
            "Once a page answers one of your messages it will appear here.",
            "inbox",
        )
        return

    view = replies[["Timestamp", "Page", "Reply"]].sort_values(
        "Timestamp", ascending=False)
    filtered, size = toolbar(view, key, ["Page", "Reply"], {"Page": "Page"})

    if filtered.empty:
        empty_state("No matching replies", "Try a different search term.", "search")
        return

    page = paginate(filtered, size, key)
    st.dataframe(
        page,
        width="stretch",
        hide_index=True,
        column_config={
            "Timestamp": st.column_config.DatetimeColumn(
                "Received", format="DD MMM  HH:mm:ss", width="small"),
            "Page": st.column_config.TextColumn("Page", width="medium"),
            "Reply": st.column_config.TextColumn("Reply", width="large"),
        },
    )


def page_summary_table(pages: list, key: str = "pgs") -> None:
    """Compact per-page league table with an inline reply-rate bar."""
    if not pages:
        empty_state("No pages configured", "Add targets on the Pages screen.", "total")
        return

    frame = pd.DataFrame([{
        "Page": p.name,
        "Platform": p.platform.title(),
        "Health": p.health_label,
        "Sent": p.sends,
        "Replies": p.replies,
        "Reply rate": p.reply_rate / 100,
        "Avg response": p.avg_response,
        "Silent streak": p.silent_streak,
    } for p in pages])

    st.dataframe(
        frame,
        width="stretch",
        hide_index=True,
        column_config={
            "Page": st.column_config.TextColumn("Page", width="medium"),
            "Platform": st.column_config.TextColumn("Platform", width="small"),
            "Health": st.column_config.TextColumn("Health", width="small"),
            "Sent": st.column_config.NumberColumn("Sent", width="small"),
            "Replies": st.column_config.NumberColumn("Replies", width="small"),
            "Reply rate": st.column_config.ProgressColumn(
                "Reply rate", min_value=0, max_value=1, format="percent",
                width="medium"),
            "Avg response": st.column_config.NumberColumn(
                "Avg response", format="%.0f s", width="small"),
            "Silent streak": st.column_config.NumberColumn(
                "Silent runs", width="small",
                help="Consecutive most-recent sends with no reply"),
        },
    )
