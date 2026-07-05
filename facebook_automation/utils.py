"""Shared helpers: data loading, connectivity, screenshots, retry and stats.

Nothing in this module touches Playwright internals beyond the small typed
surface it needs, which keeps it easy to test in isolation.
"""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import re
import socket
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Optional, TypeVar

import config

T = TypeVar("T")

_INVALID_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")

# Section name (lower-cased) for the fallback pool used by any page that has no
# section of its own in ``messages.txt``.
DEFAULT_MESSAGE_KEY = "default"


# ---------------------------------------------------------------------------
# Time / filename helpers
# ---------------------------------------------------------------------------
def now_human() -> str:
    """Return the current local time as ``YYYY-MM-DD HH:MM:SS``."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_compact() -> str:
    """Return the current local time as ``YYYYMMDD_HHMMSS`` (filename safe)."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def safe_filename(name: str) -> str:
    """Sanitise *name* so it is safe to use as part of a filename."""
    cleaned = _INVALID_FILENAME.sub("_", name.strip())
    return cleaned.strip("_") or "unnamed"


# ---------------------------------------------------------------------------
# Data model & loading
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PageTarget:
    """A single Messenger conversation target loaded from ``pages.csv``."""

    name: str
    url: str


def read_message_pools(path: Path = config.MESSAGES_FILE) -> Dict[str, List[str]]:
    """Read per-page message pools from ``data/messages.txt``.

    The file holds one message per line. A line of the form ``[Page Name]`` opens
    a section whose following lines become that page's own rotation pool (matched
    to ``PageName`` in ``pages.csv``, case-insensitively). Lines under
    ``[default]`` — or any lines before the first section header — form the
    fallback pool used by any page without its own section. Blank lines and lines
    starting with ``#`` are ignored.

    Each page rotates through its pool independently, so every cycle sends a given
    page a different message than the one before. Returns a mapping of lower-cased
    section name (``"default"`` for the fallback) to its list of messages.

    Raises :class:`FileNotFoundError` if the file is missing and
    :class:`ValueError` if it contains no messages at all.
    """
    if not path.exists():
        raise FileNotFoundError(f"Message file not found: {path}")

    pools: Dict[str, List[str]] = {}
    section = DEFAULT_MESSAGE_KEY
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower() or DEFAULT_MESSAGE_KEY
            pools.setdefault(section, [])
            continue
        pools.setdefault(section, []).append(line)

    pools = {name: messages for name, messages in pools.items() if messages}
    if not pools:
        raise ValueError(f"Message file has no messages: {path}")
    return pools


def read_pages(path: Path = config.PAGES_CSV) -> List[PageTarget]:
    """Load the list of page targets from ``data/pages.csv``.

    The CSV must contain ``PageName`` and ``MessengerURL`` columns. Rows with a
    missing URL are skipped. Raises :class:`FileNotFoundError` if the file is
    missing and :class:`ValueError` if no valid rows are found.
    """
    if not path.exists():
        raise FileNotFoundError(f"Pages file not found: {path}")

    targets: List[PageTarget] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Pages file has no header row: {path}")
        normalized = {name.strip().lower(): name for name in reader.fieldnames}
        name_col = normalized.get("pagename")
        url_col = normalized.get("messengerurl")
        if name_col is None or url_col is None:
            raise ValueError(
                "pages.csv must contain 'PageName' and 'MessengerURL' columns; "
                f"found {reader.fieldnames}"
            )
        for row in reader:
            url = (row.get(url_col) or "").strip()
            name = (row.get(name_col) or "").strip()
            if not url:
                continue
            targets.append(PageTarget(name=name or url, url=url))

    if not targets:
        raise ValueError(f"No valid page rows found in {path}")
    return targets


# ---------------------------------------------------------------------------
# Connectivity
# ---------------------------------------------------------------------------
def is_connected(host: str = "www.facebook.com", port: int = 443, timeout: float = 4.0) -> bool:
    """Return ``True`` if a TCP connection to *host*:*port* succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


async def wait_for_connection(logger: logging.Logger) -> None:
    """Block until internet connectivity is restored.

    Probes :func:`is_connected` repeatedly, sleeping between attempts, and logs
    the transition from offline to online.
    """
    if is_connected():
        return
    logger.warning("Internet connection lost. Waiting to reconnect...")
    while not is_connected():
        await asyncio.sleep(config.NETWORK_RETRY_DELAY)
    logger.info("Internet connection restored. Resuming.")


# ---------------------------------------------------------------------------
# Screenshots
# ---------------------------------------------------------------------------
async def take_screenshot(page: object, prefix: str, logger: logging.Logger) -> Optional[Path]:
    """Save a timestamped screenshot of *page* into ``screenshots/``.

    Never raises: any failure is logged and ``None`` is returned so screenshot
    capture can be used freely inside exception handlers.
    """
    try:
        config.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        target = config.SCREENSHOTS_DIR / f"{safe_filename(prefix)}_{now_compact()}.png"
        # ``page`` is a Playwright Page; typed as object to avoid a hard import.
        await page.screenshot(path=str(target), full_page=False)  # type: ignore[attr-defined]
        logger.info("Screenshot saved: %s", target.name)
        return target
    except Exception as exc:  # pragma: no cover - best-effort diagnostics
        logger.error("Could not capture screenshot (%s): %s", prefix, exc)
        return None


# ---------------------------------------------------------------------------
# Retry
# ---------------------------------------------------------------------------
async def async_retry(
    func: Callable[[], Awaitable[T]],
    *,
    attempts: int,
    delay: float,
    logger: logging.Logger,
    name: str = "operation",
    on_retry: Optional[Callable[[Exception, int], Awaitable[None]]] = None,
) -> T:
    """Call *func* up to *attempts* times, sleeping *delay* seconds between tries.

    ``on_retry`` (if given) is awaited after every failed attempt with the
    raised exception and the attempt number, which is convenient for capturing
    diagnostics such as screenshots. The final exception is re-raised if every
    attempt fails. :class:`asyncio.CancelledError` is never swallowed.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            return await func()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - retry boundary
            last_exc = exc
            logger.warning("[%s] attempt %d/%d failed: %s", name, attempt, attempts, exc)
            if on_retry is not None:
                try:
                    await on_retry(exc, attempt)
                except Exception:  # pragma: no cover - diagnostics only
                    pass
            if attempt < attempts:
                await asyncio.sleep(delay)
    assert last_exc is not None  # for type checkers; loop ran at least once
    raise last_exc


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
@dataclass
class StatsTracker:
    """Aggregate run statistics, persisted to ``logs/stats.json``."""

    sent: int = 0
    replies: int = 0
    no_reply: int = 0
    skipped: int = 0
    errors: int = 0
    cycles: int = 0
    started_at: str = field(default_factory=now_human)

    def cycle_done(self) -> None:
        """Record that one full pass over all pages has completed."""
        self.cycles += 1

    def save(self, path: Path = config.STATS_JSON) -> None:
        """Write the current statistics to *path* as JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        payload["last_updated"] = now_human()
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def summary(self) -> str:
        """Return a compact one-line human-readable summary."""
        return (
            f"cycles={self.cycles} sent={self.sent} replies={self.replies} "
            f"no_reply={self.no_reply} skipped={self.skipped} errors={self.errors}"
        )


def monotonic() -> float:
    """Thin wrapper around :func:`time.monotonic` for timing operations."""
    return time.monotonic()
