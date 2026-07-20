"""Shared helpers: data loading, connectivity, screenshots, retry and stats.

Nothing in this module touches Playwright internals beyond the small typed
surface it needs, which keeps it easy to test in isolation.
"""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Optional, TypeVar
from urllib.parse import urlparse

import config
import platforms

T = TypeVar("T")

_INVALID_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")

# Section name (lower-cased) for the fallback pool used by any page that has no
# section of its own in ``messages.txt``.
DEFAULT_MESSAGE_KEY = "default"

# Accepted header names (lower-cased) for the conversation URL column, in
# priority order. "MessengerURL" is the historical name and is listed first so
# existing files keep working byte-for-byte; the neutral aliases exist because
# that name reads oddly next to an instagram.com address.
URL_COLUMN_ALIASES = ("messengerurl", "conversationurl", "url", "threadurl")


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
# Atomic file writes
# ---------------------------------------------------------------------------
def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Write *content* to *path* atomically.

    ``Path.write_text`` truncates before writing, so a crash mid-write leaves a
    truncated file behind. State files here are re-read by other processes (the
    dashboard reads ``stats.json``; the runner re-reads ``pages.csv``), and a
    half-written file is silently swallowed as "empty" by their error handling.
    Writing to a sibling temporary file and renaming makes the swap atomic on
    both Windows and POSIX, so a reader sees either the old file or the new one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(content, encoding=encoding)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Data model & loading
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PageTarget:
    """A single conversation target loaded from ``pages.csv``.

    ``platform`` is inferred from the URL host at load time rather than declared
    in the CSV, so it can never disagree with the address actually being opened.
    """

    name: str
    url: str
    platform: "platforms.Platform" = platforms.MESSENGER

    @property
    def platform_key(self) -> str:
        """Short key of the owning platform (``"messenger"``/``"instagram"``)."""
        return self.platform.key

    @property
    def platform_label(self) -> str:
        """Human-readable platform name, for logs and the dashboard."""
        return self.platform.label


class InvalidTargetURL(ValueError):
    """Raised when a conversation URL is not an allowed Messenger address."""


