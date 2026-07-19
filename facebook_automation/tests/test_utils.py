"""Tests for data loading, URL validation, atomic writes and statistics."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

import config
import utils


# ---------------------------------------------------------------------------
# URL validation (M2)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    [
        "https://www.facebook.com/messages/t/123",
        "https://facebook.com/messages/t/123",
        "https://www.messenger.com/t/456",
        "https://m.facebook.com/messages/t/789",
    ],
)
def test_validate_target_url_accepts_messenger_hosts(url: str) -> None:
    assert utils.validate_target_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "file:///C:/Windows/System32/drivers/etc/hosts",
        "http://www.facebook.com/messages/t/123",   # not https
        "https://evil.example.com/messages/t/123",
        "https://facebook.com.evil.example/t/1",    # suffix trick
        "javascript:alert(1)",
        "",
    ],
)
def test_validate_target_url_rejects_everything_else(url: str) -> None:
    """A live Facebook session is attached to this browser; only FB hosts allowed."""
    with pytest.raises(utils.InvalidTargetURL):
        utils.validate_target_url(url)


# ---------------------------------------------------------------------------
# read_pages (M2, M3)
# ---------------------------------------------------------------------------
def test_read_pages_loads_valid_rows(pages_file: Path, log: logging.Logger) -> None:
    targets = utils.read_pages(pages_file, logger=log)
    assert [t.name for t in targets] == ["MSA Page", "Menatours Page"]


def test_read_pages_warns_about_blank_url_rows(pages_file: Path, caplog) -> None:
    """A silently skipped row means a page the operator believes is monitored isn't."""
    logger = logging.getLogger("read_pages_warn")
    logger.propagate = True
    with caplog.at_level(logging.WARNING, logger="read_pages_warn"):
        utils.read_pages(pages_file, logger=logger)
    messages = [record.getMessage() for record in caplog.records]
    assert any("Pending Page" in m and "no MessengerURL" in m for m in messages)
    assert any("skipped and are not being monitored" in m for m in messages)


def test_read_pages_skips_and_reports_disallowed_urls(sandbox: Path, caplog) -> None:
    path = config.PAGES_CSV
    path.write_text(
        "PageName,MessengerURL\n"
        "Good,https://www.messenger.com/t/1\n"
        "Evil,https://attacker.example/t/2\n",
        encoding="utf-8",
    )
    logger = logging.getLogger("read_pages_evil")
    logger.propagate = True
    with caplog.at_level(logging.ERROR, logger="read_pages_evil"):
        targets = utils.read_pages(path, logger=logger)
    assert [t.name for t in targets] == ["Good"]
    assert any("refusing target" in r.getMessage() for r in caplog.records)


