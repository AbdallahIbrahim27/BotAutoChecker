"""Logging utilities.

Provides:

* ``get_logger`` - a configured application logger that writes warnings and
  errors to ``logs/errors.log`` (rotating) and informational messages to the
  console.
* ``HistoryLogger`` - an append-only writer for ``logs/history.csv`` that
  prevents duplicate reply rows from being written.
"""
from __future__ import annotations

import csv
import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional, Set, Tuple

import config

HISTORY_HEADER: Tuple[str, ...] = (
    "Timestamp",
    "Page",
    "Status",
    "Reply",
    "Execution Time",
)

REPLIES_HEADER: Tuple[str, ...] = ("Timestamp", "Page", "Reply")


def get_logger(name: str = "fb_automation") -> logging.Logger:
    """Return a singleton application logger.

    The logger writes ``WARNING`` and above to a rotating file at
    :data:`config.ERROR_LOG` and ``INFO`` and above to the console. Calling this
    function more than once returns the same configured instance.
    """
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        config.ERROR_LOG,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            "%Y-%m-%d %H:%M:%S",
        )
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S")
    )

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False
    return logger


class HistoryLogger:
    """Append rows to ``logs/history.csv`` with duplicate-reply protection.

    A ``(page, reply)`` pair that has already been written is never written
    again. Rows without a reply (for example ``"No reply"`` or ``"Skipped"``)
    are always written because they legitimately recur on every cycle.
    """

    def __init__(self, path: Path = config.HISTORY_CSV) -> None:
        self._path = path
        self._seen: Set[Tuple[str, str]] = set()
        self._ensure_header()
        self._load_existing()

    @staticmethod
    def _key(page: str, reply: str) -> Tuple[str, str]:
        return (page.strip(), reply.strip())

    def _ensure_header(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists() or self._path.stat().st_size == 0:
            with self._path.open("w", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow(HISTORY_HEADER)

    def _load_existing(self) -> None:
        """Seed the de-duplication set from any rows already on disk."""
        try:
            with self._path.open("r", newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    reply = (row.get("Reply") or "").strip()
                    if reply:
                        self._seen.add(self._key(row.get("Page", ""), reply))
        except FileNotFoundError:
            pass

    def log(
        self,
        page: str,
        status: str,
        reply: str = "",
        execution_time: float = 0.0,
    ) -> bool:
        """Write one history row.

        Returns ``True`` if a row was written and ``False`` if it was skipped
        because an identical ``(page, reply)`` pair was already recorded.
        """
        reply = (reply or "").strip()
        key = self._key(page, reply)
        if reply and key in self._seen:
            return False
        if reply:
            self._seen.add(key)

        with self._path.open("a", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerow(
                [
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    page,
                    status,
                    reply,
                    f"{execution_time:.2f}",
                ]
            )
        return True


class RepliesLogger:
    """Persist every received reply immediately to ``logs/replies.csv``.

    This is intentionally separate from :class:`HistoryLogger` so that the raw
    reply stream is never lost even if history rows are de-duplicated.
    """

    def __init__(self, path: Path = config.REPLIES_CSV) -> None:
        self._path = path
        self._ensure_header()

    def _ensure_header(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists() or self._path.stat().st_size == 0:
            with self._path.open("w", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow(REPLIES_HEADER)

    def save(self, page: str, reply: str) -> None:
        """Append a single reply row and flush it to disk right away."""
        with self._path.open("a", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerow(
                [datetime.now().strftime("%Y-%m-%d %H:%M:%S"), page, reply]
            )
            handle.flush()
