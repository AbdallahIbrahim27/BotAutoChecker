"""Central configuration for the Facebook Messenger automation application.

All tunable values live here so the rest of the codebase contains no magic
numbers and no hard-coded paths. Importing this module never has side effects
other than computing path constants.
"""
from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Core behaviour (required by the specification)
# ---------------------------------------------------------------------------
SEND_INTERVAL: int = 1800   # Seconds to sleep after every full pass over pages.
WAIT_REPLY: int = 60        # Seconds to wait for a reply after sending.
HEADLESS: bool = False      # Keep the browser window visible.
RETRY_COUNT: int = 3        # Attempts before a per-page operation is abandoned.
TIMEOUT: int = 30000        # Default Playwright timeout, in milliseconds.

# ---------------------------------------------------------------------------
# Secondary timing
# ---------------------------------------------------------------------------
RETRY_DELAY: int = 5            # Seconds between retry attempts.
NAV_TIMEOUT: int = TIMEOUT      # Navigation timeout (ms).
READY_TIMEOUT: int = 15000      # Max ms to wait for the conversation UI to render.
LOGIN_WAIT_TIMEOUT: int = 600   # Seconds to wait for the manual first-time login.
RESTART_DELAY: int = 5          # Seconds to wait before restarting a crashed browser.
NETWORK_RETRY_DELAY: int = 10   # Seconds between connectivity probes while offline.

# ---------------------------------------------------------------------------
# Filesystem layout
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent
SESSION_DIR: Path = BASE_DIR / "session"
USER_DATA_DIR: Path = SESSION_DIR / "user_data"
STORAGE_STATE_PATH: Path = SESSION_DIR / "storage_state.json"
LOGS_DIR: Path = BASE_DIR / "logs"
SCREENSHOTS_DIR: Path = BASE_DIR / "screenshots"
DATA_DIR: Path = BASE_DIR / "data"

HISTORY_CSV: Path = LOGS_DIR / "history.csv"
ERROR_LOG: Path = LOGS_DIR / "errors.log"
STATS_JSON: Path = LOGS_DIR / "stats.json"
REPLIES_CSV: Path = LOGS_DIR / "replies.csv"

PAGES_CSV: Path = DATA_DIR / "pages.csv"
MESSAGES_FILE: Path = DATA_DIR / "messages.txt"

# ---------------------------------------------------------------------------
# Facebook / Messenger
# ---------------------------------------------------------------------------
HOME_URL: str = "https://www.facebook.com/"
LOGIN_URL: str = "https://www.facebook.com/login"
MESSENGER_BASE: str = "https://www.messenger.com"

APP_NAME: str = "Facebook Messenger Automation"

# Cookie that is only present once the user is authenticated.
AUTH_COOKIE: str = "c_user"

# Phrases that indicate a conversation cannot receive a message. Matched
# case-insensitively against the visible page text.
BLOCK_PHRASES: tuple[str, ...] = (
    "Message unavailable",
    "You can't message this Page",
    "You can't message this account",
    "You can't reply to this conversation",
    "This content isn't available right now",
    "This person isn't available right now",
    "The link you followed may be broken",
)

# Candidate selectors for the message composer. The first one that becomes
# visible is used, which keeps the automation resilient to Messenger's
# frequently changing markup.
COMPOSER_SELECTORS: tuple[str, ...] = (
    'div[aria-label="Message"][contenteditable="true"]',
    'div[aria-label^="Message"][role="textbox"]',
    'div[contenteditable="true"][role="textbox"]',
    'div[role="textbox"][contenteditable="true"]',
)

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
USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
