"""Central configuration for the Facebook Messenger automation application.

All tunable values live here so the rest of the codebase contains no magic
numbers and no hard-coded paths. Importing this module never has side effects
other than computing path constants.

Every setting can be overridden with an ``FBA_``-prefixed environment variable,
so the same source tree runs unmodified in different environments (and secrets
such as the dashboard token never need to be written into a tracked file)::

    FBA_HEADLESS=1 FBA_SEND_INTERVAL=600 python main.py

The module-level names are kept exactly as they were so existing imports
(``config.SEND_INTERVAL``, ``config.PAGES_CSV``, ...) continue to work.
"""
from __future__ import annotations

import os
from pathlib import Path

import platforms

# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------
_ENV_PREFIX = "FBA_"


def _env(name: str) -> str | None:
    """Return the raw ``FBA_<name>`` environment value, if set and non-empty."""
    value = os.environ.get(_ENV_PREFIX + name, "").strip()
    return value or None


def _env_int(name: str, default: int) -> int:
    """Read an integer setting from the environment, falling back to *default*.

    An unparseable value is a configuration error the operator needs to see, so
    it raises rather than silently reverting to the default.
    """
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{_ENV_PREFIX}{name} must be an integer, got {raw!r}") from exc


def _env_bool(name: str, default: bool) -> bool:
    """Read a boolean setting; accepts 1/true/yes/on and 0/false/no/off."""
    raw = _env(name)
    if raw is None:
        return default
    lowered = raw.lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{_ENV_PREFIX}{name} must be a boolean, got {raw!r}")


def _env_path(name: str, default: Path) -> Path:
    """Read a filesystem path setting, falling back to *default*."""
    raw = _env(name)
    return Path(raw).expanduser() if raw else default


# ---------------------------------------------------------------------------
# Core behaviour (required by the specification)
# ---------------------------------------------------------------------------
SEND_INTERVAL: int = _env_int("SEND_INTERVAL", 3600)  # Sleep after every full pass.
WAIT_REPLY: int = _env_int("WAIT_REPLY", 60)          # Max seconds to wait for a reply.
HEADLESS: bool = _env_bool("HEADLESS", False)         # Keep the browser window visible.
RETRY_COUNT: int = _env_int("RETRY_COUNT", 3)         # Attempts per page operation.
TIMEOUT: int = _env_int("TIMEOUT", 30000)             # Default Playwright timeout (ms).

# ---------------------------------------------------------------------------
# Secondary timing
# ---------------------------------------------------------------------------
RETRY_DELAY: int = _env_int("RETRY_DELAY", 5)              # Seconds between retries.
NAV_TIMEOUT: int = _env_int("NAV_TIMEOUT", TIMEOUT)        # Navigation timeout (ms).
READY_TIMEOUT: int = _env_int("READY_TIMEOUT", 15000)      # Max ms for the chat UI.
LOGIN_WAIT_TIMEOUT: int = _env_int("LOGIN_WAIT_TIMEOUT", 600)  # Manual-login window (s).
RESTART_DELAY: int = _env_int("RESTART_DELAY", 5)          # Base browser-restart delay.
NETWORK_RETRY_DELAY: int = _env_int("NETWORK_RETRY_DELAY", 10)  # Offline probe gap.

# How often to re-read the thread while waiting for a reply. Polling instead of
# sleeping the full WAIT_REPLY window returns as soon as the page answers, which
# cuts a typical cycle substantially without changing the worst case.
REPLY_POLL_INTERVAL: int = _env_int("REPLY_POLL_INTERVAL", 3)

# ---------------------------------------------------------------------------
# Failure handling
# ---------------------------------------------------------------------------
# A persistently failing loop (account checkpointed, Messenger markup changed)
# must not spin forever: back off exponentially up to a ceiling, then stop and
# alert rather than grinding the disk with screenshots.
MAX_CONSECUTIVE_FAILURES: int = _env_int("MAX_CONSECUTIVE_FAILURES", 10)
MAX_BACKOFF_DELAY: int = _env_int("MAX_BACKOFF_DELAY", 300)

# Consecutive cycles a page may stay silent before it is reported as down. This
# is the tool's primary alert: a client chatbot that stopped answering.
NO_REPLY_ALERT_THRESHOLD: int = _env_int("NO_REPLY_ALERT_THRESHOLD", 2)

# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------
# Screenshots have no natural bound - every retry writes one - so keep only the
# newest N. Logs hold third-party conversation content, so they are pruned by age.
MAX_SCREENSHOTS: int = _env_int("MAX_SCREENSHOTS", 200)
LOG_RETENTION_DAYS: int = _env_int("LOG_RETENTION_DAYS", 90)

# ---------------------------------------------------------------------------
# Filesystem layout
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent

