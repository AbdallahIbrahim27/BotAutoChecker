"""Logging utilities.

Provides:

* ``get_logger`` - a configured application logger that writes warnings and
  errors to ``logs/errors.log`` (rotating) and informational messages to the
  console.
* ``HistoryLogger`` - an append-only writer for ``logs/history.csv``.
* ``RepliesLogger`` - an append-only writer for ``logs/replies.csv``.

Both CSV writers tolerate a locked or unwritable file: they report the failure
and return instead of raising, because a logging problem must never influence
whether a message gets sent (a write error inside the send path used to trigger
a retry, which re-sent the message).
"""
from __future__ import annotations

import csv
import logging
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Tuple

import config
from utils import atomic_write_text

HISTORY_HEADER: Tuple[str, ...] = (
    "Timestamp",
    "Page",
    "Status",
    "Reply",
    "Execution Time",
)

REPLIES_HEADER: Tuple[str, ...] = ("Timestamp", "Page", "Reply")

_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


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


class _CsvLog:
    """Shared behaviour for the append-only CSV logs."""

    def __init__(self, path: Path, header: Tuple[str, ...]) -> None:
        self._path = path
        self._header = header
        self._log = logging.getLogger("fb_automation")
        self._ensure_header()

    def _ensure_header(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if not self._path.exists() or self._path.stat().st_size == 0:
                with self._path.open("w", newline="", encoding="utf-8") as handle:
                    csv.writer(handle).writerow(self._header)
        except OSError as exc:  # pragma: no cover - unwritable log directory
            self._log.error("Could not initialise %s: %s", self._path.name, exc)

    def _append(self, row: List[str]) -> bool:
        """Append *row*; return ``False`` (and log) if the file could not be written.

        A locked file - the common case is the operator having the CSV open in
        Excel, which takes an exclusive lock on Windows - must not propagate an
        exception into the caller's retry boundary.
        """
        try:
            with self._path.open("a", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow(row)
                handle.flush()
            return True
        except OSError as exc:
            self._log.error(
                "Could not write to %s (%s). The run continues; this row is lost.",
                self._path.name,
                exc,
            )
            return False

    def prune(self, retention_days: int = -1) -> int:
        """Drop rows older than *retention_days*; return the number removed.

        These files accumulate third-party conversation content indefinitely.
        Pruning bounds both the privacy exposure and the dashboard's read cost.
        Returns 0 and leaves the file alone on any read/parse problem - losing
        history is worse than keeping it slightly too long.
        """
        if retention_days < 0:
            retention_days = config.LOG_RETENTION_DAYS
        if retention_days == 0 or not self._path.exists():
            return 0

        cutoff = datetime.now() - timedelta(days=retention_days)
        try:
            with self._path.open("r", newline="", encoding="utf-8") as handle:
                rows = list(csv.reader(handle))
        except (OSError, csv.Error) as exc:  # pragma: no cover - unreadable log
            self._log.debug("Could not read %s for pruning: %s", self._path.name, exc)
            return 0

        if len(rows) <= 1:
            return 0

        header, body = rows[0], rows[1:]
        kept = [row for row in body if not self._is_older_than(row, cutoff)]
        removed = len(body) - len(kept)
        if removed <= 0:
            return 0

        try:
            buffer = [",".join(self._quote(cell) for cell in header)]
            buffer.extend(",".join(self._quote(cell) for cell in row) for row in kept)
            atomic_write_text(self._path, "\n".join(buffer) + "\n")
        except OSError as exc:  # pragma: no cover - unwritable log
            self._log.debug("Could not rewrite %s while pruning: %s", self._path.name, exc)
            return 0

        self._log.info(
            "Pruned %d row(s) older than %d days from %s.",
            removed,
            retention_days,
            self._path.name,
        )
        return removed

    @staticmethod
    def _quote(cell: str) -> str:
        """Quote a CSV cell the same way :mod:`csv` would."""
        if any(ch in cell for ch in (',', '"', "\n", "\r")):
            escaped = cell.replace('"', '""')
            return f'"{escaped}"'
        return cell

    @staticmethod
    def _is_older_than(row: List[str], cutoff: datetime) -> bool:
        """Whether *row*'s leading timestamp predates *cutoff*.

        Rows with an unparseable timestamp are kept, so malformed data is never
        silently deleted.
        """
        if not row:
            return False
        try:
            return datetime.strptime(row[0], _TIMESTAMP_FORMAT) < cutoff
        except ValueError:
            return False


class HistoryLogger(_CsvLog):
    """Append one row per processed page to ``logs/history.csv``.

    Every outcome is recorded, including a reply whose text matches an earlier
    one. An earlier version suppressed repeated ``(page, reply)`` pairs forever,
    which was wrong on two counts: a chatbot answering the same question with the
    same canned text on a later cycle is new evidence that it is alive, and the
    caller derived its reply counter from whether the write happened - so those
    replies were also missing from the statistics. De-duplication, when wanted,
    belongs in reporting rather than in the write path.
    """

    def __init__(self, path: Path = config.HISTORY_CSV) -> None:
        super().__init__(path, HISTORY_HEADER)

    def log(
        self,
        page: str,
        status: str,
        reply: str = "",
        execution_time: float = 0.0,
    ) -> bool:
        """Write one history row; return ``True`` when the row reached disk."""
        return self._append(
            [
                datetime.now().strftime(_TIMESTAMP_FORMAT),
                page,
                status,
                (reply or "").strip(),
                f"{execution_time:.2f}",
            ]
        )


class RepliesLogger(_CsvLog):
    """Persist every received reply immediately to ``logs/replies.csv``.

    Kept separate from :class:`HistoryLogger` so the raw reply stream stays
    readable on its own, without the no-reply and skipped rows interleaved.
    """

    def __init__(self, path: Path = config.REPLIES_CSV) -> None:
        super().__init__(path, REPLIES_HEADER)

    def save(self, page: str, reply: str) -> bool:
        """Append a single reply row; return ``True`` when it reached disk."""
        return self._append(
            [datetime.now().strftime(_TIMESTAMP_FORMAT), page, reply]
        )
