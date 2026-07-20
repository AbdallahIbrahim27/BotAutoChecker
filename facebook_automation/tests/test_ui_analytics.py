"""Tests for the analytics derivation layer.

Pure functions over DataFrames — no Streamlit, no browser. This is where the
dashboard's numbers are actually decided, so it is where the tests belong.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
import pytest

from ui import analytics
from ui.analytics import (HEALTH_DEGRADED, HEALTH_DOWN, HEALTH_HEALTHY,
                          HEALTH_UNKNOWN)

BASE = datetime(2026, 7, 10, 9, 0, 0)


def row(page: str, status: str, offset_minutes: int = 0, reply: str = "",
        execution: float = 45.0) -> dict:
    return {
        "Timestamp": (BASE + timedelta(minutes=offset_minutes)).strftime(
            analytics.TIMESTAMP_FORMAT),
        "Page": page,
        "Status": status,
        "Reply": reply,
        "Execution Time": execution,
    }


def history(*rows: dict) -> pd.DataFrame:
    return analytics.prepare_history(pd.DataFrame(list(rows)))


# ---------------------------------------------------------------------------
# prepare_history
# ---------------------------------------------------------------------------
def test_prepare_derives_outcome_and_flags() -> None:
    frame = history(
        row("A", "Reply", 0, "hi"),
        row("A", "No reply", 30),
        row("A", "Skipped (composer not found)", 60),
    )
    assert list(frame["Outcome"]) == ["Reply", "No reply", "Skipped"]
    assert list(frame["IsReply"]) == [True, False, False]
    # A skip never dispatched a message, so it is not a send.
    assert list(frame["IsSend"]) == [True, True, False]


def test_prepare_drops_unparseable_timestamps_not_the_whole_frame() -> None:
    frame = pd.DataFrame([row("A", "Reply"), {**row("B", "Reply"),
                                              "Timestamp": "not-a-date"}])
    out = analytics.prepare_history(frame)
    assert len(out) == 1
    assert out.iloc[0]["Page"] == "A"


def test_prepare_handles_empty_and_malformed_input() -> None:
    assert analytics.prepare_history(pd.DataFrame()).empty
    assert analytics.prepare_history(None).empty
    assert analytics.prepare_history(pd.DataFrame({"Nope": [1]})).empty


def test_prepare_replies_parses_and_sorts() -> None:
    frame = pd.DataFrame([
        {"Timestamp": "2026-07-10 10:00:00", "Page": "A", "Reply": "second"},
        {"Timestamp": "2026-07-10 09:00:00", "Page": "A", "Reply": "first"},
    ])
    out = analytics.prepare_replies(frame)
    assert list(out["Reply"]) == ["first", "second"]


# ---------------------------------------------------------------------------
# totals
# ---------------------------------------------------------------------------
def test_totals_counts_and_reply_rate() -> None:
    frame = history(
        row("A", "Reply", 0, "x", 30.0),
        row("A", "Reply", 10, "y", 50.0),
        row("A", "No reply", 20),
        row("A", "No reply", 30),
        row("B", "Skipped (blocked)", 40),
        row("B", "Error", 50),
    )
    t = analytics.totals(frame)
    assert t.sends == 4          # skips and errors did not send
    assert t.replies == 2
    assert t.no_replies == 2
    assert t.skipped == 1
    assert t.errors == 1
    assert t.reply_rate == 50.0
    assert t.avg_response == 40.0   # mean of 30 and 50
    assert t.pending == 2


def test_totals_of_empty_history_is_all_zero() -> None:
    t = analytics.totals(analytics.prepare_history(pd.DataFrame()))
    assert (t.sends, t.replies, t.reply_rate, t.avg_response) == (0, 0, 0.0, 0.0)


def test_totals_between_filters_the_window() -> None:
    frame = history(row("A", "Reply", 0), row("A", "Reply", 60 * 24 * 3))
    window = analytics.totals_between(frame, BASE, BASE + timedelta(hours=1))
    assert window.replies == 1


# ---------------------------------------------------------------------------
# trend
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("current,previous,expected", [
    (10, 5, 100.0),
    (5, 10, -50.0),
    (10, 10, 0.0),
    (7, 0, 100.0),
])
def test_trend_percentages(current, previous, expected) -> None:
    assert analytics.trend(current, previous) == expected


def test_trend_is_none_without_a_baseline() -> None:
    """No prior data must not render as a misleading +100%."""
    assert analytics.trend(0, 0) is None


# ---------------------------------------------------------------------------
# page_stats
# ---------------------------------------------------------------------------
def test_page_stats_per_page_figures() -> None:
    frame = history(
        row("A", "Reply", 0, "hi", 20.0),
        row("A", "No reply", 10),
        row("B", "Reply", 20, "yo", 40.0),
    )
    stats = {s.name: s for s in analytics.page_stats(frame)}
    assert stats["A"].sends == 2 and stats["A"].replies == 1
    assert stats["A"].reply_rate == 50.0
    assert stats["B"].reply_rate == 100.0
    assert stats["B"].avg_response == 40.0


def test_health_reflects_recent_silence_streak() -> None:
    healthy = history(row("A", "No reply", 0), row("A", "Reply", 10, "hi"))
    degraded = history(row("A", "Reply", 0, "hi"), row("A", "No reply", 10))
    down = history(row("A", "Reply", 0, "hi"), row("A", "No reply", 10),
                   row("A", "No reply", 20))

    assert analytics.page_stats(healthy)[0].health == HEALTH_HEALTHY
    assert analytics.page_stats(degraded)[0].health == HEALTH_DEGRADED
    assert analytics.page_stats(down)[0].health == HEALTH_DOWN
    assert analytics.page_stats(down)[0].silent_streak == 2


def test_skips_do_not_break_the_silence_streak() -> None:
    """A page that could not be messaged is not evidence the chatbot is silent."""
    frame = history(row("A", "Reply", 0, "hi"), row("A", "Skipped (blocked)", 10))
    assert analytics.page_stats(frame)[0].health == HEALTH_HEALTHY


def test_configured_page_with_no_history_appears_as_unknown() -> None:
    stats = analytics.page_stats(history(row("A", "Reply", 0, "hi")),
                                configured_pages=["A", "Brand New Page"])
    names = {s.name: s for s in stats}
    assert names["Brand New Page"].health == HEALTH_UNKNOWN
    assert names["Brand New Page"].sends == 0


def test_page_in_history_but_not_configured_is_flagged_not_dropped() -> None:
    """Page names change; their history must not silently vanish."""
    stats = analytics.page_stats(history(row("Old Name", "Reply", 0, "hi")),
                                configured_pages=["New Name"])
    old = next(s for s in stats if s.name == "Old Name")
    assert old.configured is False
    assert old.replies == 1


def test_page_stats_sorted_worst_health_first() -> None:
    frame = history(
        row("Healthy", "Reply", 0, "hi"),
        row("Down", "No reply", 10),
        row("Down", "No reply", 20),
    )
    assert [s.name for s in analytics.page_stats(frame)][0] == "Down"


def test_last_sent_and_last_reply() -> None:
    frame = history(row("A", "Reply", 0, "hi"), row("A", "No reply", 30))
    stats = analytics.page_stats(frame)[0]
    assert stats.last_sent == BASE + timedelta(minutes=30)
    assert stats.last_reply == BASE


# ---------------------------------------------------------------------------
# time series
# ---------------------------------------------------------------------------
def test_daily_activity_counts_and_rate() -> None:
    frame = history(row("A", "Reply", 0, "hi"), row("A", "No reply", 10))
    daily = analytics.daily_activity(frame)
    assert len(daily) == 1
    assert daily.iloc[0]["Sent"] == 2
    assert daily.iloc[0]["Replies"] == 1
    assert daily.iloc[0]["ReplyRate"] == 50.0


def test_daily_activity_fills_idle_days_with_zero() -> None:
    """An idle gap must show as a real gap, not an interpolated line."""
    frame = history(row("A", "Reply", 0, "hi"),
                    row("A", "Reply", 60 * 24 * 3, "hi"))
    daily = analytics.daily_activity(frame)
    assert len(daily) == 4                      # inclusive of both ends
    assert list(daily["Sent"]) == [1, 0, 0, 1]


def test_hourly_matrix_is_always_full_size() -> None:
    grid = analytics.hourly_matrix(history(row("A", "Reply", 0, "hi")))
    assert grid.shape == (7, 24)
    assert grid.to_numpy().sum() == 1


def test_hourly_matrix_of_empty_history() -> None:
    grid = analytics.hourly_matrix(analytics.prepare_history(pd.DataFrame()))
    assert grid.shape == (7, 24)
    assert grid.to_numpy().sum() == 0


# ---------------------------------------------------------------------------
# activity feed
# ---------------------------------------------------------------------------
def test_activity_feed_is_newest_first() -> None:
    frame = history(row("A", "Reply", 0, "first"), row("B", "Reply", 10, "second"))
    events = analytics.activity_feed(frame)
    assert [e.detail for e in events] == ["second", "first"]


def test_activity_feed_kinds_and_limit() -> None:
    frame = history(
        row("A", "Reply", 0, "hi"),
        row("B", "No reply", 10),
        row("C", "Skipped (blocked)", 20),
        row("D", "Error", 30, "boom"),
    )
    kinds = {e.page: e.kind for e in analytics.activity_feed(frame)}
    assert kinds == {"A": "reply", "B": "no_reply", "C": "skipped", "D": "error"}
    assert len(analytics.activity_feed(frame, limit=2)) == 2


def test_activity_feed_of_empty_history() -> None:
    assert analytics.activity_feed(analytics.prepare_history(pd.DataFrame())) == []


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("delta,expected", [
    (timedelta(seconds=5), "just now"),
    (timedelta(minutes=4), "4m ago"),
    (timedelta(hours=3), "3h ago"),
    (timedelta(days=2), "2d ago"),
])
def test_relative_time(delta, expected) -> None:
    now = datetime(2026, 7, 19, 12, 0, 0)
    assert analytics.relative_time(now - delta, now) == expected


def test_relative_time_of_none() -> None:
    assert analytics.relative_time(None) == "Never"


@pytest.mark.parametrize("seconds,expected", [
    (0, "—"), (45, "45s"), (72, "1m 12s"), (3600, "60m 00s"),
])
def test_format_duration(seconds, expected) -> None:
    assert analytics.format_duration(seconds) == expected
