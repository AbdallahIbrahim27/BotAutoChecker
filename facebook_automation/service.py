"""Application services behind the dashboard UI.

Process control, data access, validated writes and the destructive maintenance
actions live here rather than in ``dashboard.py`` so that:

* the logic is testable without a Streamlit script run context, and
* the view layer stays declarative — it renders what these functions return.

Nothing here imports from :mod:`ui`; the dependency runs one way only.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import pandas as pd

import config
import logger as log_module
import platforms
import utils

try:
    import psutil
except ImportError:  # pragma: no cover - psutil is listed in requirements
    psutil = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform.startswith("win")
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
PID_FILE: Path = config.LOGS_DIR / ".runner.pid"
MAIN_SCRIPT: Path = config.BASE_DIR / "main.py"
ARCHIVE_DIR: Path = config.LOGS_DIR / "archive"

# How far a recorded start time may drift from the live one before the record is
# treated as describing a different process.
_CREATE_TIME_TOLERANCE = 1.0


# ---------------------------------------------------------------------------
# Process tracking
# ---------------------------------------------------------------------------
def _read_record() -> Optional[dict]:
    """Return the tracked runner record, or ``None`` if absent/unreadable."""
    try:
        raw = PID_FILE.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, OSError):
        return None
    if not raw:
        return None
    try:
        record = json.loads(raw)
    except json.JSONDecodeError:
        record = None

    if isinstance(record, dict) and "pid" in record:
        return record
    # Legacy format: a bare PID. Note a bare integer is itself valid JSON, so
    # this is reached through the int branch, not a decode error.
    if isinstance(record, int):
        return {"pid": record, "created": None}
    try:
        return {"pid": int(raw), "created": None}
    except ValueError:
        return None


def read_pid() -> Optional[int]:
    """Return the tracked runner PID, or ``None`` if there is no record."""
    record = _read_record()
    if record is None:
        return None
    try:
        return int(record["pid"])
    except (TypeError, ValueError):
        return None


def clear_pid() -> None:
    """Remove the PID file if present."""
    try:
        PID_FILE.unlink()
    except FileNotFoundError:
        pass


def _write_record(pid: int) -> None:
    """Record *pid* with its start time so it can be re-identified later."""
    created: Optional[float] = None
    if psutil is not None:
        try:
            created = psutil.Process(pid).create_time()
        except psutil.Error:  # pragma: no cover - process exited immediately
            created = None
    utils.atomic_write_text(PID_FILE, json.dumps({"pid": pid, "created": created}))


def _is_tracked_runner(record: dict) -> bool:
    """Whether *record* still identifies our live automation process.

    Checking only "does a process with this number exist" is unsafe: PIDs are
    recycled aggressively, so after an unclean shutdown the recorded number can
    belong to something unrelated — and Stop would then kill that process tree.
    Start time plus command line identifies the process, not just its slot.
    """
    try:
        pid = int(record["pid"])
    except (KeyError, TypeError, ValueError):
        return False

    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
                return False
            created = record.get("created")
            if created is not None:
                if abs(proc.create_time() - float(created)) > _CREATE_TIME_TOLERANCE:
                    return False
            elif MAIN_SCRIPT.name not in " ".join(proc.cmdline()):
                return False
            return True
        except (psutil.Error, ValueError):
            return False

    if IS_WINDOWS:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            capture_output=True, text=True,
        )
        # Parse the CSV field rather than substring-matching the whole output,
        # which would let PID 841 match a line for PID 8412.
        for line in out.stdout.splitlines():
            fields = [field.strip('"') for field in line.split('","')]
            if len(fields) >= 2 and fields[1].strip('"') == str(pid):
                return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _pid_alive(pid: int) -> bool:
    """Whether *pid* is live (no identity check)."""
    return _is_tracked_runner({"pid": pid, "created": None})


def is_running() -> bool:
    """Whether the tracked automation process is currently alive."""
    record = _read_record()
    if record is None:
        return False
    if _is_tracked_runner(record):
        return True
    clear_pid()
    return False


def runner_uptime() -> Optional[float]:
    """Seconds the tracked runner has been alive, or ``None`` if not running."""
    record = _read_record()
    if record is None or psutil is None or not _is_tracked_runner(record):
        return None
    try:
        return time.time() - psutil.Process(int(record["pid"])).create_time()
    except (psutil.Error, TypeError, ValueError):  # pragma: no cover
        return None


def _wait_exit(pid: int, timeout: float) -> bool:
    """Poll until *pid* exits or *timeout* seconds elapse."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.4)
    return not _pid_alive(pid)


