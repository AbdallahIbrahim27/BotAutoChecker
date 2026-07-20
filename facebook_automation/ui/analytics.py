"""Derive analytics from the runner's CSV logs.

Deliberately free of Streamlit and Plotly imports: everything here is a pure
function over DataFrames, so it can be unit-tested without a browser or a script
run context. The views stay thin — they render what these functions return.

Input contract (written by ``logger.py``):

* ``history.csv``  Timestamp, Page, Status, Reply, Execution Time
* ``replies.csv``  Timestamp, Page, Reply

``Status`` is one of ``Reply``, ``No reply``, ``Skipped (reason)`` or ``Error``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional

import pandas as pd

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"

STATUS_REPLY = "Reply"
STATUS_NO_REPLY = "No reply"

# A page is considered unhealthy once this many of its most recent attempts in a
# row produced no reply. Mirrors config.NO_REPLY_ALERT_THRESHOLD in spirit but
# is evaluated retrospectively over the log rather than live.
DEGRADED_STREAK = 1
DOWN_STREAK = 2

# Health states, ordered worst-first for sorting.
HEALTH_DOWN = "down"
HEALTH_DEGRADED = "degraded"
HEALTH_HEALTHY = "healthy"
HEALTH_UNKNOWN = "unknown"

_HEALTH_ORDER = {HEALTH_DOWN: 0, HEALTH_DEGRADED: 1, HEALTH_UNKNOWN: 2, HEALTH_HEALTHY: 3}

# Events younger than this render as "just now" rather than a ticking seconds
# count, which would change on every auto-refresh and read as churn.
JUST_NOW_SECONDS = 10


# ---------------------------------------------------------------------------
# Loading / normalising
# ---------------------------------------------------------------------------
def prepare_history(frame: pd.DataFrame) -> pd.DataFrame:
    """Return *frame* with parsed types and derived columns, or empty if unusable.

    Unparseable timestamps are dropped rather than raising: the log is written by
    a long-running process and a torn final line should degrade the dashboard by
    one row, not blank the whole page.
    """
    if frame is None or frame.empty or "Timestamp" not in frame.columns:
        return _empty_history()

    out = frame.copy()
    out["Timestamp"] = pd.to_datetime(out["Timestamp"], format=TIMESTAMP_FORMAT,
                                      errors="coerce")
    out = out.dropna(subset=["Timestamp"])
    if out.empty:
        return _empty_history()

    for column in ("Page", "Status", "Reply"):
        out[column] = out[column].fillna("").astype(str) if column in out else ""

    out["ExecutionTime"] = pd.to_numeric(
        out.get("Execution Time", 0), errors="coerce"
    ).fillna(0.0)

    # "Skipped (composer not found)" -> "Skipped" so grouping is meaningful.
    out["Outcome"] = out["Status"].str.split("(").str[0].str.strip()
    out["Date"] = out["Timestamp"].dt.date
    out["Hour"] = out["Timestamp"].dt.hour
    out["Weekday"] = out["Timestamp"].dt.dayofweek
    out["IsReply"] = out["Outcome"] == STATUS_REPLY
    # A "send" is any attempt that actually dispatched a message: replies and
    # no-replies both did; skips and errors did not.
    out["IsSend"] = out["Outcome"].isin([STATUS_REPLY, STATUS_NO_REPLY])
    return out.sort_values("Timestamp").reset_index(drop=True)


def prepare_replies(frame: pd.DataFrame) -> pd.DataFrame:
    """Return the replies log with parsed timestamps, or empty if unusable."""
    if frame is None or frame.empty or "Timestamp" not in frame.columns:
        return pd.DataFrame(columns=["Timestamp", "Page", "Reply", "Date"])
    out = frame.copy()
    out["Timestamp"] = pd.to_datetime(out["Timestamp"], format=TIMESTAMP_FORMAT,
                                      errors="coerce")
    out = out.dropna(subset=["Timestamp"])
    if out.empty:
        return pd.DataFrame(columns=["Timestamp", "Page", "Reply", "Date"])
    for column in ("Page", "Reply"):
        out[column] = out[column].fillna("").astype(str) if column in out else ""
    out["Date"] = out["Timestamp"].dt.date
    return out.sort_values("Timestamp").reset_index(drop=True)


def _empty_history() -> pd.DataFrame:
    return pd.DataFrame(
        columns=["Timestamp", "Page", "Status", "Reply", "ExecutionTime",
                 "Outcome", "Date", "Hour", "Weekday", "IsReply", "IsSend"]
    )


# ---------------------------------------------------------------------------
# Headline figures
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Totals:
    """Aggregate counters across the whole history."""

    sends: int = 0
    replies: int = 0
    no_replies: int = 0
    skipped: int = 0
    errors: int = 0
    reply_rate: float = 0.0
    avg_response: float = 0.0

    @property
    def pending(self) -> int:
        """Sends that never produced a reply."""
        return self.no_replies


def totals(history: pd.DataFrame) -> Totals:
    """Compute headline counters over *history*."""
    if history.empty:
        return Totals()
    outcome = history["Outcome"]
    sends = int(history["IsSend"].sum())
    replies = int(history["IsReply"].sum())
    responded = history.loc[history["IsReply"], "ExecutionTime"]
    return Totals(
        sends=sends,
        replies=replies,
        no_replies=int((outcome == STATUS_NO_REPLY).sum()),
        skipped=int((outcome == "Skipped").sum()),
        errors=int((outcome == "Error").sum()),
        reply_rate=round(replies / sends * 100, 1) if sends else 0.0,
        avg_response=round(float(responded.mean()), 1) if len(responded) else 0.0,
    )


def totals_between(history: pd.DataFrame, start: datetime, end: datetime) -> Totals:
    """Compute counters for the half-open window ``[start, end)``."""
    if history.empty:
        return Totals()
    window = history[(history["Timestamp"] >= start) & (history["Timestamp"] < end)]
    return totals(window)


def trend(current: float, previous: float) -> Optional[float]:
    """Percentage change from *previous* to *current*.

    ``None`` when there is no baseline to compare against — the caller renders
    that as "no prior data" rather than a misleading +100%.
    """
    if previous == 0:
        return None if current == 0 else 100.0
    return round((current - previous) / previous * 100, 1)


def day_bounds(now: Optional[datetime] = None) -> tuple:
    """Return ``(today_start, tomorrow_start, yesterday_start)``."""
    now = now or datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return today, today + timedelta(days=1), today - timedelta(days=1)


# ---------------------------------------------------------------------------
# Per-page analytics
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PageStats:
    """Everything the per-page analytics card renders."""

    name: str
    sends: int
    replies: int
    no_replies: int
    skipped: int
    errors: int
    reply_rate: float
    avg_response: float
    last_sent: Optional[datetime]
    last_reply: Optional[datetime]
    silent_streak: int
    health: str
    configured: bool = True
    #: Platform key ("messenger"/"instagram"), joined in from pages.csv. A page
    #: that only exists in the log - renamed or removed since - has no entry
    #: there, so it falls back to the default rather than being dropped.
    platform: str = "messenger"


    @property
    def health_label(self) -> str:
        return {
            HEALTH_HEALTHY: "Healthy",
            HEALTH_DEGRADED: "Degraded",
            HEALTH_DOWN: "Down",
            HEALTH_UNKNOWN: "No data",
        }[self.health]


def _silent_streak(rows: pd.DataFrame) -> int:
    """Count consecutive most-recent sends that produced no reply."""
    sends = rows[rows["IsSend"]].sort_values("Timestamp", ascending=False)
    streak = 0
    for is_reply in sends["IsReply"]:
        if is_reply:
            break
        streak += 1
    return streak


def _health(sends: int, streak: int) -> str:
    """Classify a page from its recent silence streak."""
    if sends == 0:
        return HEALTH_UNKNOWN
    if streak >= DOWN_STREAK:
        return HEALTH_DOWN
    if streak >= DEGRADED_STREAK:
        return HEALTH_DEGRADED
    return HEALTH_HEALTHY


def page_stats(
    history: pd.DataFrame,
    configured_pages: Optional[List[str]] = None,
    platform_map: Optional[dict] = None,
) -> List[PageStats]:
    """Per-page analytics, worst health first then busiest.

    *configured_pages* is the current ``pages.csv`` list. Pages present there but
    absent from the log appear with zeroed counters (so a newly added target is
    visible immediately), and pages in the log but no longer configured are still
    included and flagged ``configured=False`` — page names change over time and
    silently dropping their history would lose real data.
    """
    stats: List[PageStats] = []
    seen = set()

    if not history.empty:
        for name, rows in history.groupby("Page", sort=False):
            seen.add(name)
            sends = int(rows["IsSend"].sum())
            replies = int(rows["IsReply"].sum())
            responded = rows.loc[rows["IsReply"], "ExecutionTime"]
            sent_rows = rows[rows["IsSend"]]
            reply_rows = rows[rows["IsReply"]]
            streak = _silent_streak(rows)
            stats.append(
                PageStats(
                    name=str(name),
                    sends=sends,
                    replies=replies,
                    no_replies=int((rows["Outcome"] == STATUS_NO_REPLY).sum()),
                    skipped=int((rows["Outcome"] == "Skipped").sum()),
                    errors=int((rows["Outcome"] == "Error").sum()),
                    reply_rate=round(replies / sends * 100, 1) if sends else 0.0,
                    avg_response=round(float(responded.mean()), 1) if len(responded) else 0.0,
                    last_sent=sent_rows["Timestamp"].max() if len(sent_rows) else None,
                    last_reply=reply_rows["Timestamp"].max() if len(reply_rows) else None,
                    silent_streak=streak,
                    health=_health(sends, streak),
                    configured=configured_pages is None or name in configured_pages,
                    platform=(platform_map or {}).get(str(name), "messenger"),
                )
            )

    for name in configured_pages or []:
        if name not in seen:
            stats.append(
                PageStats(name=name, sends=0, replies=0, no_replies=0, skipped=0,
                          errors=0, reply_rate=0.0, avg_response=0.0, last_sent=None,
                          last_reply=None, silent_streak=0, health=HEALTH_UNKNOWN,
                          platform=(platform_map or {}).get(name, "messenger"))
            )

    stats.sort(key=lambda s: (_HEALTH_ORDER[s.health], -s.sends, s.name))
    return stats


# ---------------------------------------------------------------------------
# Time series
# ---------------------------------------------------------------------------
def daily_activity(history: pd.DataFrame) -> pd.DataFrame:
    """Per-day counts of sends, replies and no-replies, with the reply rate.

    Days with no activity are filled in with zeroes so a line chart shows a real
    gap instead of interpolating a straight line across an idle week.
    """
    if history.empty:
        return pd.DataFrame(columns=["Date", "Sent", "Replies", "NoReply", "ReplyRate"])

    grouped = history.groupby("Date").agg(
        Sent=("IsSend", "sum"),
        Replies=("IsReply", "sum"),
    ).reset_index()
    grouped["NoReply"] = grouped["Sent"] - grouped["Replies"]

    full = pd.date_range(min(grouped["Date"]), max(grouped["Date"]), freq="D").date
    grouped = (
        grouped.set_index("Date")
        .reindex(full, fill_value=0)
        .rename_axis("Date")
        .reset_index()
    )
    grouped["ReplyRate"] = grouped.apply(
        lambda r: round(r["Replies"] / r["Sent"] * 100, 1) if r["Sent"] else 0.0, axis=1
    )
    for column in ("Sent", "Replies", "NoReply"):
        grouped[column] = grouped[column].astype(int)
    return grouped


def hourly_matrix(history: pd.DataFrame) -> pd.DataFrame:
    """Weekday × hour send counts for the activity heatmap.

    Always returns the full 7×24 grid so the heatmap keeps a stable shape as data
    accumulates — a ragged grid makes the chart jump around between refreshes.
    """
    grid = pd.DataFrame(0, index=range(7), columns=range(24))
    if not history.empty:
        sends = history[history["IsSend"]]
        for (weekday, hour), count in sends.groupby(["Weekday", "Hour"]).size().items():
            grid.at[weekday, hour] = int(count)
    grid.index = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return grid


def response_time_distribution(history: pd.DataFrame) -> pd.Series:
    """Execution times for replies, used for the distribution chart."""
    if history.empty:
        return pd.Series(dtype=float)
    return history.loc[history["IsReply"], "ExecutionTime"].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Activity feed
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ActivityEvent:
    """One entry in the live activity feed."""

    timestamp: datetime
    kind: str        # reply | no_reply | skipped | error
    page: str
    detail: str


_FEED_KIND = {
    STATUS_REPLY: "reply",
    STATUS_NO_REPLY: "no_reply",
    "Skipped": "skipped",
    "Error": "error",
}


def activity_feed(history: pd.DataFrame, limit: int = 25) -> List[ActivityEvent]:
    """Most recent events, newest first."""
    if history.empty:
        return []
    events: List[ActivityEvent] = []
    for row in history.sort_values("Timestamp", ascending=False).head(limit).itertuples():
        kind = _FEED_KIND.get(row.Outcome, "error")
        if kind == "reply":
            detail = row.Reply.strip() or "(empty reply)"
        elif kind == "no_reply":
            detail = f"No reply within the wait window ({row.ExecutionTime:.0f}s)"
        else:
            detail = row.Status
        events.append(
            ActivityEvent(timestamp=row.Timestamp, kind=kind,
                          page=row.Page, detail=detail)
        )
    return events


def relative_time(moment: Optional[datetime], now: Optional[datetime] = None) -> str:
    """Human-readable age of *moment* (``"4m ago"``, ``"Never"``)."""
    if moment is None or pd.isna(moment):
        return "Never"
    now = now or datetime.now()
    if hasattr(moment, "to_pydatetime"):
        moment = moment.to_pydatetime()
    seconds = (now - moment).total_seconds()
    if seconds < JUST_NOW_SECONDS:
        # Covers small clock skew (a negative delta) as well as genuinely fresh
        # events; "3s ago" ticking every render reads as noise on a live feed.
        return "just now"
    for limit, divisor, suffix in (
        (60, 1, "s"), (3600, 60, "m"), (86400, 3600, "h"), (2592000, 86400, "d"),
    ):
        if seconds < limit:
            return f"{int(seconds // divisor)}{suffix} ago"
    return moment.strftime("%d %b %Y")


def format_duration(seconds: float) -> str:
    """Render a duration compactly (``"48s"``, ``"1m 12s"``)."""
    if not seconds or seconds <= 0:
        return "—"
    if seconds < 60:
        return f"{seconds:.0f}s"
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}m {rest:02d}s"
