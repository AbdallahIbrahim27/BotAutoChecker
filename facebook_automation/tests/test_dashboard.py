"""Tests for the dashboard's process tracking and validated saves.

Streamlit itself is not exercised here; these cover the plain functions the UI
delegates to, which is where the process-identity and data-integrity risks live.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import pytest

import config

dashboard = pytest.importorskip("dashboard", reason="streamlit/pandas not installed")
service = pytest.importorskip("service")

# Process control and data access moved from dashboard.py into service.py during
# the UI rebuild. dashboard.py re-exports the functions, but a module-level
# constant like PID_FILE cannot be aliased that way — patching must target the
# module the functions actually close over.


# ---------------------------------------------------------------------------
# M1: PID reuse must not let Stop kill an unrelated process
# ---------------------------------------------------------------------------
def test_tracked_runner_recognises_this_process(sandbox: Path, monkeypatch) -> None:
    monkeypatch.setattr(service, "PID_FILE", config.LOGS_DIR / ".runner.pid")
    psutil = dashboard.psutil
    if psutil is None:                    # pragma: no cover - psutil is a dependency
        pytest.skip("psutil not installed")
    record = {"pid": os.getpid(), "created": psutil.Process(os.getpid()).create_time()}
    assert dashboard._is_tracked_runner(record) is True


def test_mismatched_start_time_is_rejected(sandbox: Path) -> None:
    """The PID-reuse guard: same number, different process, must not match."""
    if dashboard.psutil is None:          # pragma: no cover
        pytest.skip("psutil not installed")
    record = {"pid": os.getpid(), "created": 1.0}    # implausible start time
    assert dashboard._is_tracked_runner(record) is False


def test_unknown_pid_is_rejected(sandbox: Path) -> None:
    record = {"pid": 999_999_998, "created": None}
    assert dashboard._is_tracked_runner(record) is False


def test_malformed_records_are_rejected(sandbox: Path) -> None:
    assert dashboard._is_tracked_runner({}) is False
    assert dashboard._is_tracked_runner({"pid": "not-a-number"}) is False


def test_record_round_trip(sandbox: Path, monkeypatch) -> None:
    pid_file = config.LOGS_DIR / ".runner.pid"
    monkeypatch.setattr(service, "PID_FILE", pid_file)
    dashboard._write_record(os.getpid())
    assert dashboard.read_pid() == os.getpid()
    payload = json.loads(pid_file.read_text(encoding="utf-8"))
    assert payload["pid"] == os.getpid()


def test_legacy_bare_pid_file_is_still_readable(sandbox: Path, monkeypatch) -> None:
    """An upgrade must not orphan a runner started by the previous version."""
    pid_file = config.LOGS_DIR / ".runner.pid"
    monkeypatch.setattr(service, "PID_FILE", pid_file)
    pid_file.write_text("4242", encoding="utf-8")
    assert dashboard.read_pid() == 4242


def test_missing_and_empty_pid_files(sandbox: Path, monkeypatch) -> None:
    pid_file = config.LOGS_DIR / ".runner.pid"
    monkeypatch.setattr(service, "PID_FILE", pid_file)
    assert dashboard.read_pid() is None
    pid_file.write_text("", encoding="utf-8")
    assert dashboard.read_pid() is None
    pid_file.write_text("garbage", encoding="utf-8")
    assert dashboard.read_pid() is None


def test_is_running_clears_a_stale_record(sandbox: Path, monkeypatch) -> None:
    pid_file = config.LOGS_DIR / ".runner.pid"
    monkeypatch.setattr(service, "PID_FILE", pid_file)
    pid_file.write_text(json.dumps({"pid": 999_999_998, "created": 1.0}), encoding="utf-8")
    assert dashboard.is_running() is False
    assert not pid_file.exists()          # stale record removed


# ---------------------------------------------------------------------------
# M8: validated, atomic saves
# ---------------------------------------------------------------------------
def test_save_messages_writes_valid_content(sandbox: Path) -> None:
    ok, msg = dashboard.save_messages("[default]\nhello\nworld\n")
    assert ok is True
    assert "1 section" in msg
    assert "hello" in config.MESSAGES_FILE.read_text(encoding="utf-8")


def test_save_messages_rejects_content_with_no_messages(sandbox: Path) -> None:
    """A bad edit must not overwrite a working file and crash the next start."""
    config.MESSAGES_FILE.write_text("[default]\ngood content\n", encoding="utf-8")
    ok, msg = dashboard.save_messages("# only a comment\n")
    assert ok is False
    assert "Not saved" in msg
    assert "good content" in config.MESSAGES_FILE.read_text(encoding="utf-8")


def test_save_messages_leaves_no_validation_artifacts(sandbox: Path) -> None:
    dashboard.save_messages("[default]\nhi\n")
    assert list(config.DATA_DIR.glob("*.validate")) == []


def test_save_pages_writes_valid_rows(sandbox: Path) -> None:
    frame = pd.DataFrame(
        {
            "PageName": ["MSA Page", "Menatours Page"],
            "MessengerURL": [
                "https://www.messenger.com/t/1",
                "https://www.facebook.com/messages/t/2",
            ],
        }
    )
    ok, msg = dashboard.save_pages(frame)
    assert ok is True
    assert "2 active target(s)" in msg


def test_save_pages_reports_inactive_rows(sandbox: Path) -> None:
    """Blank-URL rows are accepted but the operator is told they are inert (M3)."""
    frame = pd.DataFrame(
        {
            "PageName": ["Live Page", "Pending Page"],
            "MessengerURL": ["https://www.messenger.com/t/1", ""],
        }
    )
    ok, msg = dashboard.save_pages(frame)
    assert ok is True
    assert "1 active target(s)" in msg
    assert "1 row(s) inactive" in msg


def test_save_pages_rejects_a_list_with_no_usable_target(sandbox: Path) -> None:
    config.PAGES_CSV.write_text(
        "PageName,MessengerURL\nGood,https://www.messenger.com/t/1\n", encoding="utf-8"
    )
    frame = pd.DataFrame({"PageName": ["Broken"], "MessengerURL": ["ftp://nope/"]})
    ok, msg = dashboard.save_pages(frame)
    assert ok is False
    assert "Good" in config.PAGES_CSV.read_text(encoding="utf-8")   # unchanged


def test_save_pages_leaves_no_validation_artifacts(sandbox: Path) -> None:
    frame = pd.DataFrame(
        {"PageName": ["A"], "MessengerURL": ["https://www.messenger.com/t/1"]}
    )
    dashboard.save_pages(frame)
    assert list(config.DATA_DIR.glob("*.validate")) == []


# ---------------------------------------------------------------------------
# Data loading helpers
# ---------------------------------------------------------------------------
def test_load_stats_tolerates_missing_and_corrupt(sandbox: Path) -> None:
    assert dashboard.load_stats() == {}
    config.STATS_JSON.write_text("{truncated", encoding="utf-8")
    assert dashboard.load_stats() == {}


def test_tail_returns_last_lines(sandbox: Path) -> None:
    config.ERROR_LOG.write_text("\n".join(str(i) for i in range(500)), encoding="utf-8")
    assert dashboard.tail(config.ERROR_LOG, lines=3) == "497\n498\n499"


def test_tail_of_missing_file_is_empty(sandbox: Path) -> None:
    assert dashboard.tail(config.LOGS_DIR / "absent.log") == ""