def resolve_target_url(url: str) -> "platforms.Platform":
    """Return the platform *url* belongs to, or raise :class:`InvalidTargetURL`.

    Targets come from an operator-editable CSV (writable through the dashboard)
    and are handed straight to ``page.goto`` on a browser carrying live sessions
    for both products. Without a check, a typo or an untrusted editor could
    point that authenticated browser at ``file:///`` or an arbitrary origin, so
    the scheme and host are constrained to the known platforms over HTTPS.

    Resolving and validating are the same operation on purpose: a URL is valid
    precisely because some platform claims its host, so there is no way to accept
    an address without also knowing which product it belongs to.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise InvalidTargetURL(
            f"must use https (got {parsed.scheme or 'no'} scheme): {url}"
        )
    host = (parsed.hostname or "").lower()
    platform = platforms.for_host(host)
    if platform is None:
        known = ", ".join(sorted(platforms.ALL_HOSTS))
        raise InvalidTargetURL(
            f"host {host or '(none)'} is not a supported conversation host "
            f"(expected one of: {known}): {url}"
        )
    return platform


def validate_target_url(url: str) -> str:
    """Return *url* if it is a usable conversation address.

    Thin wrapper over :func:`resolve_target_url`, kept because callers and tests
    use it as a boolean-ish check.
    """
    resolve_target_url(url)
    return url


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


def read_pages(
    path: Path = config.PAGES_CSV,
    logger: Optional[logging.Logger] = None,
) -> List[PageTarget]:
    """Load the list of conversation targets from ``data/pages.csv``.

    One file holds targets for every platform. Each row's platform is inferred
    from its URL host, so a Messenger link and an Instagram link sit side by side
    with no extra column and no migration.

    The CSV must contain a ``PageName`` column and a URL column. ``MessengerURL``
    is the historical name and still works; ``ConversationURL`` and ``URL`` are
    accepted as platform-neutral alternatives, since "MessengerURL" reads oddly
    next to an instagram.com address.

    Rows are skipped when the URL is missing or its host belongs to no known
    platform; each skip is reported through *logger*, because a silently ignored
    row means a page the operator believes is monitored is not being monitored.

    Raises :class:`FileNotFoundError` if the file is missing and
    :class:`ValueError` if no valid rows are found.
    """
    if not path.exists():
        raise FileNotFoundError(f"Pages file not found: {path}")

    log = logger or logging.getLogger(__name__)
    targets: List[PageTarget] = []
    skipped = 0
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Pages file has no header row: {path}")
        normalized = {name.strip().lower(): name for name in reader.fieldnames}
        name_col = normalized.get("pagename")
        # First alias present wins, so an existing file keeps working untouched.
        url_col = next(
            (normalized[alias] for alias in URL_COLUMN_ALIASES if alias in normalized),
            None,
        )
        if name_col is None or url_col is None:
            raise ValueError(
                "pages.csv must contain a 'PageName' column and one of "
                f"{', '.join(sorted(URL_COLUMN_ALIASES))}; found {reader.fieldnames}"
            )
        for row in reader:
            url = (row.get(url_col) or "").strip()
            name = (row.get(name_col) or "").strip()
            if not name and not url:
                continue  # genuinely blank row, nothing to report
            if not url:
                skipped += 1
                log.warning(
                    "pages.csv: '%s' has no %s and will NOT be monitored. "
                    "Add its conversation link to activate it.",
                    name or "(unnamed row)", url_col,
                )
                continue
            try:
                platform = resolve_target_url(url)
            except InvalidTargetURL as exc:
                skipped += 1
                log.error("pages.csv: refusing target '%s' - %s", name or url, exc)
                continue
            targets.append(PageTarget(name=name or url, url=url, platform=platform))

    if skipped:
        log.warning(
            "%d page row(s) in %s were skipped and are not being monitored.",
            skipped,
            path.name,
        )
    if not targets:
        raise ValueError(f"No valid page rows found in {path}")

    # Report the platform split once at load. An operator who pastes an
    # Instagram link into a Messenger-only setup otherwise gets no signal that a
    # second login is now required until the run stops mid-cycle to ask for it.
    breakdown = platforms_in_use(targets)
    if len(breakdown) > 1:
        log.info(
            "Loaded targets across %d platforms: %s",
            len(breakdown),
            ", ".join(f"{p.label} ({n})" for p, n in breakdown.items()),
        )
    return targets


def platforms_in_use(targets: List[PageTarget]) -> Dict["platforms.Platform", int]:
    """Return ``{platform: target count}`` for *targets*, in registry order.

    Drives two things: which platforms the session manager must authenticate,
    and the per-platform breakdown the dashboard shows.
    """
    counts: Dict["platforms.Platform", int] = {}
    for platform in platforms.ALL:
        matching = sum(1 for t in targets if t.platform is platform)
        if matching:
            counts[platform] = matching
    return counts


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
def prune_screenshots(
    directory: Path = config.SCREENSHOTS_DIR,
    keep: int = -1,
    logger: Optional[logging.Logger] = None,
) -> int:
    """Delete all but the *keep* newest PNGs in *directory*; return the count removed.

    Every retry and every give-up writes a screenshot and nothing ever removed
    them, so a sustained failure (a checkpointed account, changed markup) could
    fill the disk unattended. Pruning bounds that growth while keeping the most
    recent - and therefore most diagnostic - captures.
    """
    if keep < 0:
        keep = config.MAX_SCREENSHOTS
    if not directory.exists():
        return 0
    try:
        shots = sorted(
            directory.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True
        )
    except OSError:
        return 0

    removed = 0
    for stale in shots[keep:]:
        try:
            stale.unlink()
            removed += 1
        except OSError:  # pragma: no cover - file vanished or locked
            continue
    if removed and logger is not None:
        logger.debug("Pruned %d old screenshot(s), keeping the newest %d.", removed, keep)
    return removed


async def take_screenshot(page: object, prefix: str, logger: logging.Logger) -> Optional[Path]:
    """Save a timestamped screenshot of *page* into ``screenshots/``.

    Never raises: any failure is logged and ``None`` is returned so screenshot
    capture can be used freely inside exception handlers. Old captures are pruned
    on every write so the directory stays bounded.
    """
    try:
        config.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        target = config.SCREENSHOTS_DIR / f"{safe_filename(prefix)}_{now_compact()}.png"
        # ``page`` is a Playwright Page; typed as object to avoid a hard import.
        await page.screenshot(path=str(target), full_page=False)  # type: ignore[attr-defined]
        logger.info("Screenshot saved: %s", target.name)
        prune_screenshots(logger=logger)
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
    give_up: Optional[Callable[[Exception], bool]] = None,
) -> T:
    """Call *func* up to *attempts* times, sleeping *delay* seconds between tries.

    ``on_retry`` (if given) is awaited after every failed attempt with the
    raised exception and the attempt number, which is convenient for capturing
    diagnostics such as screenshots. ``give_up`` (if given) is consulted first:
    returning ``True`` re-raises immediately without further attempts, which
    avoids burning retries on an unrecoverable condition such as a dead browser.
    The final exception is re-raised if every attempt fails.
    :class:`asyncio.CancelledError` is never swallowed.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            return await func()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - retry boundary
            last_exc = exc
            if give_up is not None and give_up(exc):
                logger.debug("[%s] unrecoverable error, not retrying: %s", name, exc)
                raise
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


