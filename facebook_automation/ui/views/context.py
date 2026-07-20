"""The per-run data snapshot shared by every view.

Built once per script run and passed down, so all screens render from one
consistent view of the data. Streamlit re-executes the whole script on every
interaction, so loading is memoised on the log files' modification times: an
unchanged file costs nothing, and a write by the runner invalidates the cache
immediately without polling file contents.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import pandas as pd
import streamlit as st

import config
import service
from ui import analytics
from ui.analytics import PageStats, Totals


@dataclass
class DashboardData:
    """Everything the views need for one render pass."""

    history: pd.DataFrame
    replies: pd.DataFrame
    stats: dict
    pages: List[PageStats]
    totals: Totals
    today: Totals
    yesterday: Totals
    daily: pd.DataFrame
    configured: List[str]
    platform_map: dict
    platform_counts: dict
    active_pages: int
    running: bool
    uptime: Optional[float]
    loaded_at: datetime

    @property
    def has_history(self) -> bool:
        return not self.history.empty

    @property
    def has_replies(self) -> bool:
        return not self.replies.empty


@st.cache_data(show_spinner=False, ttl=5)
def _load_frames(_version: tuple) -> tuple:
    """Read and normalise both CSV logs.

    Keyed on ``_version`` (the files' mtimes) so the cache is invalidated by a
    write rather than by a timer alone; the short TTL is a backstop for
    filesystems with coarse mtime resolution.
    """
    history = analytics.prepare_history(service.read_csv(config.HISTORY_CSV))
    replies = analytics.prepare_replies(service.read_csv(config.REPLIES_CSV))
    return history, replies


def load() -> DashboardData:
    """Build the snapshot for this script run."""
    history, replies = _load_frames(service.data_version())
    configured = service.configured_pages()
    platform_map = service.page_platforms()

    today_start, tomorrow_start, yesterday_start = analytics.day_bounds()

    return DashboardData(
        history=history,
        replies=replies,
        stats=service.load_stats(),
        pages=analytics.page_stats(history, configured, platform_map),
        totals=analytics.totals(history),
        today=analytics.totals_between(history, today_start, tomorrow_start),
        yesterday=analytics.totals_between(history, yesterday_start, today_start),
        daily=analytics.daily_activity(history),
        configured=configured,
        platform_map=platform_map,
        platform_counts=service.platform_counts(),
        active_pages=service.active_page_count(),
        running=service.is_running(),
        uptime=service.runner_uptime(),
        loaded_at=datetime.now(),
    )