# The session directory holds live authentication cookies and Chromium's
# password store. It defaults to living beside the code for convenience, but
# FBA_SESSION_DIR moves it outside the source tree so no directory-level
# operation (zip, copy, backup) can sweep up credentials with the project.
SESSION_DIR: Path = _env_path("SESSION_DIR", BASE_DIR / "session")
USER_DATA_DIR: Path = SESSION_DIR / "user_data"
STORAGE_STATE_PATH: Path = SESSION_DIR / "storage_state.json"
PROFILE_LOCK_PATH: Path = SESSION_DIR / ".profile.lock"

LOGS_DIR: Path = _env_path("LOGS_DIR", BASE_DIR / "logs")
SCREENSHOTS_DIR: Path = _env_path("SCREENSHOTS_DIR", BASE_DIR / "screenshots")
DATA_DIR: Path = _env_path("DATA_DIR", BASE_DIR / "data")

HISTORY_CSV: Path = LOGS_DIR / "history.csv"
ERROR_LOG: Path = LOGS_DIR / "errors.log"
STATS_JSON: Path = LOGS_DIR / "stats.json"
REPLIES_CSV: Path = LOGS_DIR / "replies.csv"

PAGES_CSV: Path = DATA_DIR / "pages.csv"
MESSAGES_FILE: Path = DATA_DIR / "messages.txt"

# ---------------------------------------------------------------------------
# Platforms
# ---------------------------------------------------------------------------
# Everything that differs between Messenger and Instagram - auth cookie,
# composer selectors, block phrases, allowed hosts - lives in `platforms.py`.
# The names below are kept as module-level constants because the rest of the
# codebase and the existing tests import them, but they are now *derived* from
# the registry rather than being a second place to edit. Adding a platform means
# editing platforms.py and nothing here.
HOME_URL: str = platforms.MESSENGER.home_url
LOGIN_URL: str = platforms.MESSENGER.login_url
MESSENGER_BASE: str = "https://www.messenger.com"

APP_NAME: str = "Helm BotChecker"

# Cookie proving an authenticated Messenger session. Instagram uses a different
# one (`sessionid`); see platforms.INSTAGRAM.
AUTH_COOKIE: str = platforms.MESSENGER.auth_cookie

# Hosts a conversation URL is allowed to point at, across every platform.
# Targets are operator-supplied (and editable through the dashboard), and they
# are handed to a browser carrying live sessions for both products - so anything
# outside this set is refused at load time rather than navigated to.
ALLOWED_URL_HOSTS: frozenset[str] = platforms.ALL_HOSTS

# Messenger's block phrases, kept for backwards compatibility. Platform-aware
# code should read `platform.block_phrases` instead - Instagram words these
# differently and a shared list would miss its variants.
BLOCK_PHRASES: tuple[str, ...] = platforms.MESSENGER.block_phrases
_LEGACY_BLOCK_PHRASES: tuple[str, ...] = (
    "Message unavailable",
    "You can't message this Page",
    "You can't message this account",
    "You can't reply to this conversation",
    "This content isn't available right now",
    "This person isn't available right now",
    "The link you followed may be broken",
)

# Messenger's composer selectors, kept for backwards compatibility.
# Platform-aware code should read `platform.composer_selectors`.
COMPOSER_SELECTORS: tuple[str, ...] = platforms.MESSENGER.composer_selectors
_LEGACY_COMPOSER_SELECTORS: tuple[str, ...] = (
    'div[aria-label="Message"][contenteditable="true"]',
    'div[aria-label^="Message"][role="textbox"]',
    'div[contenteditable="true"][role="textbox"]',
    'div[role="textbox"][contenteditable="true"]',
)

# Minimum plausible width (px) of the composer element. The reply reader infers
# sender direction from horizontal position relative to the composer's centre,
# which is only meaningful when the composer actually spans the message column.
# Below this the geometry is untrustworthy and detection is skipped.
MIN_COMPOSER_WIDTH: int = _env_int("MIN_COMPOSER_WIDTH", 200)

# Upper bound on text nodes the reader will accept as incoming messages. Blowing
# past this means the DOM changed and the geometry filter is matching page
# chrome, so the read is discarded instead of logging garbage as replies.
MAX_PLAUSIBLE_BUBBLES: int = _env_int("MAX_PLAUSIBLE_BUBBLES", 300)

# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
# The dashboard can start/stop the runner and rewrite the target list, so it is
# a privileged control surface. Set FBA_DASHBOARD_TOKEN to require a token
# before it renders anything; leave unset only when bound to localhost.
DASHBOARD_TOKEN: str | None = _env("DASHBOARD_TOKEN")

# ---------------------------------------------------------------------------
# Browser launch
# ---------------------------------------------------------------------------
# Reduce the most obvious automation fingerprints without breaking the page.
BROWSER_ARGS: list[str] = [
    "--disable-blink-features=AutomationControlled",
    "--disable-infobars",
    "--start-maximized",
    "--no-default-browser-check",
    "--no-first-run",
]

# Stops Chromium from advertising itself as automation-controlled.
IGNORE_DEFAULT_ARGS: list[str] = ["--enable-automation"]

# A realistic desktop user agent (optional but reduces friction).
USER_AGENT: str = _env("USER_AGENT") or (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