def _kill_tree(pid: int) -> None:
    """Force-terminate *pid* and all of its children (the Chromium tree)."""
    if psutil is not None:
        try:
            parent = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return
        procs = parent.children(recursive=True) + [parent]
        for proc in procs:
            try:
                proc.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(procs, timeout=5)
        for proc in alive:
            try:
                proc.kill()
            except psutil.Error:
                pass
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def start_runner() -> Tuple[bool, str]:
    """Launch ``main.py`` as a background process if not already running."""
    if is_running():
        return False, "Automation is already running."
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    creationflags = CREATE_NEW_PROCESS_GROUP if IS_WINDOWS else 0
    try:
        proc = subprocess.Popen(
            [sys.executable, str(MAIN_SCRIPT)],
            cwd=str(config.BASE_DIR),
            creationflags=creationflags,
        )
    except Exception as exc:  # pragma: no cover - launch failure
        return False, f"Failed to start: {exc}"
    _write_record(proc.pid)
    return True, f"Started automation (PID {proc.pid})."


def stop_runner() -> Tuple[bool, str]:
    """Stop the background process gracefully, then force-kill if needed."""
    record = _read_record()
    if record is None or not _is_tracked_runner(record):
        clear_pid()
        return False, "Automation is not running."
    pid = int(record["pid"])

    try:
        if IS_WINDOWS:
            os.kill(pid, signal.CTRL_BREAK_EVENT)
        else:
            os.kill(pid, signal.SIGINT)
    except Exception:
        pass
    _wait_exit(pid, timeout=12)

    # Re-verify identity before escalating: the graceful signal may already have
    # exited the process and freed the PID for reuse.
    if _is_tracked_runner(record):
        _kill_tree(pid)
        _wait_exit(pid, timeout=5)

    clear_pid()
    return True, "Stopped automation."


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------
def file_mtime(path: Path) -> float:
    """Modification time of *path*, or 0.0 when absent. Used as a cache key."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def data_version() -> Tuple[float, float, float]:
    """Combined mtime fingerprint of every file the dashboard reads.

    Passed as a cache key so cached frames invalidate the moment the runner
    writes, without polling the file contents.
    """
    return (file_mtime(config.HISTORY_CSV),
            file_mtime(config.REPLIES_CSV),
            file_mtime(config.STATS_JSON))


def load_stats() -> dict:
    """Return ``stats.json`` (empty dict if missing or invalid)."""
    try:
        return json.loads(config.STATS_JSON.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def read_csv(path: Path) -> pd.DataFrame:
    """Return a CSV as a DataFrame, or an empty frame if missing/unreadable."""
    try:
        return pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def tail(path: Path, lines: int = 300) -> str:
    """Return the last *lines* lines of a text file."""
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except (FileNotFoundError, OSError):
        return ""
    return "\n".join(content.splitlines()[-lines:])


def configured_pages() -> List[str]:
    """Page names currently listed in ``pages.csv`` (including inactive rows)."""
    frame = read_csv(config.PAGES_CSV)
    if frame.empty or "PageName" not in frame.columns:
        return []
    return [str(name).strip() for name in frame["PageName"].dropna()
            if str(name).strip()]


def page_platforms() -> dict:
    """Return ``{page name: platform key}`` from ``pages.csv``.

    The history log records only a page *name*, not which product it lives on,
    so the platform has to be joined back in from the target list. Doing that
    here rather than widening history.csv keeps every existing log row valid —
    a schema change would strand months of data behind a migration.
    """
    mapping = {}
    try:
        for target in utils.read_pages(config.PAGES_CSV):
            mapping[target.name] = target.platform_key
    except (ValueError, FileNotFoundError, OSError):
        return {}
    return mapping


def platform_counts() -> dict:
    """Return ``{platform key: active target count}``."""
    counts = {}
    for key in page_platforms().values():
        counts[key] = counts.get(key, 0) + 1
    return counts


def active_page_count() -> int:
    """How many configured pages have a usable Messenger URL."""
    try:
        return len(utils.read_pages(config.PAGES_CSV))
    except (ValueError, FileNotFoundError, OSError):
        return 0


# ---------------------------------------------------------------------------
# Validated writes
# ---------------------------------------------------------------------------
def save_messages(text: str) -> Tuple[bool, str]:
    """Validate and atomically save ``messages.txt``.

    Parsed before it replaces the live file: an edit that leaves no messages
    would otherwise be accepted here and only surface as a crash on next start,
    after the good content had already been overwritten.
    """
    content = text.strip() + "\n"
    tmp = config.MESSAGES_FILE.with_name(config.MESSAGES_FILE.name + ".validate")
    try:
        tmp.write_text(content, encoding="utf-8")
        pools = utils.read_message_pools(tmp)
    except (ValueError, OSError) as exc:
        return False, f"Not saved — {exc}"
    finally:
        tmp.unlink(missing_ok=True)

    try:
        utils.atomic_write_text(config.MESSAGES_FILE, content)
    except OSError as exc:
        return False, f"Could not write messages.txt: {exc}"
    return True, f"Saved messages.txt ({len(pools)} section(s))."


def save_pages(frame: pd.DataFrame) -> Tuple[bool, str]:
    """Validate and atomically save ``pages.csv``."""
    cleaned = frame.dropna(how="all")
    csv_text = cleaned.to_csv(index=False)
    tmp = config.PAGES_CSV.with_name(config.PAGES_CSV.name + ".validate")
    try:
        tmp.write_text(csv_text, encoding="utf-8")
        targets = utils.read_pages(tmp)
    except (ValueError, OSError) as exc:
        return False, f"Not saved — {exc}"
    finally:
        tmp.unlink(missing_ok=True)

    try:
        utils.atomic_write_text(config.PAGES_CSV, csv_text)
    except OSError as exc:
        return False, f"Could not write pages.csv: {exc}"
    inactive = len(cleaned) - len(targets)
    suffix = f" · {inactive} row(s) inactive (missing or invalid URL)" if inactive else ""
    return True, f"Saved pages.csv — {len(targets)} active target(s){suffix}."


# ---------------------------------------------------------------------------
# Destructive maintenance
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ClearResult:
    """Outcome of a destructive action."""

    ok: bool
    message: str
    archived: Optional[Path] = None


def _archive(path: Path) -> Optional[Path]:
    """Copy *path* into ``logs/archive/`` with a timestamped name.

    These files hold third-party conversation content that cannot be recovered
    from anywhere else, so a "clear" moves it aside rather than destroying it.
    The archive is what makes the action safe to offer in a UI at all.

    Returns ``None`` when there is nothing worth preserving — an absent file, an
    empty one, or a CSV holding only its header row. Archiving those would just
    accumulate noise that buries the archives that do matter.
    """
    if not path.exists() or path.stat().st_size == 0:
        return None
    if path.suffix == ".csv" and _row_count(path) == 0:
        return None
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = ARCHIVE_DIR / f"{path.stem}_{stamp}{path.suffix}"
    shutil.copy2(path, target)
    return target


def _truncate_csv(path: Path, header: tuple) -> None:
    """Reset *path* to just its header row, atomically."""
    buffer = ",".join(header) + "\n"
    utils.atomic_write_text(path, buffer)


def _row_count(path: Path) -> int:
    """Number of data rows in a CSV (header excluded)."""
    try:
        with path.open("r", newline="", encoding="utf-8") as handle:
            return max(0, sum(1 for _ in csv.reader(handle)) - 1)
    except (OSError, csv.Error):
        return 0


def clear_history(archive: bool = True) -> ClearResult:
    """Empty ``history.csv``, archiving it first."""
    try:
        count = _row_count(config.HISTORY_CSV)
        saved = _archive(config.HISTORY_CSV) if archive else None
        _truncate_csv(config.HISTORY_CSV, log_module.HISTORY_HEADER)
    except OSError as exc:
        return ClearResult(False, f"Could not clear message history: {exc}")
    return ClearResult(True, f"Cleared {count} history row(s).", saved)


def clear_replies(archive: bool = True) -> ClearResult:
    """Empty ``replies.csv``, archiving it first."""
    try:
        count = _row_count(config.REPLIES_CSV)
        saved = _archive(config.REPLIES_CSV) if archive else None
        _truncate_csv(config.REPLIES_CSV, log_module.REPLIES_HEADER)
    except OSError as exc:
        return ClearResult(False, f"Could not clear replies: {exc}")
    return ClearResult(True, f"Cleared {count} reply row(s).", saved)


def clear_logs(archive: bool = True) -> ClearResult:
    """Empty ``errors.log``, archiving it first."""
    try:
        saved = _archive(config.ERROR_LOG) if archive else None
        utils.atomic_write_text(config.ERROR_LOG, "")
    except OSError as exc:
        return ClearResult(False, f"Could not clear the error log: {exc}")
    return ClearResult(True, "Cleared the error log.", saved)


def reset_statistics() -> ClearResult:
    """Reset the cumulative counters in ``stats.json`` to zero.

    Left as its own action rather than folded into "clear history": the counters
    and the CSV logs are independent surfaces, and clearing one while keeping the
    other is a legitimate thing to want.
    """
    try:
        utils.StatsTracker().save(config.STATS_JSON)
    except OSError as exc:
        return ClearResult(False, f"Could not reset statistics: {exc}")
    return ClearResult(True, "Statistics reset to zero.")


def archived_files() -> List[Path]:
    """Existing archives, newest first."""
    if not ARCHIVE_DIR.exists():
        return []
    try:
        return sorted(ARCHIVE_DIR.iterdir(), key=lambda p: p.stat().st_mtime,
                      reverse=True)
    except OSError:  # pragma: no cover
        return []