def backoff_delay(consecutive_failures: int) -> float:
    """Return the seconds to wait before retrying after *n* consecutive failures.

    Exponential with a ceiling: a transient blip recovers quickly while a
    persistent outage stops hammering the site (and stops generating one
    screenshot per attempt) every few seconds.
    """
    exponent = max(0, consecutive_failures - 1)
    return float(min(config.RESTART_DELAY * (2 ** exponent), config.MAX_BACKOFF_DELAY))


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
@dataclass
class StatsTracker:
    """Aggregate run statistics, persisted to ``logs/stats.json``.

    Counters are cumulative across restarts: :meth:`load` resumes from the file
    on disk so a restart does not silently reset the dashboard to zero.
    """

    sent: int = 0
    replies: int = 0
    no_reply: int = 0
    skipped: int = 0
    errors: int = 0
    cycles: int = 0
    started_at: str = field(default_factory=now_human)

    _FIELDS = ("sent", "replies", "no_reply", "skipped", "errors", "cycles")

    @classmethod
    def load(cls, path: Path = config.STATS_JSON) -> "StatsTracker":
        """Return a tracker seeded from *path*, or a fresh one if unreadable.

        Restarts are routine (browser crash, config change, machine reboot), so
        starting from zero every time made the persisted totals describe only the
        current process rather than the deployment.
        """
        tracker = cls()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return tracker
        if not isinstance(payload, dict):
            return tracker
        for name in cls._FIELDS:
            value = payload.get(name)
            if isinstance(value, int) and value >= 0:
                setattr(tracker, name, value)
        first_started = payload.get("started_at")
        if isinstance(first_started, str) and first_started:
            tracker.started_at = first_started
        return tracker

    def cycle_done(self) -> None:
        """Record that one full pass over all pages has completed."""
        self.cycles += 1

    def save(self, path: Path = config.STATS_JSON) -> None:
        """Write the current statistics to *path* as JSON, atomically."""
        payload = {name: getattr(self, name) for name in self._FIELDS}
        payload["started_at"] = self.started_at
        payload["last_updated"] = now_human()
        atomic_write_text(path, json.dumps(payload, indent=2))

    def summary(self) -> str:
        """Return a compact one-line human-readable summary."""
        return (
            f"cycles={self.cycles} sent={self.sent} replies={self.replies} "
            f"no_reply={self.no_reply} skipped={self.skipped} errors={self.errors}"
        )


def monotonic() -> float:
    """Thin wrapper around :func:`time.monotonic` for timing operations."""
    return time.monotonic()