def test_read_pages_raises_when_nothing_valid(sandbox: Path, log: logging.Logger) -> None:
    path = config.PAGES_CSV
    path.write_text("PageName,MessengerURL\nOnly,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="No valid page rows"):
        utils.read_pages(path, logger=log)


def test_read_pages_requires_expected_columns(sandbox: Path, log: logging.Logger) -> None:
    path = config.PAGES_CSV
    path.write_text("Name,Link\nA,https://www.messenger.com/t/1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must contain"):
        utils.read_pages(path, logger=log)


def test_read_pages_missing_file(sandbox: Path, log: logging.Logger) -> None:
    with pytest.raises(FileNotFoundError):
        utils.read_pages(config.DATA_DIR / "absent.csv", logger=log)


# ---------------------------------------------------------------------------
# read_message_pools
# ---------------------------------------------------------------------------
def test_read_message_pools_parses_sections(messages_file: Path) -> None:
    pools = utils.read_message_pools(messages_file)
    assert set(pools) == {"default", "msa page"}
    assert pools["msa page"] == [
        "What are the tuition fees?",
        "How do I apply?",
        "Is there a bus?",
    ]


def test_read_message_pools_ignores_comments_and_blanks(messages_file: Path) -> None:
    pools = utils.read_message_pools(messages_file)
    assert not any(line.startswith("#") for pool in pools.values() for line in pool)
    assert all(line.strip() for pool in pools.values() for line in pool)


def test_read_message_pools_rejects_empty_file(sandbox: Path) -> None:
    path = config.MESSAGES_FILE
    path.write_text("# only a comment\n\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no messages"):
        utils.read_message_pools(path)


def test_read_message_pools_drops_empty_sections(sandbox: Path) -> None:
    path = config.MESSAGES_FILE
    path.write_text("[Empty Page]\n\n[Real Page]\nhello\n", encoding="utf-8")
    pools = utils.read_message_pools(path)
    assert "empty page" not in pools
    assert pools["real page"] == ["hello"]


# ---------------------------------------------------------------------------
# Atomic writes (M8)
# ---------------------------------------------------------------------------
def test_atomic_write_text_replaces_content(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    target.write_text("old", encoding="utf-8")
    utils.atomic_write_text(target, "new")
    assert target.read_text(encoding="utf-8") == "new"


def test_atomic_write_text_creates_parent_directories(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "state.json"
    utils.atomic_write_text(target, "{}")
    assert target.read_text(encoding="utf-8") == "{}"


def test_atomic_write_text_leaves_no_temp_file_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed write must not litter the directory with .tmp files."""
    target = tmp_path / "state.json"
    target.write_text("original", encoding="utf-8")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(utils.os, "replace", boom)
    with pytest.raises(OSError):
        utils.atomic_write_text(target, "new")

    assert target.read_text(encoding="utf-8") == "original"
    assert list(tmp_path.glob("*.tmp")) == []


# ---------------------------------------------------------------------------
# StatsTracker (H2)
# ---------------------------------------------------------------------------
def test_stats_round_trip(sandbox: Path) -> None:
    tracker = utils.StatsTracker()
    tracker.sent = 7
    tracker.replies = 3
    tracker.cycle_done()
    tracker.save(config.STATS_JSON)

    payload = json.loads(config.STATS_JSON.read_text(encoding="utf-8"))
    assert payload["sent"] == 7
    assert payload["cycles"] == 1
    assert "last_updated" in payload


def test_stats_resume_across_restart(sandbox: Path) -> None:
    """Counters are cumulative; a restart used to silently reset them to zero."""
    first = utils.StatsTracker()
    first.sent = 12
    first.replies = 5
    first.no_reply = 40
    first.cycle_done()
    first.save(config.STATS_JSON)

    second = utils.StatsTracker.load(config.STATS_JSON)
    assert second.sent == 12
    assert second.replies == 5
    assert second.no_reply == 40
    assert second.cycles == 1
    assert second.started_at == first.started_at   # original start time preserved

    second.sent += 1
    second.save(config.STATS_JSON)
    assert utils.StatsTracker.load(config.STATS_JSON).sent == 13


def test_stats_load_tolerates_missing_and_corrupt_files(sandbox: Path) -> None:
    assert utils.StatsTracker.load(config.STATS_JSON).sent == 0

    config.STATS_JSON.write_text("{not json", encoding="utf-8")
    assert utils.StatsTracker.load(config.STATS_JSON).sent == 0

    config.STATS_JSON.write_text('["a list"]', encoding="utf-8")
    assert utils.StatsTracker.load(config.STATS_JSON).sent == 0


def test_stats_load_ignores_hostile_values(sandbox: Path) -> None:
    config.STATS_JSON.write_text(
        json.dumps({"sent": -5, "replies": "many", "cycles": 4}), encoding="utf-8"
    )
    tracker = utils.StatsTracker.load(config.STATS_JSON)
    assert tracker.sent == 0        # negative rejected
    assert tracker.replies == 0     # wrong type rejected
    assert tracker.cycles == 4      # valid value kept


# ---------------------------------------------------------------------------
# Screenshot pruning (H4)
# ---------------------------------------------------------------------------
def test_prune_screenshots_keeps_newest(sandbox: Path, log: logging.Logger) -> None:
    directory = config.SCREENSHOTS_DIR
    for index in range(10):
        shot = directory / f"shot_{index}.png"
        shot.write_bytes(b"x")
        os_time = 1_000_000 + index
        import os
        os.utime(shot, (os_time, os_time))

    removed = utils.prune_screenshots(directory, keep=3, logger=log)
    assert removed == 7
    remaining = sorted(p.name for p in directory.glob("*.png"))
    assert remaining == ["shot_7.png", "shot_8.png", "shot_9.png"]


def test_prune_screenshots_handles_missing_directory(tmp_path: Path) -> None:
    assert utils.prune_screenshots(tmp_path / "absent", keep=5) == 0


def test_prune_screenshots_noop_when_under_limit(sandbox: Path) -> None:
    (config.SCREENSHOTS_DIR / "one.png").write_bytes(b"x")
    assert utils.prune_screenshots(config.SCREENSHOTS_DIR, keep=10) == 0


# ---------------------------------------------------------------------------
# Backoff (H4)
# ---------------------------------------------------------------------------
def test_backoff_grows_then_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RESTART_DELAY", 5)
    monkeypatch.setattr(config, "MAX_BACKOFF_DELAY", 300)
    assert utils.backoff_delay(1) == 5
    assert utils.backoff_delay(2) == 10
    assert utils.backoff_delay(3) == 20
    assert utils.backoff_delay(50) == 300      # ceiling holds
    assert utils.backoff_delay(0) == 5         # defensive lower bound


# ---------------------------------------------------------------------------
# safe_filename
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("MSA Page", "MSA_Page"),
        ("../../etc/passwd", ".._.._etc_passwd"),
        ("C:\\Windows\\System32", "C_Windows_System32"),
        ("   ", "unnamed"),
        ("", "unnamed"),
        ("safe-name_1.png", "safe-name_1.png"),
    ],
)
def test_safe_filename_sanitises(raw: str, expected: str) -> None:
    assert utils.safe_filename(raw) == expected


@pytest.mark.parametrize(
    "raw", ["../../etc/passwd", "C:\\Windows\\System32", "a/b/c", "..\\..\\secret"]
)
def test_safe_filename_removes_every_path_separator(raw: str) -> None:
    """Dots survive sanitising, but without a separator they cannot traverse.

    Screenshot names are always suffixed with a timestamp, so a sanitised value
    can never be a bare '..' component either.
    """
    cleaned = utils.safe_filename(raw)
    assert "/" not in cleaned and "\\" not in cleaned
    assert (config.SCREENSHOTS_DIR / f"{cleaned}_x.png").parent == config.SCREENSHOTS_DIR
