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

---

## Features

- Manual first-time login, then a fully reusable saved session.
- Persistent Chromium context (cookies + storage state reused across runs).
- Reads page targets from `data/pages.csv` and per-page message pools from `data/messages.txt`.
- Each page rotates through its own list of messages, sending it a different message every cycle, waits, and detects replies from the thread.
- Per-reply notification: console output, system sound, and desktop toast.
- CSV history log, dedicated replies log, error log, and JSON run statistics.
- Screenshots captured automatically on errors and retries.
- Retry with timeout handling, automatic page reload, graceful exception handling.
- Automatic browser restart if the browser crashes.
- Internet-loss detection with automatic resume after reconnecting.
- Skips pages that can't be messaged ("Message unavailable", "You can't message
  this Page", missing composer, etc.).
- Runs forever: full pass over all pages, then sleeps 30 minutes, then repeats.

---

## Folder structure

```
facebook_automation/
├── main.py            # Entry point + orchestration loop
├── config.py          # All configuration constants and paths
├── login.py           # Browser launch + first-time login + session persistence
├── messenger.py       # Open conversation, detect blockers, send message
├── monitor.py         # Read conversation and detect replies
├── notifier.py        # Sound + desktop notifications
├── logger.py          # Logging setup + history/replies CSV writers
├── utils.py           # Data loading, connectivity, screenshots, retry, stats
├── dashboard.py       # Optional local Streamlit control panel
├── requirements.txt
├── README.md
│
├── session/           # Saved session (storage_state.json + user_data/)
├── logs/              # history.csv, replies.csv, errors.log, stats.json
├── screenshots/       # Error/retry screenshots (timestamped)
└── data/
    ├── pages.csv      # Columns: PageName, MessengerURL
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

---

## First-time login (how it works)

On the **first run** there is no saved session, so the program:

1. Opens a visible Chromium window.
2. Navigates to the Facebook login page.
3. Waits (up to 5 minutes) while **you log in manually** in that window —
   including any two-factor or security checkpoint steps.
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

All settings live in [`config.py`](config.py). The key ones:

| Setting          | Default | Meaning                                            |
|------------------|---------|----------------------------------------------------|
| `SEND_INTERVAL`  | `1800`  | Seconds to sleep after each full pass over pages.  |
| `WAIT_REPLY`     | `60`    | Seconds to wait for a reply after sending.         |
| `HEADLESS`       | `False` | Keep the browser visible (`True` to hide it).      |
| `RETRY_COUNT`    | `3`     | Attempts before giving up on a page.               |
| `TIMEOUT`        | `30000` | Default Playwright timeout, in milliseconds.       |

Other tunables (retry delay, login wait timeout, browser flags, the composer
selectors, and the "can't message" phrases) are also defined in `config.py` and
documented inline.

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

- Run it locally only. It is **not** suitable for Streamlit Community Cloud or
  any headless server: there is no display for the manual Facebook login, and a
  datacenter IP will usually trigger a Facebook security checkpoint.
- Don't run `python main.py` and the dashboard at the same time — both use the
  same browser profile. Use one or the other.
- Closing the dashboard does not stop an active run (it keeps going in the
  background); reopen the dashboard to regain control via the tracked PID.

---

## Output files

- `logs/history.csv` — one row per processed page:
  `Timestamp, Page, Status, Reply, Execution Time`. Identical
  `(Page, Reply)` rows are de-duplicated.
- `logs/replies.csv` — every received reply, saved immediately.
- `logs/errors.log` — warnings and errors (rotating).
- `logs/stats.json` — running totals: cycles, sent, replies, no-reply, skipped,
  errors.
- `screenshots/*.png` — captured automatically on errors/retries.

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
