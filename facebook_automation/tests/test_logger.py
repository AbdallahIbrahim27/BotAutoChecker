"""Tests for the CSV logs: no lost replies, tolerant writes, retention."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import config
from logger import HistoryLogger, RepliesLogger


def read_rows(path: Path) -> list[dict]:
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# ---------------------------------------------------------------------------
# H2: repeated replies must not be silently dropped
# ---------------------------------------------------------------------------
def test_repeated_reply_is_recorded_every_time(sandbox: Path) -> None:
    """The regression that lost 36 of 109 real replies.

    A chatbot answering the same question with the same canned text on a later
    cycle is new evidence it is alive. The old logger suppressed the row and the
    caller derived its reply counter from the write, so those replies vanished
    from both history and the statistics.
    """
    history = HistoryLogger(config.HISTORY_CSV)
    for _ in range(3):
        assert history.log("Menatours Page", "Reply", "Will calling you", 1.0) is True

    rows = read_rows(config.HISTORY_CSV)
    assert len(rows) == 3
    assert all(row["Reply"] == "Will calling you" for row in rows)


def test_different_pages_with_identical_replies_both_recorded(sandbox: Path) -> None:
    history = HistoryLogger(config.HISTORY_CSV)
    history.log("Page A", "Reply", "Goodbye.", 1.0)
    history.log("Page B", "Reply", "Goodbye.", 1.0)
    assert len(read_rows(config.HISTORY_CSV)) == 2


def test_non_reply_rows_are_recorded(sandbox: Path) -> None:
    history = HistoryLogger(config.HISTORY_CSV)
    history.log("MSA Page", "No reply", "", 60.0)
    history.log("MSA Page", "Skipped (composer not found)", "", 2.0)
    rows = read_rows(config.HISTORY_CSV)
    assert [row["Status"] for row in rows] == ["No reply", "Skipped (composer not found)"]


def test_header_written_once(sandbox: Path) -> None:
    HistoryLogger(config.HISTORY_CSV).log("A", "No reply")
    HistoryLogger(config.HISTORY_CSV).log("B", "No reply")   # reopened
    text = config.HISTORY_CSV.read_text(encoding="utf-8")
    assert text.count("Timestamp,Page,Status") == 1


def test_execution_time_formatting(sandbox: Path) -> None:
    HistoryLogger(config.HISTORY_CSV).log("A", "Reply", "hi", 12.3456)
    assert read_rows(config.HISTORY_CSV)[0]["Execution Time"] == "12.35"


# ---------------------------------------------------------------------------
# H1 support: a write failure must not propagate into the retry boundary
# ---------------------------------------------------------------------------
def test_write_failure_is_reported_not_raised(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CSV locked by Excel used to raise, which re-triggered a message send."""
    history = HistoryLogger(config.HISTORY_CSV)

    def locked(*args, **kwargs):
        raise PermissionError("file is open in another program")

    monkeypatch.setattr(Path, "open", locked)
    assert history.log("MSA Page", "Reply", "text", 1.0) is False   # no exception


def test_replies_logger_write_failure_is_reported_not_raised(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = RepliesLogger(config.REPLIES_CSV)

    def locked(*args, **kwargs):
        raise PermissionError("file is open in another program")

    monkeypatch.setattr(Path, "open", locked)
    assert replies.save("MSA Page", "text") is False


# ---------------------------------------------------------------------------
# M13: retention
# ---------------------------------------------------------------------------
def _write_history(path: Path, ages_in_days: list[int]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("Timestamp", "Page", "Status", "Reply", "Execution Time"))
        for age in ages_in_days:
            stamp = (datetime.now() - timedelta(days=age)).strftime("%Y-%m-%d %H:%M:%S")
            writer.writerow([stamp, "MSA Page", "Reply", f"reply from {age}d ago", "1.00"])


def test_prune_drops_only_rows_past_retention(sandbox: Path) -> None:
    _write_history(config.HISTORY_CSV, [1, 10, 100, 200])
    history = HistoryLogger(config.HISTORY_CSV)

    assert history.prune(retention_days=90) == 2
    rows = read_rows(config.HISTORY_CSV)
    assert len(rows) == 2
    assert all("100d" not in row["Reply"] and "200d" not in row["Reply"] for row in rows)


def test_prune_preserves_header_and_content(sandbox: Path) -> None:
    _write_history(config.HISTORY_CSV, [1, 500])
    HistoryLogger(config.HISTORY_CSV).prune(retention_days=30)
    rows = read_rows(config.HISTORY_CSV)
    assert len(rows) == 1
    assert rows[0]["Page"] == "MSA Page"
    assert rows[0]["Status"] == "Reply"


def test_prune_keeps_rows_with_unparseable_timestamps(sandbox: Path) -> None:
    """Malformed data is kept: losing history is worse than keeping it too long."""
    with config.HISTORY_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("Timestamp", "Page", "Status", "Reply", "Execution Time"))
        writer.writerow(["not-a-date", "A", "Reply", "keep me", "1.00"])
    assert HistoryLogger(config.HISTORY_CSV).prune(retention_days=1) == 0
    assert len(read_rows(config.HISTORY_CSV)) == 1


def test_prune_round_trips_embedded_commas_and_quotes(sandbox: Path) -> None:
    """Rewriting must not corrupt replies containing CSV metacharacters."""
    tricky = 'Call us: 1,2,3 and ask for "Sam"'
    with config.HISTORY_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("Timestamp", "Page", "Status", "Reply", "Execution Time"))
        old = (datetime.now() - timedelta(days=500)).strftime("%Y-%m-%d %H:%M:%S")
        new = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([old, "A", "Reply", "drop me", "1.00"])
        writer.writerow([new, "A", "Reply", tricky, "1.00"])

    HistoryLogger(config.HISTORY_CSV).prune(retention_days=90)
    rows = read_rows(config.HISTORY_CSV)
    assert len(rows) == 1
    assert rows[0]["Reply"] == tricky


def test_prune_is_a_noop_when_disabled_or_empty(sandbox: Path) -> None:
    _write_history(config.HISTORY_CSV, [500])
    history = HistoryLogger(config.HISTORY_CSV)
    assert history.prune(retention_days=0) == 0        # disabled
    assert len(read_rows(config.HISTORY_CSV)) == 1

    empty = RepliesLogger(config.REPLIES_CSV)
    assert empty.prune(retention_days=1) == 0          # header only


# ---------------------------------------------------------------------------
# RepliesLogger
# ---------------------------------------------------------------------------
def test_replies_logger_appends_every_reply(sandbox: Path) -> None:
    replies = RepliesLogger(config.REPLIES_CSV)
    replies.save("MSA Page", "first")
    replies.save("MSA Page", "first")     # duplicates are intentional here
    replies.save("B.well Clinics Page", "second")
    rows = read_rows(config.REPLIES_CSV)
    assert len(rows) == 3
    assert rows[2]["Page"] == "B.well Clinics Page"
