"""Shared test fixtures.

Every test that touches the filesystem redirects the relevant ``config`` path
into a ``tmp_path``, so the suite never reads or writes the operator's real
session, logs or data.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest

import config


@pytest.fixture
def log() -> logging.Logger:
    """A quiet logger that records nothing to disk."""
    logger = logging.getLogger("test_fb_automation")
    logger.handlers = [logging.NullHandler()]
    logger.propagate = False
    return logger


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every ``config`` filesystem path at an isolated temporary tree."""
    for name, child in (
        ("LOGS_DIR", "logs"),
        ("DATA_DIR", "data"),
        ("SCREENSHOTS_DIR", "screenshots"),
        ("SESSION_DIR", "session"),
    ):
        target = tmp_path / child
        target.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(config, name, target)

    monkeypatch.setattr(config, "HISTORY_CSV", tmp_path / "logs" / "history.csv")
    monkeypatch.setattr(config, "REPLIES_CSV", tmp_path / "logs" / "replies.csv")
    monkeypatch.setattr(config, "STATS_JSON", tmp_path / "logs" / "stats.json")
    monkeypatch.setattr(config, "ERROR_LOG", tmp_path / "logs" / "errors.log")
    monkeypatch.setattr(config, "PAGES_CSV", tmp_path / "data" / "pages.csv")
    monkeypatch.setattr(config, "MESSAGES_FILE", tmp_path / "data" / "messages.txt")
    monkeypatch.setattr(config, "PROFILE_LOCK_PATH", tmp_path / "session" / ".profile.lock")
    return tmp_path


@pytest.fixture
def messages_file(sandbox: Path) -> Path:
    """A representative ``messages.txt`` with a default and a per-page section."""
    path = config.MESSAGES_FILE
    path.write_text(
        "# comment line\n"
        "\n"
        "[default]\n"
        "Hello, tell me about your services\n"
        "What are your prices?\n"
        "\n"
        "[MSA Page]\n"
        "What are the tuition fees?\n"
        "How do I apply?\n"
        "Is there a bus?\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def pages_file(sandbox: Path) -> Path:
    """A ``pages.csv`` mixing valid, blank-URL and invalid-URL rows."""
    path = config.PAGES_CSV
    path.write_text(
        "PageName,MessengerURL\n"
        "MSA Page,https://www.facebook.com/messages/t/123\n"
        "Menatours Page,https://www.messenger.com/t/456\n"
        "Pending Page,\n",
        encoding="utf-8",
    )
    return path
