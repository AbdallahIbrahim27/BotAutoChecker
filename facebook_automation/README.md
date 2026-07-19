# Facebook Messenger Automation

Automates sending a message from **your personal Facebook account** to one or
more Facebook Pages through the Messenger **web interface**, then watches each
conversation for a reply.

It drives a real Chromium browser with [Playwright](https://playwright.dev/python/)
and interacts with the site exactly as a human would. It does **not** use the
Meta Graph API or the Messenger Platform API.

> **Important / responsible use**
> This tool automates *your own* account. Automating Facebook may violate
> Facebook's Terms of Service and can lead to rate-limiting or account
> restrictions. Use it only on accounts you own, for messages you are
> authorized to send, and keep volumes low and human-like. You are responsible
> for how you use it.

> **⚠ The `session/` folder contains live credentials**
> `session/storage_state.json` and `session/user_data/` hold your Facebook
> authentication cookies and Chromium's password store. Anyone with a copy can
> sign in as you **without your password and without triggering 2FA**.
>
> - Never commit, zip, copy or share that folder. To build a distributable, run
>   `python scripts/package.py` — it works from an allowlist and refuses to
>   include credentials.
> - To keep credentials out of the project tree entirely, set `FBA_SESSION_DIR`
>   to a path outside it.
> - If a copy may have leaked: Facebook → *Settings → Security → Where You're
>   Logged In → Log out of all sessions*, then change your password.

---

## Features

- Manual first-time login, then a fully reusable saved session.
- Persistent Chromium context (cookies + storage state reused across runs),
  guarded by a lock so two processes can never corrupt the profile.
- Reads page targets from `data/pages.csv` and per-page message pools from `data/messages.txt`.
- Each page rotates through its own list of messages, sending it a different message every cycle, waits, and detects replies from the thread.
- **Alerts when a page stops replying** (and again when it recovers), not only
  when one answers — that transition is the signal this tool exists to produce.
- Per-reply notification: console output, system sound, and desktop toast.
- CSV history log, dedicated replies log, error log, and JSON run statistics
  that stay cumulative across restarts.
- Screenshots captured automatically on errors and retries, pruned to the newest
  `MAX_SCREENSHOTS` so they cannot fill the disk.
- Retry with timeout handling, automatic page reload, graceful exception handling.
  Only the open-and-send step is retried, so a page is never messaged twice.
- Exponential backoff between failed cycles and a circuit breaker that stops and
  alerts rather than grinding after `MAX_CONSECUTIVE_FAILURES`.
- Automatic browser restart if the browser crashes.
- Internet-loss detection with automatic resume after reconnecting.
- Skips pages that can't be messaged ("Message unavailable", "You can't message
  this Page", missing composer, etc.).
- Edits to `pages.csv` / `messages.txt` are picked up at the next cycle without
  a restart.
- Runs forever: full pass over all pages, then sleeps 30 minutes, then repeats.

---

## Folder structure

```
facebook_automation/
├── main.py            # Entry point + orchestration loop
├── config.py          # All configuration constants and paths (FBA_* overridable)
├── login.py           # Browser launch + login + session persistence + profile lock
├── messenger.py       # Open conversation, detect blockers, send message
├── monitor.py         # Read conversation and detect replies
├── rotation.py        # Per-page message rotation (pure logic)
├── health.py          # Per-page silence tracking + alert transitions (pure logic)
├── notifier.py        # Sound + desktop notifications (replies and alerts)
├── logger.py          # Logging setup + history/replies CSV writers + retention
├── utils.py           # Data loading, validation, screenshots, retry, stats
├── dashboard.py       # Optional local Streamlit control panel
├── diagnose.py        # Read-only reply-detection diagnostic (sends nothing)
├── scripts/
│   └── package.py     # Build a distributable that cannot contain credentials
├── tests/             # pytest suite (no browser required)
├── requirements.txt   # Pinned runtime dependencies
├── requirements-dev.txt
├── pyproject.toml
├── README.md
│
├── session/           # ⚠ LIVE CREDENTIALS - never copy or share
├── logs/              # history.csv, replies.csv, errors.log, stats.json
├── screenshots/       # Error/retry screenshots (timestamped, auto-pruned)
└── data/
    ├── pages.csv      # Columns: PageName, MessengerURL
    ├── pages.example.csv
    └── messages.txt   # Per-page message pools ([Page Name] sections, one msg per line)
```

---

## Installation

Requires **Python 3.10+** (works on 3.12).

```bash
# 1. (recommended) create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. install Python dependencies
pip install -r requirements.txt

# 3. install the Chromium browser used by Playwright
python -m playwright install chromium
```

---

## Configure your data

1. **`data/messages.txt`** — one message per line, grouped into per-page
   sections so each page is asked questions relevant to *it*:

   ```
   [default]
   Hello, tell me about your services
   What are your prices and packages?

   [MSA Page]
   What are the tuition fees for the Pharmacy faculty?
   How can I apply for the 2026/2027 academic year?

   [Menatours Page]
   What travel packages do you offer?
   How much is a trip to Hurghada?
   ```

   - A `[Page Name]` line starts a section and must match a `PageName` in
     `pages.csv` (case-insensitive).
   - A page with no section of its own falls back to the `[default]` section.
   - Each page rotates through **its own** list independently, sending a
     different message each cycle (wrapping back to the top after the last line).
     Use at least two lines per section for variety.
   - Blank lines and lines starting with `#` are ignored.

2. **`data/pages.csv`** — one row per page, with a header line:

   ```csv
   PageName,MessengerURL
   My Favourite Cafe,https://www.messenger.com/t/1234567890
   Local Bookstore,https://www.facebook.com/messages/t/0987654321
   ```

   - `PageName` is a label used in logs and notifications.
   - `MessengerURL` is the direct conversation link. Either
     `https://www.messenger.com/t/<id>` or
     `https://www.facebook.com/messages/t/<id>` works. To find it, open the
     conversation in your browser and copy the address bar URL.
   - Only `https://` URLs on Facebook/Messenger hosts are accepted — the browser
     driving these carries your live session, so other addresses are refused.
   - A row with a **blank URL is not monitored**. That is a valid way to park a
     page, and it is reported at startup so it can't be mistaken for coverage.

   See `data/pages.example.csv` for a starting point.

---

## First-time login (how it works)

On the **first run** there is no saved session, so the program:

1. Opens a visible Chromium window.
2. Navigates to the Facebook login page.
3. Waits (up to `LOGIN_WAIT_TIMEOUT`, 10 minutes by default) while **you log in
   manually** in that window — including any two-factor or checkpoint steps.
4. Detects success via the Facebook authentication cookie.
5. Saves the session to `session/storage_state.json` and the persistent
   `session/user_data/` directory.

You will see clear instructions printed in the terminal during this step.

### How sessions work afterward

Every later run reuses `session/user_data/` (persistent context) and the saved
storage state, so **you are never asked to log in again** — unless the session
expires or you log out. If it expires, the program detects that there is no
valid session and simply walks you through the manual login again.

To force a fresh login, delete the `session/` contents (or just
`session/storage_state.json` and `session/user_data/`).

---

## Run

```bash
python main.py
```

What happens each cycle, for every page:

1. Opens the Messenger conversation and waits for it to load.
2. Checks whether the page can be messaged; if not, it is **skipped**.
3. Types and sends this cycle's message (rotated each cycle), then prints `Message sent successfully.`
4. Waits `WAIT_REPLY` seconds (default 60).
5. Reads the thread. If the page replied it prints `Reply received` followed by
   the reply text, plays a sound, and shows a desktop notification. Otherwise it
   prints `No reply.`
6. Records the outcome in the logs.

After all pages are processed it sleeps for `SEND_INTERVAL` seconds (default
1800 = 30 minutes) and repeats forever. Press **Ctrl+C** to stop gracefully;
statistics are saved on exit.

---

## Configuration

Defaults live in [`config.py`](config.py). **Every one can be overridden with an
`FBA_`-prefixed environment variable**, so you never need to edit tracked source
to change behaviour for a run:

```bash
# Windows PowerShell
$env:FBA_WAIT_REPLY = "90"; $env:FBA_HEADLESS = "1"; python main.py

# macOS/Linux
FBA_WAIT_REPLY=90 FBA_HEADLESS=1 python main.py
```

| Setting                    | Default | Meaning                                             |
|----------------------------|---------|-----------------------------------------------------|
| `SEND_INTERVAL`            | `1800`  | Seconds to sleep after each full pass over pages.   |
| `WAIT_REPLY`               | `60`    | Max seconds to wait for a reply (polled, not slept).|
| `HEADLESS`                 | `False` | Keep the browser visible (`True` to hide it).       |
| `RETRY_COUNT`              | `3`     | Attempts before giving up on a page.                |
| `TIMEOUT`                  | `30000` | Default Playwright timeout, in milliseconds.        |
| `REPLY_POLL_INTERVAL`      | `3`     | Seconds between thread re-reads while waiting.      |
| `NO_REPLY_ALERT_THRESHOLD` | `2`     | Consecutive silent cycles before a page is reported down. |
| `MAX_CONSECUTIVE_FAILURES` | `10`    | Failed cycles before the run halts and alerts.      |
| `MAX_SCREENSHOTS`          | `200`   | Newest screenshots kept; older ones are pruned.     |
| `LOG_RETENTION_DAYS`       | `90`    | Age at which history/reply rows are dropped.        |
| `SESSION_DIR`              | `./session` | Where credentials live. Point this outside the project tree. |
| `DASHBOARD_TOKEN`          | unset   | If set, the dashboard requires this token.          |

Other tunables (retry delay, login wait timeout, browser flags, the composer
selectors, and the "can't message" phrases) are also defined in `config.py` and
documented inline.

An invalid value (e.g. `FBA_WAIT_REPLY=soon`) fails at startup with a clear
message rather than silently reverting to the default.

---

## Optional: local dashboard

A Streamlit control panel ([`dashboard.py`](dashboard.py)) is included for
running the automation from a browser-based UI **on your own machine**. It does
not run the automation inside Streamlit; it launches `main.py` as a background
process (so the visible Chromium window, manual login and notifications still
work) and shows live status.

```bash
streamlit run dashboard.py
```

It provides:

- **Start / Stop** buttons (Stop closes the browser and the run cleanly).
- Live **stats** (cycles, sent, replies, no-reply, skipped, errors).
- **Replies** and **History** tables, plus the **error log**.
- Editors for `data/messages.txt` and `data/pages.csv` (changes apply on the
  next start).

Notes:

- **This is a privileged control surface.** It can start and stop the runner and
  rewrite the list of URLs an authenticated browser will visit. It binds to
  `127.0.0.1` (see `.streamlit/config.toml`); set `FBA_DASHBOARD_TOKEN` to
  require a token as well if it is ever reachable beyond this machine.
- Run it locally only. It is **not** suitable for Streamlit Community Cloud or
  any headless server: there is no display for the manual Facebook login, and a
  datacenter IP will usually trigger a Facebook security checkpoint.
- You cannot run `python main.py`, `diagnose.py` and a dashboard-started runner
  at the same time — they share one browser profile and the second one to start
  is refused with a clear message rather than corrupting it.
- Closing the dashboard does not stop an active run (it keeps going in the
  background); reopen the dashboard to regain control via the tracked PID.
- Edits saved here are validated before they replace the live file, and are
  picked up at the start of the next cycle without a restart.

---

## Output files

- `logs/history.csv` — one row per processed page:
  `Timestamp, Page, Status, Reply, Execution Time`. **Every** outcome is
  recorded, including a reply whose text matches an earlier one.
- `logs/replies.csv` — every received reply, saved immediately.
- `logs/errors.log` — warnings and errors (rotating).
- `logs/stats.json` — running totals: cycles, sent, replies, no-reply, skipped,
  errors. Cumulative across restarts.
- `screenshots/*.png` — captured automatically on errors/retries, pruned to the
  newest `MAX_SCREENSHOTS`.

Both CSVs contain third-party conversation content and are pruned to
`LOG_RETENTION_DAYS` (90 by default) at startup. Set it to `0` to keep
everything, but be deliberate about it — these are your clients' messages.

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite needs no browser and no network: the Playwright-facing collaborators
are faked, so it covers parsing, URL validation, rotation, health transitions,
reply detection, log writing and the send/observe boundary. Run it before every
dependency bump — a Playwright upgrade also swaps the bundled Chromium, which is
the most likely cause of a silent selector break.

---

## Troubleshooting

**The browser asks me to log in every time.**
The session is not being saved or has expired. Make sure the `session/` folder
is writable, complete the login fully (including 2FA), and avoid logging out
inside the automated window. Delete `session/` to start clean.

**`playwright` / browser executable errors.**
Run `python -m playwright install chromium`. If you upgraded Playwright, run it
again.

**No reply is ever detected even though the page replied.**
Reply detection reads the active thread inside `[role="main"]` and treats
left-aligned messages as incoming replies (see `monitor.py`). If Messenger
changes its composer markup, update `COMPOSER_SELECTORS` in `config.py` (the
composer defines the column centre used to tell incoming from outgoing).
Increase `WAIT_REPLY` to give the page longer to respond. Note that image- or
sticker-only replies (no text) are not detected.

**`errors.log` says "Reply reader rejected this thread".**
The reader validates its own assumptions before trusting the geometry, and it
refused this read rather than guessing. The reason is in the message:

- *composer not found* / *composer is N px wide* — the window is too narrow or
  the composer markup changed. Maximise the window; if that doesn't help, update
  `COMPOSER_SELECTORS`.
- *found N candidate text nodes* — Messenger's markup changed enough that the
  filter is matching page chrome. Run `python diagnose.py "<page name>"` to see
  exactly what the reader sees.

While a thread is rejected, no reply will be detected for it — this warning
means detection is effectively off until it's addressed.

**A page is always skipped.**
The conversation shows a "can't message" state, or the composer can't be found.
Verify the `MessengerURL` is correct and that you can message that page manually.

**Messages don't send / composer not found.**
Confirm you're logged in, the URL opens a real conversation, and that the page
accepts messages. Try increasing `TIMEOUT`.

**Desktop notifications or sound don't appear.**
Both are best-effort and never stop the automation. On Windows, sound uses the
built-in `winsound`. Desktop toasts use `plyer`; ensure it installed correctly
(`pip install -r requirements.txt`).

**It stops when my Wi-Fi drops.**
It shouldn't — it detects the outage, waits, and resumes automatically once the
connection returns.

**The dashboard prints `AttributeError: 'Server' object has no attribute 'servers'`.**
This is harmless. It only appears when you press **Ctrl+C while Streamlit is still
starting up** — it's uvicorn's noisy shutdown, not a real error. Startup takes a
few seconds and prints nothing until ready, so wait for the `You can now view your
Streamlit app` line and the `Local URL` before using it. Pressing Ctrl+C *after*
it is running stops it cleanly.

---

## How it stays reliable

- **Retries**: each page is attempted up to `RETRY_COUNT` times with a delay and
  an automatic page reload between attempts.
- **Timeouts**: every navigation and element wait is bounded by `TIMEOUT`.
- **Browser restart**: if Chromium crashes, the loop relaunches it and continues.
- **Connectivity**: the loop pauses while offline and resumes when back online.
- **Isolation**: an error on one page never aborts the others or the loop; it is
  logged, screenshotted, and the run continues.
