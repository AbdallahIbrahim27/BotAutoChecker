"""Tests for the destructive maintenance actions.

These delete third-party conversation content, so the archive-before-truncate
behaviour is the safety property that matters most and is tested first.
"""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

import config
import service
from logger import HistoryLogger, RepliesLogger


@pytest.fixture
def populated(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """History and replies logs with a few rows, plus a sandboxed archive dir."""
    monkeypatch.setattr(service, "ARCHIVE_DIR", config.LOGS_DIR / "archive")
    history = HistoryLogger(config.HISTORY_CSV)
    replies = RepliesLogger(config.REPLIES_CSV)
    for index in range(4):
        history.log(f"Page {index}", "Reply", f"answer {index}", 10.0)
        replies.save(f"Page {index}", f"answer {index}")
    config.ERROR_LOG.write_text("2026-07-19 | WARNING | something\n", encoding="utf-8")
    return sandbox


def rows(path: Path) -> list:
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# ---------------------------------------------------------------------------
# clear_history
# ---------------------------------------------------------------------------
def test_clear_history_empties_but_keeps_header(populated: Path) -> None:
    result = service.clear_history()
    assert result.ok
    assert "4" in result.message
    assert rows(config.HISTORY_CSV) == []
    assert config.HISTORY_CSV.read_text(encoding="utf-8").startswith("Timestamp,Page")


def test_clear_history_archives_first(populated: Path) -> None:
    """The archive is what makes an irreversible button safe to offer."""
    result = service.clear_history()
    assert result.archived is not None
    assert result.archived.exists()
    assert len(rows(result.archived)) == 4
    assert "answer 0" in result.archived.read_text(encoding="utf-8")


def test_clear_history_without_archive(populated: Path) -> None:
    result = service.clear_history(archive=False)
    assert result.ok
    assert result.archived is None
    assert rows(config.HISTORY_CSV) == []


def test_history_logger_still_works_after_clearing(populated: Path) -> None:
    """A live runner must be able to keep appending to the truncated file."""
    service.clear_history()
    assert HistoryLogger(config.HISTORY_CSV).log("Page X", "Reply", "new", 1.0)
    assert len(rows(config.HISTORY_CSV)) == 1


# ---------------------------------------------------------------------------
# clear_replies
# ---------------------------------------------------------------------------
def test_clear_replies_leaves_history_untouched(populated: Path) -> None:
    result = service.clear_replies()
    assert result.ok
    assert rows(config.REPLIES_CSV) == []
    assert len(rows(config.HISTORY_CSV)) == 4     # history is a separate surface


def test_clear_replies_archives(populated: Path) -> None:
    result = service.clear_replies()
    assert result.archived is not None and result.archived.exists()
    assert len(rows(result.archived)) == 4


# ---------------------------------------------------------------------------
# logs and statistics
# ---------------------------------------------------------------------------
def test_clear_logs_empties_the_error_log(populated: Path) -> None:
    result = service.clear_logs()
    assert result.ok
    assert config.ERROR_LOG.read_text(encoding="utf-8") == ""
    assert result.archived is not None


def test_reset_statistics_zeroes_the_counters(populated: Path) -> None:
    import utils
    tracker = utils.StatsTracker()
    tracker.sent = 99
    tracker.replies = 42
    tracker.save(config.STATS_JSON)

    assert service.reset_statistics().ok
    assert utils.StatsTracker.load(config.STATS_JSON).sent == 0
    assert utils.StatsTracker.load(config.STATS_JSON).replies == 0


# ---------------------------------------------------------------------------
# archive listing
# ---------------------------------------------------------------------------
def test_archived_files_newest_first(populated: Path) -> None:
    service.clear_history()
    service.clear_replies()
    archives = service.archived_files()
    assert len(archives) == 2
    mtimes = [p.stat().st_mtime for p in archives]
    assert mtimes == sorted(mtimes, reverse=True)


def test_archived_files_empty_when_none(sandbox: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "ARCHIVE_DIR", config.LOGS_DIR / "nope")
    assert service.archived_files() == []


def test_empty_file_is_not_archived(sandbox: Path,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing to preserve means no pointless archive file."""
    monkeypatch.setattr(service, "ARCHIVE_DIR", config.LOGS_DIR / "archive")
    HistoryLogger(config.HISTORY_CSV)            # header only
    assert service.clear_history().archived is None


# ---------------------------------------------------------------------------
# data plumbing used by the views
# ---------------------------------------------------------------------------
def test_data_version_changes_when_a_log_is_written(populated: Path) -> None:
    """The cache key must move when the runner writes, or views go stale."""
    before = service.data_version()
    HistoryLogger(config.HISTORY_CSV).log("Page Z", "No reply", "", 1.0)
    assert service.data_version() != before


def test_configured_pages_reads_names(sandbox: Path) -> None:
    config.PAGES_CSV.write_text(
        "PageName,MessengerURL\n"
        "Alpha,https://www.messenger.com/t/1\n"
        "Beta,\n",
        encoding="utf-8",
    )
    assert service.configured_pages() == ["Alpha", "Beta"]
    assert service.active_page_count() == 1        # Beta has no URL


def test_active_page_count_survives_a_missing_file(sandbox: Path) -> None:
    assert service.active_page_count() == 0
