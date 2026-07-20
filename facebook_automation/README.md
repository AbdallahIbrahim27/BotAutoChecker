# BotChecker — Facebook Messenger Chatbot Monitoring

**Automated uptime monitoring for Facebook Page chatbots, driven through the real Messenger web UI.**

---

## Overview

BotChecker answers one question, continuously and unattended:

> **Are my clients' Facebook Page chatbots still replying?**

A Page chatbot can stop answering for reasons that produce no error anywhere you would look: a Meta policy change, an expired integration token, a broken automation flow, a rate limit, a page permission change. Nothing crashes. No alert fires. The bot simply goes quiet, and nobody notices until a customer complains — often days later.

BotChecker detects that by behaving like a customer. On a fixed cycle it opens each monitored conversation in a real Chromium browser, sends a plausible question from that page's own question pool, waits for an answer, and records what happened. When a page stops answering for two consecutive cycles it raises a desktop alert; when it starts answering again it raises another.

Everything is measured through the **public Messenger web interface using your own logged-in Facebook account**. There is no Graph API integration, no app review, no page access token, and no cooperation required from the page owner. The trade-off is that this drives a browser UI that Meta changes without notice — a constraint the whole design is shaped around (see [How It Stays Reliable](#how-it-stays-reliable)).

> **Responsible use.** This tool automates *your own* account. Automating Facebook may conflict with Meta's Terms of Service and can lead to rate-limiting or account restrictions. Use it only on accounts you own, for messages you are authorized to send, and keep volumes low and human-like.

> **⚠ `session/` contains live credentials.** `session/user_data/` and `session/storage_state.json` hold your Facebook authentication cookies and Chromium's password store. Anyone with a copy can sign in as you **without your password and without triggering 2FA**. Never commit, zip, copy or share that folder — see [File Storage](#file-storage).

### Why it exists

An agency or in-house team running chatbots across many client pages has no vendor-provided uptime signal. Meta reports whether *your integration* is healthy, not whether *the customer-facing conversation* still works. BotChecker measures the thing customers actually experience: send a message, get a reply.

### Who it is for

| User | What they do with it |
|---|---|
| **Agency operator** | Runs it on a workstation, watches the dashboard, gets alerted when a client's bot dies |
| **QA / support engineer** | Reviews reply history and response times to confirm or refute a reported outage |
| **Developer** | Extends the target list, tunes intervals, adds message pools |

---

## Features

**Monitoring**

- Perpetual cycle over every configured page, with a configurable sleep between passes
- Per-page message rotation — each page steps through its own pool, so no page receives the same question twice in a row
- Reply detection by **DOM geometry**, not text matching: works in any language, resilient to Facebook's changing CSS class names
- Baseline snapshot before sending, so a page's automated greeting is never counted as a reply
- Response-time measurement from send to reply detection
- Polled waiting — returns the moment a reply lands instead of always burning the full wait window

**Reliability**

- Automatic browser restart on crash
- Loop pauses while the internet connection is down and resumes automatically
- Exponential backoff with a ceiling on repeated failures
- Circuit breaker: halts and alerts after N consecutive failed cycles instead of grinding forever
- Retry boundary drawn so a message is **never sent twice** — only the open-and-send step retries
- Kernel advisory lock on the browser profile, so two processes can never corrupt it
- Config files re-read every cycle: edits apply without a restart, and an invalid edit is rejected while the previous good config stays live

**Alerting**

- Desktop notification + sound on every received reply
- **Transition-based** alerts — one alert when a page goes down, one when it recovers, not one per cycle
- Alert when the run itself halts after repeated failures

**Dashboard** (`streamlit run dashboard.py`)

- Seven screens: Dashboard, Send Messages, Received Replies, Pages, Analytics, Settings, Logs
- Eight headline KPI cards, ten Plotly charts, per-page analytics cards with health indicators
- Start / stop the automation as a supervised background process
- Live activity feed, searchable and paginated tables
- In-browser editors for the target list and message pools, both validated before they overwrite the live file
- Light and dark theme
- Four archived destructive actions (clear history, clear replies, clear analytics cache, clear everything)
- Optional token gate for the control surface

**Safety**

- Target URLs constrained to an https Facebook/Messenger host allowlist before an authenticated browser is pointed at them
- Atomic file writes throughout — no torn state files
- Screenshot and log retention limits, so unattended failure cannot fill the disk
- `scripts/package.py` builds a distributable from an allowlist that cannot include session credentials

**Testing**

- 195 tests, no browser or network required, running in ~23 seconds

---

## Screenshots

> **Note:** these images are not yet in the repository. Capture them from a running dashboard and save them to `docs/screenshots/`. The paths below are the expected filenames.

### Dashboard — overview

![Dashboard overview](docs/screenshots/dashboard.png)

*Eight KPI cards, daily activity chart, outcome donut, per-page bars, gauge, page-health table and the live activity feed.*

### Analytics

![Analytics](docs/screenshots/analytics.png)

*Time series, weekday × hour heatmap, success gauge and per-page comparison charts.*

### Pages — per-page monitoring

![Pages](docs/screenshots/pages.png)

*Per-page analytics cards with health indicator and reply-rate bar, plus the target-list editor.*

### Received Replies

![Replies](docs/screenshots/replies.png)

*Response-time distribution, top responders, and the searchable reply log.*

### Settings — configuration and danger zone

![Settings](docs/screenshots/settings.png)

*Effective configuration table with the environment variable for each setting, and the four archived destructive actions.*

### Dark theme

![Dark mode](docs/screenshots/dark-mode.png)

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Technologies Used](#technologies-used)
- [Requirements](#requirements)
- [Installation](#installation)
- [Environment Variables](#environment-variables)
- [Running the Project](#running-the-project)
- [Configuration](#configuration)
  - [Monitoring Instagram](#monitoring-instagram)
- [How It Works](#how-it-works)
- [User Guide](#user-guide)
- [Dashboard Guide](#dashboard-guide)
- [Analytics](#analytics)
- [Data Flow](#data-flow)
- [API Documentation](#api-documentation)
- [Internal Modules](#internal-modules)
- [Error Handling](#error-handling)
- [Logging](#logging)
- [Database](#database)
- [File Storage](#file-storage)
- [Background Jobs](#background-jobs)
- [Security](#security)
- [Performance](#performance)
- [Testing](#testing)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [How It Stays Reliable](#how-it-stays-reliable)
- [Future Improvements](#future-improvements)
- [Contributing](#contributing)
- [License](#license)

---

## Architecture

### High-level

Two processes, sharing nothing but files on disk.

```mermaid
graph TB
    subgraph Runner["Runner process — main.py"]
        Loop["Application loop<br/>cycle → sleep → cycle"]
        PW["Playwright<br/>persistent Chromium"]
        Loop --> PW
    end

    subgraph Dash["Dashboard process — streamlit run dashboard.py"]
        UI["7 views · 10 charts"]
        Svc["service.py<br/>process control + data access"]
        UI --> Svc
    end

    subgraph Disk["Filesystem — the only integration point"]
        Data["data/<br/>pages.csv · messages.txt"]
        Logs["logs/<br/>history.csv · replies.csv<br/>stats.json · errors.log"]
        Sess["session/<br/>Chromium profile + cookies"]
    end

    subgraph Ext["External"]
        FB["Facebook / Messenger<br/>web UI"]
        OS["Desktop notifications<br/>plyer + winsound"]
    end

    Data -->|read each cycle| Loop
    Loop -->|append| Logs
    PW <-->|HTTPS| FB
    PW <--> Sess
    Loop --> OS

    Logs -->|read, mtime-cached| Svc
    Svc -->|validated write| Data
    Svc -.->|spawn / signal| Runner

    style Runner fill:#eef2ff,stroke:#4f46e5
    style Dash fill:#ecfdf5,stroke:#059669
    style Disk fill:#f8fafc,stroke:#64748b
    style Ext fill:#fff1f2,stroke:#e11d48
```

**The central design decision:** the automation does **not** run inside Streamlit. Streamlit re-executes its whole script on every user interaction, so an infinite `asyncio` loop would block the UI permanently. Instead the dashboard spawns `main.py` as a tracked subprocess and observes it exclusively through the files it writes. This keeps the visible Chromium window, the interactive login and the desktop notifications working identically whether you started the runner from a terminal or from the dashboard's Start button.

### Layers

```mermaid
graph LR
    subgraph L1["Orchestration"]
        main["main.py<br/>Application"]
    end
    subgraph L2["Domain"]
        rot["rotation.py"]
        hp["health.py"]
    end
    subgraph L3["Browser adapters"]
        login["login.py"]
        msg["messenger.py"]
        mon["monitor.py"]
    end
    subgraph L4["Infrastructure"]
        cfg["config.py"]
        util["utils.py"]
        lg["logger.py"]
        notif["notifier.py"]
    end
    subgraph L5["Presentation"]
        svc["service.py"]
        an["ui/analytics.py"]
        views["ui/views/*"]
        comp["ui/components/*"]
        thm["ui/theme.py"]
    end

    main --> rot & hp & login & msg & mon
    main --> util & lg & notif
    L2 & L3 & L4 --> cfg
    views --> comp --> thm
    views --> an
    views --> svc
    svc --> util & lg & cfg
```

**Dependency rules, enforced by convention and by the tests:**

1. `ui/` never imports the runner's orchestration. `service.py` never imports `ui/`. The dependency runs one way.
2. `ui/analytics.py` imports no Streamlit and no Plotly — it is pure `pandas` over DataFrames, which is why it can be unit-tested exhaustively without a browser.
3. `rotation.py` and `health.py` perform no I/O at all.
4. Everything reads its constants from `config.py`; no module hard-codes a path, a timeout or a colour.

### Component responsibilities

| Component | Owns | Does **not** own |
|---|---|---|
| `main.Application` | Sequencing, browser lifecycle, retry boundary | How to click, how to read, what to send |
| `messenger.MessengerClient` | Opening a conversation, detecting blocks, sending | Deciding *what* to send, reading replies |
| `platforms.Platform` | Everything that differs between chat products | Any behaviour |
| `monitor.ReplyMonitor` | Reading the thread, classifying bubbles, detecting new incoming | Sending, persistence |
| `login.SessionManager` | Launching Chromium, first-time login, session persistence | Anything about conversations |
| `login.ProfileLock` | Mutual exclusion over the Chromium profile | Everything else |
| `rotation.MessageRotation` | Which message each page gets next | Reading the file |
| `health.PageHealth` | Silence streaks and up/down transitions | Notifying |
| `notifier.Notifier` | Sound and desktop toast | Deciding when to alert |
| `logger.HistoryLogger` / `RepliesLogger` | Append-only CSV writes, retention | Interpretation |
| `service` | Process control, data access, validated writes, destructive actions | Rendering |
| `ui.analytics` | All derivation and aggregation | Rendering, I/O |
| `ui.views.*` | Layout of one screen | Deriving numbers |

### Sequence — one page, one cycle

```mermaid
sequenceDiagram
    participant App as Application
    participant Rot as MessageRotation
    participant Msgr as MessengerClient
    participant Mon as ReplyMonitor
    participant FB as Messenger UI
    participant Log as Loggers
    participant Health as PageHealth
    participant Not as Notifier

    App->>App: wait_for_connection()
    App->>Rot: next_message("MSA Page")
    Rot-->>App: "What are the tuition fees?"

    rect rgb(238, 242, 255)
    Note over App,FB: Retryable — up to RETRY_COUNT attempts
    App->>Msgr: open_conversation(url)
    Msgr->>FB: goto + wait for composer
    App->>Msgr: detect_block()
    Msgr-->>App: None
    App->>Mon: incoming_snapshot()
    Mon->>FB: evaluate(READ_BUBBLES_JS)
    Mon-->>App: baseline = ["Hi! How can I help?"]
    App->>Msgr: send_message(text)
    Msgr->>FB: insert_text + Enter
    end

    Note over App: ── message is out. Nothing below ever retries ──

    App->>Log: stats.sent += 1

    loop every REPLY_POLL_INTERVAL, up to WAIT_REPLY
        App->>Mon: detect_reply(baseline)
        Mon->>FB: evaluate(READ_BUBBLES_JS)
        Mon-->>App: reply or None
    end

    alt Reply detected
        App->>Log: replies.save() + history.log("Reply")
        App->>Health: record_reply()
        Health-->>App: RECOVERED or None
        App->>Not: notify_reply()
    else No reply within window
        App->>Log: history.log("No reply")
        App->>Health: record_no_reply()
        Health-->>App: WENT_DOWN or None
        opt WENT_DOWN
            App->>Not: notify_alert("Page stopped responding")
        end
    end
```

The horizontal rule in the middle is the most important line in the codebase. See [The retry boundary](#the-retry-boundary).

### Data flow

```mermaid
flowchart LR
    A["pages.csv<br/>PageName, MessengerURL"] --> B["utils.read_pages<br/>validate host allowlist"]
    C["messages.txt<br/>sections"] --> D["utils.read_message_pools"]
    B --> E["Application"]
    D --> F["MessageRotation"] --> E
    E --> G["Chromium"] --> H["Messenger thread DOM"]
    H --> I["ReplyMonitor<br/>geometry classification"]
    I --> E
    E --> J["history.csv"]
    E --> K["replies.csv"]
    E --> L["stats.json"]
    E --> M["errors.log"]

    J --> N["analytics.prepare_history"]
    K --> O["analytics.prepare_replies"]
    N --> P["totals · page_stats · daily_activity<br/>hourly_matrix · activity_feed"]
    O --> P
    L --> Q["service.load_stats"]
    P --> R["DashboardData snapshot"]
    Q --> R
    R --> S["7 views · 10 charts · tables"]
```

---

## Project Structure

```
facebook_automation/
├── main.py                  # ENTRY POINT — the perpetual automation loop
├── dashboard.py             # ENTRY POINT — Streamlit control panel (routing only)
├── diagnose.py              # ENTRY POINT — read-only reply-detection diagnostic
│
├── config.py                # All settings; every value overridable via FBA_* env var
├── utils.py                 # Data loading, retry, screenshots, stats, atomic writes
├── logger.py                # Application logger + the two append-only CSV writers
├── notifier.py              # Sound and desktop notifications
│
├── login.py                 # SessionManager (browser + login) and ProfileLock
├── messenger.py             # Open a conversation, detect blocks, send a message
├── monitor.py               # Reply detection — the in-page JavaScript reader
│
├── rotation.py              # Per-page message rotation (pure logic)
├── health.py                # Per-page silence tracking and alert transitions
│
├── service.py               # Dashboard back end: process control, data access,
│                            #   validated writes, destructive maintenance
│
├── ui/                      # Presentation layer (dashboard only)
│   ├── theme.py             #   Design tokens + all global CSS
│   ├── analytics.py         #   Pure derivation — no Streamlit, no Plotly
│   ├── components/          #   Reusable render helpers
│   │   ├── cards.py         #     KPI cards, page cards, surfaces, empty states
│   │   ├── charts.py        #     All 10 Plotly figures
│   │   ├── tables.py        #     Search / filter / paginate / render
│   │   ├── badges.py        #     Every status badge in the product
│   │   ├── header.py        #     Title, status, global controls
│   │   ├── sidebar.py       #     Navigation
│   │   ├── dialogs.py       #     Two-step destructive confirmation
│   │   └── activity.py      #     Live activity feed
│   └── views/               #   One module per navigable screen
│       ├── context.py       #     DashboardData — the per-run snapshot
│       ├── overview.py      #     "Dashboard"
│       ├── messages.py      #     "Send Messages"
│       ├── replies.py       #     "Received Replies"
│       ├── pages_view.py    #     "Pages"
│       ├── analytics_view.py#     "Analytics"
│       ├── settings.py      #     "Settings"
│       └── logs.py          #     "Logs"
│
├── data/                    # INPUT — you edit these
│   ├── pages.csv            #   Your monitored pages (gitignored)
│   ├── pages.example.csv    #   Template (tracked)
│   └── messages.txt         #   Per-page question pools
│
├── logs/                    # OUTPUT — written by the runner (gitignored)
│   ├── history.csv          #   One row per processed page
│   ├── replies.csv          #   One row per received reply
│   ├── stats.json           #   Cumulative counters
│   ├── errors.log           #   Rotating warning/error log
│   ├── .runner.pid          #   Tracked runner identity (JSON)
│   └── archive/             #   Timestamped copies made before any "clear"
│
├── screenshots/             # OUTPUT — retry and error captures (gitignored)
├── session/                 # ⚠ CREDENTIALS — Chromium profile + cookies (gitignored)
│
├── scripts/
│   └── package.py           # Build a distributable that cannot contain secrets
│
├── tests/                   # 195 tests, no browser or network needed
├── pyproject.toml           # Project metadata + pytest/ruff config
├── requirements.txt         # Pinned runtime dependencies
├── requirements-dev.txt     # Test dependencies
└── .streamlit/config.toml   # Dashboard bound to 127.0.0.1, telemetry off
```

### Directory responsibilities

| Directory | Responsibility | Tracked in git? |
|---|---|---|
| `ui/components/` | Render helpers. Own one visual concern each. Never read the filesystem, never manage process state — they receive already-derived data. | Yes |
| `ui/views/` | One module per screen. Each takes a `DashboardData` snapshot and lays it out. Views never load files. | Yes |
| `data/` | Operator input. `pages.csv` is your live target list; `messages.txt` your question pools. | Only `pages.example.csv` |
| `logs/` | Everything the runner produces. Treat as the system of record. | No |
| `session/` | **Live Facebook authentication cookies and Chromium's saved-password store.** Never copy, zip, commit or share. | No |
| `screenshots/` | Diagnostic captures on retry and failure. Bounded to the newest `MAX_SCREENSHOTS`. | No |
| `tests/` | Full suite. Every test that touches the filesystem redirects `config` paths into `tmp_path`. | Yes |
| `scripts/` | Operational tooling. | Yes |

> **Why `ui/` and not top-level `components/` + `utils/`?** A top-level `utils/` package would shadow the existing `utils.py` module that every part of the application imports by bare name, breaking the app at import time. The namespace is deliberate.

---

## Technologies Used

| Technology | Purpose | Version |
|---|---|---|
| **Python** | Runtime | ≥ 3.10 (developed on 3.10.0) |
| **Playwright** | Browser automation; bundles its own Chromium | 1.60.0 |
| **Chromium** | The actual browser driven | Bundled with Playwright |
| **Streamlit** | Dashboard framework | 1.58.0 |
| **pandas** | Log parsing and all analytics aggregation | 2.3.3 |
| **Plotly** | All 10 dashboard charts (`graph_objects`) | 6.9.0 |
| **streamlit-option-menu** | Sidebar navigation with a genuinely highlighted active item | 0.4.0 |
| **psutil** | Process identity, uptime, and safe process-tree termination | 7.2.2 |
| **plyer** | Cross-platform desktop notifications | 2.1.0 |
| **winsound** | Notification sound on Windows | Python stdlib |
| **pytest** | Test runner | 8.4.2 |
| **pytest-asyncio** | Async test support (`asyncio_mode = "auto"`) | 1.2.0 |
| **ruff** | Linting config (line length 100, target py310) | Configured, not pinned |

### Why dependencies are pinned exactly

This project drives a third-party web UI whose markup changes without notice, and a Playwright upgrade also swaps the bundled Chromium build. With `>=` ranges, a fresh install months from now resolves to different code *and* a different browser — so a selector break could not be told apart from a dependency change. Bump deliberately, then re-run `python -m playwright install chromium` and `pytest`.

### Why only two dashboard component libraries

Each additional component pack (MUI via `streamlit-elements`, shadcn, AG Grid) brings its own design language and renders in its own iframe, which cannot inherit the page's CSS custom properties. Mixing several produces a page that reads as assembled rather than designed. Cards, badges, tables and dialogs are built from the shared tokens in `ui/theme.py` instead. The two exceptions earn their place: Plotly because charting from scratch is not reasonable, and `streamlit-option-menu` because a highlighted active nav item is the one thing Streamlit's own widgets cannot express.

---

## Requirements

### Runtime

| Requirement | Detail |
|---|---|
| **Python** | 3.10 or newer |
| **Operating system** | Windows, macOS or Linux. Developed and run primarily on Windows 11. See platform notes below. |
| **Display** | Required by default (`HEADLESS=False`) and mandatory for the first login |
| **Disk** | ~500 MB for the Chromium build, plus the browser profile and logs |
| **Network** | Outbound HTTPS to `facebook.com` / `messenger.com` |

### Accounts

- **A Facebook account** with access to the conversations you intend to monitor. You log in once, manually, in a real browser window.
- **No Facebook Developer app, page access token, or Graph API permission is needed.**

### Platform notes

| Concern | Windows | macOS / Linux |
|---|---|---|
| Profile lock | `msvcrt.locking` | `fcntl.flock` |
| Notification sound | `winsound.MessageBeep` | ASCII bell (`\a`) |
| Graceful stop signal | `CTRL_BREAK_EVENT` | `SIGINT` |
| Desktop toast | `plyer` | `plyer` (needs a notification daemon) |

Everything else is cross-platform. All platform branches are in `login.ProfileLock`, `notifier.Notifier._play_sound`, and `service.stop_runner`.

---

## Installation

### 1. Get the code

```bash
git clone <repository-url>
cd BotChecker/facebook_automation
```

### 2. Create and activate a virtual environment

```bash
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
# Runtime only
pip install -r requirements.txt

# Runtime + tests (recommended for development)
pip install -r requirements.txt -r requirements-dev.txt
```

### 4. Install the Chromium build Playwright drives

```bash
python -m playwright install chromium
```

This is a separate step from `pip install` and downloads roughly 150 MB. **Skipping it is the single most common installation failure.**

### 5. Create your target list

```bash
# Windows PowerShell
Copy-Item data\pages.example.csv data\pages.csv

# macOS / Linux
cp data/pages.example.csv data/pages.csv
```

Then edit `data/pages.csv` — see [Configure your targets](#1-configure-your-targets).

### 6. Verify the installation

```bash
python -m pytest tests/ -q
```

Expected: `195 passed`. This exercises no browser and no network, so it passing confirms the Python side is sound even before you have logged in.

---

## Environment Variables

Every setting in `config.py` is overridable with an `FBA_`-prefixed environment variable. **Nothing is required** — every variable has a working default. An invalid value raises at import with a clear message rather than silently reverting.

### Core behaviour

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_SEND_INTERVAL` | No | `3600` | Seconds to sleep **after** each full pass over all pages | `1800` |
| `FBA_WAIT_REPLY` | No | `60` | Maximum seconds to wait for a reply per page (polled, so it returns early) | `90` |
| `FBA_HEADLESS` | No | `false` | Run Chromium without a visible window. Cannot be used for first login. | `true` |
| `FBA_RETRY_COUNT` | No | `3` | Attempts for the open-and-send step before giving up on a page | `5` |
| `FBA_TIMEOUT` | No | `30000` | Default Playwright timeout, milliseconds | `45000` |

### Secondary timing

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_RETRY_DELAY` | No | `5` | Seconds between retry attempts | `10` |
| `FBA_NAV_TIMEOUT` | No | = `TIMEOUT` | Navigation timeout, milliseconds | `60000` |
| `FBA_READY_TIMEOUT` | No | `15000` | Max milliseconds to wait for the chat UI to render | `20000` |
| `FBA_LOGIN_WAIT_TIMEOUT` | No | `600` | Seconds the manual-login window stays open | `900` |
| `FBA_RESTART_DELAY` | No | `5` | Base delay before a browser restart; also the backoff base | `10` |
| `FBA_NETWORK_RETRY_DELAY` | No | `10` | Seconds between connectivity probes while offline | `30` |
| `FBA_REPLY_POLL_INTERVAL` | No | `3` | Seconds between thread re-reads while waiting for a reply | `2` |

### Failure handling

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_MAX_CONSECUTIVE_FAILURES` | No | `10` | Failed cycles before the circuit breaker halts the run and alerts | `5` |
| `FBA_MAX_BACKOFF_DELAY` | No | `300` | Ceiling on exponential backoff, seconds | `600` |
| `FBA_NO_REPLY_ALERT_THRESHOLD` | No | `2` | Consecutive silent cycles before a page is reported down | `3` |

### Retention

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_MAX_SCREENSHOTS` | No | `200` | Newest screenshots kept; older ones deleted on every write | `50` |
| `FBA_LOG_RETENTION_DAYS` | No | `90` | Age at which history and reply rows are pruned. `0` disables pruning. | `30` |

### Paths

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_SESSION_DIR` | No | `./session` | **Where credentials live.** Move it outside the source tree so no directory-level operation can sweep it up. | `~/.botchecker/session` |
| `FBA_LOGS_DIR` | No | `./logs` | Log output directory | `/var/log/botchecker` |
| `FBA_SCREENSHOTS_DIR` | No | `./screenshots` | Screenshot output directory | `/tmp/shots` |
| `FBA_DATA_DIR` | No | `./data` | Input directory (`pages.csv`, `messages.txt`) | `/etc/botchecker` |

### Browser and reader tuning

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_USER_AGENT` | No | A Chrome 124 desktop UA | Advertised user agent | *(a UA string)* |
| `FBA_MIN_COMPOSER_WIDTH` | No | `200` | Minimum plausible composer width in px. Below this the geometry is untrustworthy and reply detection is refused. | `150` |
| `FBA_MAX_PLAUSIBLE_BUBBLES` | No | `300` | Upper bound on candidate text nodes. Exceeding it means the markup changed, and the read is discarded. | `500` |

### Dashboard

| Variable | Required | Default | Description | Example |
|---|---|---|---|---|
| `FBA_DASHBOARD_TOKEN` | No | *(unset)* | When set, the dashboard demands this token before rendering anything. Compared with `hmac.compare_digest`. **Set this if you ever expose the port.** | *(a long random string)* |

### Setting them

```bash
# Windows PowerShell — for this session
$env:FBA_SEND_INTERVAL = "1800"
$env:FBA_HEADLESS = "true"
python main.py

# macOS / Linux — for one command
FBA_SEND_INTERVAL=1800 FBA_HEADLESS=true python main.py
```

Booleans accept `1/true/yes/on` and `0/false/no/off`, case-insensitively.

> **On secrets:** there is no `.env` loader in this project — nothing reads a `.env` file. Set variables in your shell, your service manager unit, or your scheduled-task definition. `FBA_DASHBOARD_TOKEN` is the only genuinely secret value, and keeping it out of any tracked file is precisely why config is environment-driven.

---

## Running the Project

### Normal operation (recommended: dashboard)

```bash
streamlit run dashboard.py
```

Opens on `http://127.0.0.1:8501`. Press **▶ Start** in the header to launch the runner. The dashboard supervises it as a background process and shows live status.

### Headless operation (terminal only)

```bash
python main.py
```

Runs the loop in the foreground. `Ctrl+C` stops it cleanly — statistics are saved and the browser is closed on the way out.

### Both together

This is the intended arrangement: start the runner from the dashboard, leave the dashboard open to watch it. Do **not** run `python main.py` in a terminal *and* press Start in the dashboard — the second one will be refused by the profile lock with a clear message. That refusal is a feature; two processes sharing one Chromium profile corrupts it and forces a full re-login through 2FA.

### Diagnostic mode

```bash
# Stop the automation first — they share the browser profile.
python diagnose.py                  # every page in pages.csv
python diagnose.py "Dar El"         # only pages whose name contains this
```

Read-only. **Sends nothing.** Opens each conversation and dumps exactly what the reply reader sees: the composer's position and width, every text element in `[role="main"]` with its x-coordinate, whether it sits inside a conversation link (the sidebar), and which nodes the production reader would classify as incoming. This is the tool to reach for when reply detection is behaving oddly — it shares its traversal JavaScript with `monitor.py`, so it cannot drift and describe logic no longer in use.

### Debug mode

There is no separate debug flag. To increase visibility:

```bash
# Watch the browser work (this is already the default)
FBA_HEADLESS=false python main.py

# Shorten the cycle so you see several passes quickly
FBA_SEND_INTERVAL=60 FBA_WAIT_REPLY=20 python main.py
```

```powershell
# Watch the log live — PowerShell
Get-Content logs\errors.log -Wait -Tail 50
```

```bash
# Watch the log live — macOS / Linux
tail -f logs/errors.log
```

To raise the logger's own verbosity, change `logger.setLevel(logging.INFO)` to `logging.DEBUG` in `logger.get_logger`. Note the file handler is fixed at `WARNING` and above; `INFO` and `DEBUG` go to the console only.

### Testing mode

```bash
python -m pytest tests/ -q            # all 195, quiet
python -m pytest tests/ -v            # verbose
python -m pytest tests/test_retry.py  # one file
python -m pytest -k "duplicate"       # by name
```

No browser, no network, no writes outside `tmp_path`.

### Production

See [Deployment](#deployment). Short version: this is a supervised desktop application, not a server. Run it under a user session with a display, or accept the constraints of headless mode after logging in once with a display.

---

## Configuration

### 1. Configure your targets

`data/pages.csv` — two columns, header required:

```csv
PageName,MessengerURL
MSA Page,https://www.facebook.com/messages/t/307972039232881
B.well Clinics Page,https://www.facebook.com/messages/t/983690884830563
Not Yet Configured,
```

| Column | Rules |
|---|---|
| `PageName` | Free text. Used as the log key, the analytics key, and to match a `[section]` in `messages.txt` (case-insensitively). |
| `MessengerURL` | Must be `https` on one of: `facebook.com`, `www.facebook.com`, `m.facebook.com`, `messenger.com`, `www.messenger.com`. Anything else is **refused with an error and the row is skipped**. |

A row with a blank URL is kept but not monitored — it still appears in the dashboard as "Not configured", which is deliberate: a row you meant to activate stays visible instead of vanishing.

**To find a conversation URL:** open the conversation in Messenger on the web and copy the address bar. It looks like `https://www.messenger.com/t/1234567890` or `https://www.facebook.com/messages/t/1234567890`.

Column matching is case- and whitespace-insensitive, and a UTF-8 BOM (which Excel writes) is handled.

### 2. Configure your messages

`data/messages.txt` — one message per line, organised into sections:

```txt
# Comments and blank lines are ignored.

[default]
Hello, tell me about your services
What are your prices and packages?
عايز أعرف الخدمات اللي بتقدموها والأسعار

[MSA Page]
What are the tuition fees for the Pharmacy faculty?
عايز أعرف تفاصيل كلية الهندسة والتخصصات المتاحة
Do you offer postgraduate or master's programs?
How can I apply for the 2026/2027 academic year?
```

**Rules:**

- `[Page Name]` opens a section. It must match `PageName` in `pages.csv`, case-insensitively.
- Lines under `[default]` — and any lines before the first section header — form the fallback pool used by any page without its own section.
- Each page rotates through **its own** pool independently. With ≥ 2 messages, a page never receives the same question two cycles in a row.
- Startup **fails fast** if any page resolves to no pool at all, with a message naming the pages.
- A single-message pool logs a warning: it will repeat every cycle, which makes an unresponsive bot harder to distinguish from a bot correctly ignoring a duplicate.
- Unicode is fully supported — the reply reader classifies by geometry, not by language.

### Monitoring Instagram

Instagram DMs are monitored exactly like Messenger conversations — same cycle, same browser, same dashboard, same alerting. **The platform is inferred from the URL host**, so there is no `Platform` column to keep in sync and no migration for an existing `pages.csv`:

```csv
PageName,MessengerURL
MSA Page,https://www.facebook.com/messages/t/307972039232881
MSA Instagram,https://www.instagram.com/direct/t/17845112233445566
B.well Clinics Page,https://www.facebook.com/messages/t/983690884830563
```

> Inferring rather than declaring is deliberate: a `Platform` column would be a second source of truth that can disagree with the URL, and the disagreement would only surface as a confusing mid-cycle failure.

The column may also be named `ConversationURL`, `URL` or `ThreadURL` — `MessengerURL` reads oddly next to an instagram.com address, but it is still accepted so existing files keep working untouched.

**To find a thread URL:** open the conversation at `instagram.com/direct/` and copy the address bar.

#### One-time Instagram login

Instagram is a separate account with separate cookies, so the first run with an Instagram target opens a login prompt for it — the same flow as Facebook, and only once:

```
============================================================
 INSTAGRAM LOGIN REQUIRED
============================================================
```

Only platforms actually present in `pages.csv` are ever prompted for. A Messenger-only configuration never sees this.

#### Verify the selectors once

Instagram has shipped both a `<textarea>` and a `contenteditable` composer at different times and currently varies by rollout, so the shipped selector list is researched rather than measured. Run the diagnostic once against a real thread to confirm which one matches:

```bash
# with the automation stopped — they share the browser profile
python diagnose.py --platform instagram
```

It sends nothing. It prints which composer selector matched, the composer's position and width, and every text node exactly as the reply reader classifies it:

```
MSA Instagram   [Instagram]
  composer selectors tried, in order:
    [MATCH] textarea[placeholder^="Message"]
    [  -  ] div[aria-label^="Message"][contenteditable="true"]
  composer: {'left': 412, 'right': 1180, 'width': 768, 'center': 796}
  all text in [role=main]  (link=inside a conversation link):
    cx=  520  left= 430  LINK(sidebar) | MSA Egypt
    cx=  700  left= 480               | Hi! How can I help?
```

If no selector matches, or the composer is missing, the reader **refuses the read** and logs a `WARNING` rather than inventing a reply — the same safety property that protects Messenger. Send the diagnostic output to whoever maintains `platforms.py` and prune the list to the selector that actually matched.

> **⚠ Account risk.** Instagram is materially more aggressive than Facebook about automated activity. An account used this way has a real chance of being rate-limited or restricted. Use a dedicated or burner account — not a personal one, and not one you cannot afford to lose. Raising `FBA_SEND_INTERVAL` reduces the exposure.

#### Adding a third platform

Add one `Platform` entry to `platforms.py` — hosts, auth cookie, composer selectors, block phrases, thread-link markers — and nothing else changes. If a module ever grows an `if platform.key == ...`, that is the signal the abstraction has sprung a leak.

---

### 3. Tune runtime behaviour

Defaults live in `config.py`; override with `FBA_*` variables. See [Environment Variables](#environment-variables). The **Settings** screen in the dashboard shows the effective value of every setting alongside the variable that overrides it.

### Cycle timing, precisely

```
[ page 1 ] [ page 2 ] ... [ page N ]  →  sleep SEND_INTERVAL  →  repeat
└─────────────── work ──────────────┘
```

The full cycle period is **work time + `SEND_INTERVAL`**, not `SEND_INTERVAL` alone. Per-page work is bounded by `WAIT_REPLY` but usually much less, because polling returns as soon as a reply lands. With 9 pages, a 60 s wait cap and a 3 s poll, an observed cycle takes roughly 4–5 minutes of work when most pages answer promptly.

Because the sleep does not subtract elapsed work time, cycle *starts* drift later each pass. At default settings this is negligible; if you add many pages and need a fixed clock cadence, subtract elapsed time from the sleep in `Application._loop`.

---

## How It Works

### Startup

```mermaid
sequenceDiagram
    participant U as You
    participant M as main.py
    participant Cfg as config.py
    participant Lock as ProfileLock
    participant SM as SessionManager
    participant Cr as Chromium

    U->>M: python main.py
    M->>Cfg: import (reads FBA_* env vars)
    Note over Cfg: Invalid value → raises here, before anything starts
    M->>M: read pages.csv + messages.txt
    M->>M: validate — every page resolves to a pool?
    Note over M: Missing pool → fail fast, naming the pages
    M->>M: prune logs and screenshots to retention limits
    M->>Lock: acquire()
    alt Already held
        Lock-->>M: ProfileLocked
        M->>U: "Another process is using the browser profile"
        M->>M: exit cleanly
    end
    M->>SM: launch()
    SM->>Cr: launch_persistent_context(session/user_data)
    SM->>Cr: inject stealth init script
    M->>SM: ensure_login(context)
    SM->>Cr: goto facebook.com
    alt c_user cookie present
        SM-->>M: already authenticated
    else First run or expired
        SM->>U: banner — log in manually in the open window
        loop every 2s, up to LOGIN_WAIT_TIMEOUT
            SM->>Cr: check cookies
        end
        SM->>SM: export storage_state.json
    end
    M->>M: enter the perpetual loop
```

**Configuration loading** happens exactly once, at import of `config.py`, and has no side effects beyond computing path constants. Environment variables are read through typed helpers (`_env_int`, `_env_bool`, `_env_path`) that raise on an unparseable value — a typo in `FBA_SEND_INTERVAL` fails at startup with the offending value quoted, rather than silently running at the default for a week.

**Data loading** reads both input files, validates them together, and refuses to start if any page has no messages. Per-row problems in `pages.csv` (missing URL, disallowed host) skip that row with a specific warning, because a silently ignored row means a page the operator believes is monitored is not.

**Login** is manual and one-time. Playwright's persistent context reuses `session/user_data`, so cookies, local storage and cache survive between runs; a portable `storage_state.json` snapshot is also exported. Subsequent runs detect the `c_user` cookie and never prompt.

### The main loop

```mermaid
flowchart TD
    Start([Loop start]) --> Reload["Re-read pages.csv + messages.txt"]
    Reload --> Valid{Valid?}
    Valid -->|No| Keep["Log the error, keep the previous good config"]
    Valid -->|Yes| Adopt["Carry rotation positions over"]
    Keep --> Ensure
    Adopt --> Ensure["Ensure a live browser"]
    Ensure --> Cycle["Run one cycle — every page"]
    Cycle --> OK{Succeeded?}
    OK -->|Yes| Reset["failures = 0<br/>stats.cycle_done + save"]
    Reset --> Sleep["sleep SEND_INTERVAL"] --> Reload
    OK -->|No| Inc["failures += 1"]
    Inc --> Breaker{"failures ≥ MAX_CONSECUTIVE_FAILURES?"}
    Breaker -->|Yes| Halt["Alert 'Automation halted'<br/>log CRITICAL, re-raise"] --> Down([Shutdown])
    Breaker -->|No| Dead{Browser dead?}
    Dead -->|Yes| Restart["Close context, wait backoff, relaunch"] --> Reload
    Dead -->|No| Wait["sleep backoff_delay(failures)"] --> Reload
```

**Configuration hot-reload** runs at the top of every cycle. Both input files are re-read, and rotation positions are carried over so a page does not restart at its first message after an edit. This is what lets the dashboard's editors take effect without killing the browser and forfeiting the cycle in flight. An edit that fails validation is rejected and the previous good configuration stays live — a bad edit degrades to "no change" rather than crashing an overnight run.

**Backoff** is exponential from `RESTART_DELAY`, doubling per consecutive failure, capped at `MAX_BACKOFF_DELAY`. A transient blip recovers in seconds; a persistent outage stops hammering the site — and stops generating one screenshot per attempt.

**The circuit breaker** exists because a permanently broken run (a checkpointed account, a redesigned Messenger) would otherwise retry forever. After `MAX_CONSECUTIVE_FAILURES` it alerts and stops.

### Per-page processing

Per page, per cycle:

1. **Wait for connectivity.** A TCP probe to `www.facebook.com:443`. If offline, sleep and re-probe until it returns; the transition both ways is logged.
2. **Pick the message.** `MessageRotation.next_message(page)` advances that page's own index and wraps.
3. **Open, check, snapshot, send** — the retryable step:
   - Navigate, then wait for the composer to become visible (not `networkidle` — Messenger keeps long-poll connections open and never reaches it, so waiting for it would always burn the full timeout).
   - Check the visible page text against `BLOCK_PHRASES`. A match means the conversation cannot receive a message → skip with that reason.
   - Snapshot the incoming messages **before** sending, so a page's automated greeting is never later mistaken for a reply.
   - Click the composer, clear any draft, `keyboard.insert_text` (so a multi-line message is inserted verbatim rather than submitting on the first newline), press Enter, then verify the composer emptied.
4. **Wait for a reply**, polling every `REPLY_POLL_INTERVAL` up to `WAIT_REPLY`.
5. **Record the outcome:** write to `history.csv` (and `replies.csv` on a reply), update counters, update health, notify.

### The retry boundary

This is the most consequential design decision in the codebase, so it is worth stating plainly.

Only step 3 retries. Everything after a successful send runs **exactly once**.

An earlier version wrapped the whole page operation in the retry. That meant any failure *after* the message had gone out — and a `history.csv` locked by Excel was enough — re-opened the conversation and sent the same message again, up to `RETRY_COUNT` times. Real duplicate messages to real client pages.

The fix is structural, not defensive. `_open_and_send` returns a `SendResult` and is the only thing inside the retry. `_process_page` handles everything after it, below a comment that says so. Reinforcing it, the CSV writers now catch `OSError`, log it and return `False` rather than raising, so a logging problem can never again influence whether a message gets sent.

### Reply detection

The hardest problem here, and the one with the least obvious solution.

**Why not text matching?** Messages are in English and Arabic, and pages reword their answers. Any keyword approach breaks immediately.

**Why not CSS classes?** Facebook's class names are generated and change without notice.

**The approach: geometry.** In Messenger, the page's incoming messages are left-aligned and your outgoing messages sit at or right of the column centre. That centre is defined by the message composer's bounding box. This is language-independent and survives markup churn.

```mermaid
flowchart TD
    A["Find role=main and the composer"] --> B{Composer found?}
    B -->|No| R1["REJECT: cannot orient the thread"]
    B -->|Yes| C{"width ≥ MIN_COMPOSER_WIDTH?"}
    C -->|No| R2["REJECT: geometry unreliable"]
    C -->|Yes| D["Collect every leaf-most text node with a rect"]
    D --> E["Drop nodes inside a link containing /t/ or /messages/"]
    E --> F{"count ≤ MAX_PLAUSIBLE_BUBBLES?"}
    F -->|No| R3["REJECT: markup likely changed"]
    F -->|Yes| G["centre left of composer centre − margin → incoming"]
    G --> H["De-duplicate by text+top, sort by top"]
    H --> I["Return ok:true with bubbles"]
    R1 --> W["Log WARNING, return empty → 'no reply detected'"]
    R2 --> W
    R3 --> W
```

**The sidebar filter is essential.** The left conversation list shows every chat by name *with a preview of its latest message*. Without filtering it out, MSA's tuition answer would surface as a B.well "reply". Every sidebar row is wrapped in an `<a href=".../t/<id>">` — real message bubbles in the open thread are not — so excluding text inside conversation links removes the sidebar regardless of how Facebook nests its containers.

**Rejection is a feature.** The geometry assumption is load-bearing and cannot be verified from Python, so the reader validates it in-page and **reports why a read is untrustworthy rather than guessing**. Three conditions reject a read: no composer, a composer narrower than `MIN_COMPOSER_WIDTH`, or more than `MAX_PLAUSIBLE_BUBBLES` candidate nodes. A rejected read logs a `WARNING` and detects no reply. The previous behaviour was to log whatever the heuristic produced — so a layout change would have quietly written page chrome into the reply log as if a chatbot had said it. A visible false negative beats a silent false positive.

**New replies are counted, not set-matched.** The baseline is turned into a multiset. Each incoming bubble decrements its baseline count; anything left over is new. Set membership alone treated a page repeating an earlier canned answer as "already seen" and reported no reply — but a bot answering the same question the same way on a later cycle is fresh evidence that it is alive.

### Health tracking and alerting

`health.PageHealth` tracks consecutive silence per page and returns a `Transition` **only on a state change**:

| Event | Returns | Alert raised |
|---|---|---|
| Reply, page was healthy | `None` | No |
| Reply, page was down | `RECOVERED` | "Page is responding again" |
| No reply, streak < threshold | `None` | No |
| No reply, streak **reaches** threshold | `WENT_DOWN` | "Page stopped responding" |
| No reply, already alerted | `None` | No |
| Skipped | `None` (streak **reset**) | No |

Alerting on transitions rather than events is deliberate. A page silent for six hours produces **one** alert, not one per cycle — otherwise the notification stream becomes noise and gets ignored, which is the same as having no alerting at all.

A **skip resets the streak** rather than incrementing it. A skipped page is a configuration or permission problem, not an unresponsive chatbot; counting it as silence would report "your bot is down" when the real cause is a broken link.

### Shutdown

`Ctrl+C` (or `CTRL_BREAK_EVENT` / `SIGINT` from the dashboard's Stop button) unwinds through the loop's exception handling:

1. Save final statistics to `stats.json`
2. Log the final summary, and warn about any page still unresponsive
3. Export the browser storage state — **only if a real logged-in page exists**, so a failed login attempt can never clobber a previously-good session file
4. Close the browser context
5. Release the profile lock (the OS would release it anyway on process death — that is precisely why a kernel lock was chosen over a PID file)

If the graceful signal does not take within 12 seconds, the dashboard escalates: it **re-verifies the process identity** (the signal may already have exited it and freed the PID for reuse) and only then force-terminates the tree.

---

## User Guide

### First run, end to end

**1 — Install.** Follow [Installation](#installation). Do not skip `python -m playwright install chromium`.

**2 — Add your pages.** Copy `data/pages.example.csv` to `data/pages.csv` and replace the rows with your own. Get each URL by opening the conversation in Messenger on the web and copying the address bar.

**3 — Add your questions.** Edit `data/messages.txt`. The shipped `[default]` section works for any page; add a `[Page Name]` section for anything that deserves domain-specific questions. Aim for at least 3–5 messages per page.

**4 — Start the dashboard.**

```bash
streamlit run dashboard.py
```

**5 — Press ▶ Start.** A Chromium window opens.

**6 — Log in, once.** The window shows Facebook's login page and a banner appears in the terminal:

```
============================================================
 FACEBOOK LOGIN REQUIRED
============================================================
 A Chromium window is open. Please log in to Facebook there.
 Complete any two-factor or checkpoint prompts as well.
 Waiting up to 600 seconds (10 min) for login...
============================================================
```

Log in in that window. Complete 2FA. Once the `c_user` cookie appears the session is saved and you will not be asked again.

**7 — Watch it work.** The browser opens each conversation in turn, types a question, sends it, and waits. You will hear a sound and see a desktop notification on each reply.

**8 — Read the dashboard.** After the first cycle, KPIs and charts populate. Page health appears once a page has enough attempts to classify.

### Day-to-day

| Task | Where |
|---|---|
| See if everything is healthy | **Dashboard** — the Healthy Pages KPI and the page-health table |
| Find out what a bot actually said | **Received Replies** — search by page or reply text |
| Check whether volume dropped | **Analytics** — messages over time |
| Add or remove a monitored page | **Pages** — the target-list editor, then Save |
| Change the questions | **Send Messages** — the message pool editor, then Save |
| See why a page was skipped | **Logs** → errors.log, or the Status column in Send Messages |
| Change an interval | Set the `FBA_*` variable, then restart the runner |
| Free up disk | **Settings** → Danger zone |

Both editors validate before overwriting the live file, and the runner picks up saved changes at the start of the next cycle — no restart required.

### Reading the outcomes

| Status in history | Meaning | What to do |
|---|---|---|
| `Reply` | The page answered. Text is in the Reply column. | Nothing. |
| `No reply` | Sent, but nothing came back within `WAIT_REPLY`. | One is normal. Two in a row raises an alert and marks the page **Down**. |
| `Skipped (reason)` | Could not be messaged at all — blocked, unavailable, or no composer. | Check the URL and that your account can message that page. |
| `Error` | An exception after all retries. | Check `errors.log` and `screenshots/`. |

---

## Dashboard Guide

Seven screens. Every screen receives the same `DashboardData` snapshot, built once per script run, so all of them agree on the same numbers.

### Global chrome — on every screen

**Sidebar**

| Element | Behaviour |
|---|---|
| Brand block | "BotChecker / Messenger monitoring" |
| Navigation | 7 items with Bootstrap icons; the active item is filled indigo |
| Footer | Runner status (`active` green / `idle` grey) and app version |
| **Auto-refresh** toggle | Defaults **on** when the runner is running |
| **Every** slider | 5 / 10 / 15 / 30 / 60 seconds; appears only when auto-refresh is on |

**Header**

| Element | Meaning |
|---|---|
| Title + subtitle | The current screen |
| **Connected / Disconnected** badge | Whether the app can see Facebook data at all |
| **Monitoring / Stopped** badge | Whether *our loop* is running. Pulsing dot when monitoring. |
| `synced HH:MM:SS` | When data was last re-read |
| `up 2h 14m` | Runner uptime, from the process's real start time |

These are two independent signals on purpose — collapsing them into one indicator hides which of the two broke.

**Controls**

| Button | Action |
|---|---|
| **▶ Start** | Spawns `main.py` as a background process, records its PID + start time. Disabled while running. |
| **■ Stop** | Graceful signal, 12 s grace, then identity re-check and force-kill of the process tree. Disabled while stopped. |
| **↻ Refresh** | Clears the analytics cache and re-reads from disk |
| **☾ Dark / ☀ Light** | Flips a `data-theme` attribute; every colour is a CSS custom property |

---

### 1. Dashboard

**KPI cards** (8, four per row):

| Card | Value | Subtitle | Trend? |
|---|---|---|---|
| Total Pages | Rows in `pages.csv` | `N active · M inactive` | — |
| Messages Sent | All-time sends | all time | — |
| Replies Received | All-time replies | all time | — |
| Reply Rate | `replies / sends` | `X of Y sends` | — |
| Pending Replies | Sends that got no answer | sends with no answer | — |
| Healthy Pages | `healthy / configured` | of configured pages | — |
| Today's Messages | Sends since midnight | vs yesterday | **Yes** |
| Today's Replies | Replies since midnight | vs yesterday | **Yes** |

Only the two "Today's" cards carry a trend pill. A day-over-day delta beside an all-time total would read as though the total moved by that much, which it did not — the comparison and the number would be measuring different things. Cards with no trend concept show no pill at all; cards with a trend but no baseline show *"no prior data"* rather than a misleading +100%.

Reply Rate is colour-coded: green ≥ 70%, amber ≥ 35%, rose below.

**Charts** — Daily monitoring activity (wide) and Outcome breakdown (donut); then Messages per page, Reply rate per page, Overall success rate (gauge).

**Page health table** — worst health first. Columns: Page, Health, Sent, Replies, Reply rate (inline progress bar), Avg response, Silent runs.

**Recent activity feed** — the 10 newest events, newest first, each with a coloured glyph, the page name, the reply text or reason, and a relative timestamp. Events under 10 seconds old read *"just now"* rather than a ticking seconds counter, which would change on every auto-refresh and read as churn.

**Empty state:** with no history at all, the charts are replaced by a "No monitoring data yet" panel that tells you to press Start.

---

### 2. Send Messages

**KPIs:** Total Sent · Today (with trend) · Skipped · Errors.

**History table** with:
- Search across Page, Reply and Outcome
- A multiselect filter on Outcome
- Page size 10 / 25 / 50 / 100
- Prev / Next pagination showing `start–end of total · page N/M`
- Columns: When, Page, Status, Reply, Duration

**Message pool editor** — a text area over `data/messages.txt`. **Save messages** parses the content *before* it replaces the live file, so an edit that leaves no messages is rejected with a reason instead of being accepted and only surfacing as a crash on next start, after the good content was already overwritten.

---

### 3. Received Replies

**KPIs:** Total Replies · Today (with trend) · Reply Rate · Avg Response.

**Charts:** Response time distribution (histogram of send-to-reply durations) and Top responders (horizontal bar).

**Replies table** — searchable across Page and Reply, filterable by Page, paginated. Columns: Received, Page, Reply.

---

### 4. Pages

**KPIs:** Configured · Active · Degraded · Down.

**Attention panel** — if any page is down, a rose info card names them.

**Per-page analytics cards**, three per row, worst health first. Each card shows:

| Field | Detail |
|---|---|
| Page Name | From `pages.csv` |
| Health badge | Healthy / Degraded / Down / No data |
| "Not configured" badge | Shown when the page has history but is no longer in `pages.csv` |
| Reply Rate | Progress bar coloured by health, plus the percentage |
| Messages Sent | Count |
| Replies Received | Count |
| Average Response Time | Mean seconds across replies, formatted `48s` or `1m 12s` |
| Last Sent | Relative — `4m ago`, `Never` |
| Last Reply | Relative |

**Comparison table** — all pages side by side.

**Target list editor** — a dynamic `st.data_editor` over `pages.csv`. Rows can be added and removed. **Save pages** validates every row before writing and reports how many targets are active and how many are inactive.

---

### 5. Analytics

**KPIs:** Days Tracked (including idle days) · Busiest Day · Avg Response · Success Rate.

**Charts:** Messages sent over time · Replies over time · Daily monitoring activity · Messages by hour (weekday × hour heatmap) · Success rate (gauge) · Messages per page · Reply rate per page · Top performing pages · Reply vs no reply.

---

### 6. Settings

**Configuration table** — every tunable setting with its environment variable, effective value and meaning. This is the authoritative in-app reference for what the runner is actually using right now.

**Session panel** — where data lives, and a rose warning that the session directory holds live Facebook cookies and must never be copied, zipped or shared.

**Danger zone** — four actions, each behind a two-step confirmation:

| Action | Confirmation question | Effect |
|---|---|---|
| **Clear message history** | *"Are you sure you want to permanently delete all sent message history?"* | Truncates `history.csv` to its header |
| **Clear received replies** | *"Are you sure you want to permanently delete all received replies?"* | Truncates `replies.csv` to its header |
| **Clear analytics cache** | *"Clear the cached analytics?"* | Drops memoised DataFrames. **Deletes no data.** |
| **Clear everything** | *"Are you sure you want to permanently delete all data?"* | History + replies + error log + statistics + cache |

**Every destructive action archives first.** A timestamped copy goes to `logs/archive/` before anything is truncated, and the success message names the archive file. This is what makes these actions safe to offer in a UI at all — these files hold conversation content from third-party pages that exists nowhere else. Header-only CSVs are not archived, so the archive directory does not fill with empty files that bury the ones that matter.

If the runner is running when you open the danger zone, each confirmation carries an extra warning that it will keep appending new rows.

**Archived copies** — an expander listing existing archives with their sizes, so recovery is discoverable rather than something you have to know about.

---

### 7. Logs

**KPIs:** Critical · Errors · Warnings (counted from `errors.log`) · Log Size (rotates at 2 MB).

**Event stream tab** — the full activity feed with a slider for 10–200 events.

**errors.log tab** — the last 1000 lines, monospaced.

---

## Analytics

Every number the dashboard shows is derived in `ui/analytics.py`, which imports no Streamlit and no Plotly. That is what makes all of it directly unit-testable — and it is tested, in `tests/test_ui_analytics.py`.

### The core definitions

A **send** is any attempt that actually dispatched a message. Concretely: `Outcome ∈ {Reply, No reply}`. Skips and errors are **not** sends, because nothing left the composer. This matters — counting them would deflate every reply rate with attempts that never happened.

```python
IsSend  = Outcome in {"Reply", "No reply"}
IsReply = Outcome == "Reply"
```

`Status` is split on `(` before grouping, so `Skipped (composer not found)` and `Skipped (Message unavailable)` both group under `Skipped`.

### Metric definitions

| Metric | Formula | Source | Notes |
|---|---|---|---|
| **Messages Sent** | `count(IsSend)` | `history.csv` | |
| **Replies Received** | `count(IsReply)` | `history.csv` | |
| **Reply Rate** | `replies / sends × 100` | `history.csv` | 1 dp. `0.0` when sends = 0. |
| **Pending Replies** | `count(Outcome == "No reply")` | `history.csv` | |
| **Skipped** | `count(Outcome == "Skipped")` | `history.csv` | |
| **Errors** | `count(Outcome == "Error")` | `history.csv` | |
| **Avg Response** | `mean(ExecutionTime where IsReply)` | `history.csv` | Send → reply detected. Excludes no-replies, which would always be ≈ `WAIT_REPLY` and swamp the mean. |
| **Today** | `totals` over `[midnight, tomorrow)` | `history.csv` | |
| **Trend** | `(current − previous) / previous × 100` | derived | `None` when previous = 0 and current = 0. `100.0` when previous = 0 and current > 0. |
| **Days Tracked** | rows in `daily_activity` | `history.csv` | Includes idle days. |
| **Busiest Day** | `argmax(Sent)` | `daily_activity` | |
| **Healthy Pages** | `count(health == healthy)` over **configured** pages | derived | Pages no longer in `pages.csv` are excluded from the denominator. |
| **Silent streak** | consecutive most-recent sends with no reply | `history.csv` | Per page, walking backwards from the newest send. |

### Health classification

Evaluated retrospectively over the log, per page:

| Condition | Health | Badge |
|---|---|---|
| `sends == 0` | `unknown` | No data (grey) |
| `streak ≥ 2` | `down` | Down (rose) |
| `streak ≥ 1` | `degraded` | Degraded (amber) |
| otherwise | `healthy` | Healthy (emerald) |

This mirrors the runner's live `NO_REPLY_ALERT_THRESHOLD` in spirit but is computed from the log rather than from in-memory state, so it survives a restart and is consistent for every viewer.

Page lists are sorted **worst health first, then busiest, then alphabetically** — the pages you need to act on are always at the top.

### The ten charts

| # | Chart | Type | Data | Notes |
|---|---|---|---|---|
| 1 | Messages per page | Vertical bar | `PageStats.sends` | Descending; pages with 0 sends excluded |
| 2 | Reply rate per page | Vertical bar | `PageStats.reply_rate` | Bar colour = health threshold; y-axis fixed 0–100% |
| 3 | Messages sent over time | Area line | `daily.Sent` | Spline, filled |
| 4 | Replies over time | Area line | `daily.Replies` | Spline, filled |
| 5 | Daily monitoring activity | Dual-axis combo | Sent + Replies + ReplyRate | Rate on a right-hand 0–100% axis, dotted |
| 6 | Reply vs no reply | Donut | Totals | Centre annotation shows the reply rate |
| 7 | Top performing pages | Horizontal bar | `PageStats.replies` | Top 8 |
| 8 | Success rate | Gauge | `reply_rate` | Coloured bands at 35% and 70%; threshold marker at 70% |
| 9 | Messages by hour | Heatmap | `hourly_matrix` | Always the full 7×24 grid, so the shape stays stable as data accumulates |
| 10 | Response time distribution | Histogram | `ExecutionTime` where `IsReply` | Adaptive bin count, 6–24 |

Every chart passes through one `_style` function, so axes, fonts, hover labels and margins are identical everywhere — the detail that most often gives away a dashboard as assembled rather than designed. When a chart has no data it renders *"Not enough data yet"* instead of an empty axis box.

Plotly cannot read the page's CSS custom properties, so chart colours are resolved explicitly from `ui.theme.chart_colors()` for the active theme.

### Update frequency

| Path | Cadence |
|---|---|
| Runner writes | After every page (`history.csv`, `stats.json`), immediately on reply (`replies.csv`) |
| Dashboard cache | Keyed on the mtimes of `history.csv`, `replies.csv` and `stats.json`, plus a 5-second TTL backstop for filesystems with coarse mtime resolution |
| Auto-refresh | 5 / 10 / 15 / 30 / 60 s, operator-chosen; defaults on when the runner is running |
| Manual | **↻ Refresh** clears the cache outright |

An unchanged file costs nothing to "reload"; a write by the runner invalidates the cache immediately, without polling file contents.

### Data quality handling

- Rows with an unparseable `Timestamp` are **dropped**, not fatal. A torn final line (the runner was mid-write) degrades the dashboard by one row rather than blanking the page.
- Days with no activity are **filled with zeroes** in the time series, so a line chart shows a real gap instead of interpolating across an idle week.
- Pages present in the log but no longer in `pages.csv` are **kept and flagged** `configured=False`. Page names change; silently dropping their history would lose real data.
- Pages in `pages.csv` with no log rows appear with **zeroed counters**, so a newly added target is visible immediately.

---

## Data Flow

### Write path (runner)

```mermaid
flowchart LR
    A["Page processed"] --> B{Outcome}
    B -->|Reply| C["replies.save()<br/>append replies.csv"]
    C --> D["history.log Reply"]
    B -->|No reply| E["history.log No reply"]
    B -->|Skipped| F["history.log Skipped reason"]
    B -->|Error| G["history.log Error"]
    D & E & F & G --> H["stats counter += 1"]
    H --> I["stats.save — atomic"]
    G --> J["take_screenshot → screenshots/"]
    F & G --> K["logger.warning/error → errors.log"]
```

Every write is either an append to a CSV or an atomic replace. `stats.json` is written via temp-file-plus-`os.replace`, so a reader always sees either the whole old file or the whole new one — never a truncated one. A CSV append that fails (the classic case: the operator has the file open in Excel, which takes an exclusive lock on Windows) is **logged and swallowed**, never raised, because a logging problem must not influence whether a message gets sent.

### Read path (dashboard)

```mermaid
flowchart LR
    A["Streamlit script run"] --> B["service.data_version<br/>mtimes of 3 files"]
    B --> C{Cache key changed?}
    C -->|No| D["Return memoised frames — no disk I/O"]
    C -->|Yes| E["read_csv history + replies"]
    E --> F["prepare_history / prepare_replies<br/>parse, coerce, derive"]
    F --> G["Cache under the new key"]
    D & G --> H["load: build DashboardData"]
    H --> I["page_stats · totals · today · yesterday<br/>daily_activity · activity_feed"]
    I --> J["view.render(data)"]
```

### Control path (dashboard → runner)

```mermaid
sequenceDiagram
    participant U as Operator
    participant D as dashboard.py
    participant S as service.py
    participant P as main.py

    U->>D: click ▶ Start
    D->>S: start_runner()
    S->>S: is_running()? — read .runner.pid, verify identity
    S->>P: Popen([sys.executable, main.py], CREATE_NEW_PROCESS_GROUP)
    S->>S: write {pid, created} to .runner.pid — atomic
    S-->>D: (True, "Started automation (PID 8976).")

    U->>D: click ■ Stop
    D->>S: stop_runner()
    S->>S: verify the record still identifies OUR process
    S->>P: CTRL_BREAK_EVENT (Windows) / SIGINT (POSIX)
    P->>P: save stats, close browser, release lock
    S->>S: poll up to 12s for exit
    alt Still alive
        S->>S: re-verify identity, then kill the process tree
    end
    S->>S: clear .runner.pid
```

**PID reuse is defended against explicitly.** `.runner.pid` stores `{"pid": N, "created": <start time>}`, not a bare number. Before Stop signals anything, `_is_tracked_runner` confirms the live process's `create_time()` matches what was recorded. Checking only "does a process with this number exist" is unsafe — PIDs are recycled aggressively, so after an unclean shutdown that number can belong to something entirely unrelated, and Stop would kill *that* process tree. The identity is re-verified a second time before escalating to a force-kill, because the graceful signal may already have exited the process and freed the PID.

Legacy `.runner.pid` files containing a bare integer are still read correctly. (Note a bare integer is itself valid JSON, so this is handled by an `isinstance(record, int)` branch rather than by catching a decode error — a subtlety that had to be found by test.)

---

## API Documentation

**This project exposes no HTTP API.** There are no REST endpoints, no GraphQL schema, no webhooks, and no RPC surface. It is a desktop application: a background process plus a local Streamlit UI, integrating through the filesystem.

Streamlit serves its own HTTP interface on `127.0.0.1:8501`, but that is the framework's internal websocket/asset protocol, not an application API, and it is bound to loopback deliberately.

The real contracts are therefore two: the **file interfaces** and the **internal Python module APIs**.

### File interface — inputs

**`data/pages.csv`**

| Column | Type | Required | Constraint |
|---|---|---|---|
| `PageName` | string | Yes (in practice) | Free text; used as the log/analytics key and to match a `messages.txt` section |
| `MessengerURL` | string | No | If present: `https` scheme, host in the allowlist. If absent, the row is kept but not monitored. |

Header matching is case- and whitespace-insensitive. UTF-8 BOM tolerated.

**Errors:** `FileNotFoundError` if absent · `ValueError` if there is no header row, if required columns are missing, or if no valid rows remain · per-row `InvalidTargetURL` is caught, logged and the row skipped.

**`data/messages.txt`**

Line-oriented. `[Section]` opens a section, `#` comments, blanks ignored, everything else is a message. Section names are lower-cased; `default` is the fallback.

**Errors:** `FileNotFoundError` if absent · `ValueError` if it contains no messages at all.

### File interface — outputs

See [Database](#database) for full schemas.

### Internal Python API — the stable surface

These are the functions other modules and the tests depend on.

#### `config`

Module-level constants only. Reading any of them is the API. No functions are exported.

#### `utils`

| Function | Signature | Returns / Raises |
|---|---|---|
| `read_pages` | `(path=PAGES_CSV, logger=None) -> List[PageTarget]` | Raises `FileNotFoundError`, `ValueError` |
| `read_message_pools` | `(path=MESSAGES_FILE) -> Dict[str, List[str]]` | Raises `FileNotFoundError`, `ValueError` |
| `validate_target_url` | `(url: str) -> str` | Raises `InvalidTargetURL` |
| `atomic_write_text` | `(path, content, encoding="utf-8") -> None` | Raises on I/O failure, removing the temp file |
| `async_retry` | `(func, *, attempts, delay, logger, name, on_retry=None, give_up=None) -> T` | Re-raises the final exception. Never swallows `CancelledError`. |
| `backoff_delay` | `(consecutive_failures: int) -> float` | `min(RESTART_DELAY × 2^(n−1), MAX_BACKOFF_DELAY)` |
| `is_connected` | `(host, port=443, timeout=4.0) -> bool` | Never raises |
| `wait_for_connection` | `(logger) -> None` (async) | Blocks until online |
| `take_screenshot` | `(page, prefix, logger) -> Optional[Path]` (async) | **Never raises** — safe inside `except` blocks |
| `prune_screenshots` | `(directory, keep=-1, logger=None) -> int` | Count removed |
| `safe_filename` | `(name: str) -> str` | Strips path separators; falls back to `"unnamed"` |
| `StatsTracker.load` | `(path=STATS_JSON) -> StatsTracker` | Never raises; returns a fresh tracker if unreadable |
| `StatsTracker.save` | `(path=STATS_JSON) -> None` | Atomic |

#### `service` — the dashboard back end

| Function | Signature | Notes |
|---|---|---|
| `start_runner` | `() -> (bool, str)` | Refuses if already running |
| `stop_runner` | `() -> (bool, str)` | Graceful → verify → force |
| `is_running` | `() -> bool` | Clears a stale PID file as a side effect |
| `runner_uptime` | `() -> Optional[float]` | Seconds, from the real process start time |
| `read_pid` / `clear_pid` | `() -> Optional[int]` / `None` | |
| `data_version` | `() -> (float, float, float)` | The dashboard's cache key |
| `load_stats` | `() -> dict` | `{}` if missing or invalid |
| `read_csv` | `(path) -> pd.DataFrame` | Empty frame on any failure |
| `tail` | `(path, lines=300) -> str` | `""` if absent |
| `configured_pages` | `() -> List[str]` | Includes rows with no URL |
| `active_page_count` | `() -> int` | Rows with a valid URL |
| `save_messages` | `(text) -> (bool, str)` | **Validates before overwriting** |
| `save_pages` | `(frame) -> (bool, str)` | **Validates before overwriting** |
| `clear_history` | `(archive=True) -> ClearResult` | Archives, then truncates to header |
| `clear_replies` | `(archive=True) -> ClearResult` | Archives, then truncates to header |
| `clear_logs` | `(archive=True) -> ClearResult` | Archives, then empties |
| `reset_statistics` | `() -> ClearResult` | Zeroes `stats.json` |
| `archived_files` | `() -> List[Path]` | Newest first |

`ClearResult` is `(ok: bool, message: str, archived: Optional[Path])`.

#### `ui.analytics` — pure derivation

| Function | Signature |
|---|---|
| `prepare_history` | `(pd.DataFrame) -> pd.DataFrame` |
| `prepare_replies` | `(pd.DataFrame) -> pd.DataFrame` |
| `totals` | `(history) -> Totals` |
| `totals_between` | `(history, start, end) -> Totals` |
| `trend` | `(current, previous) -> Optional[float]` |
| `day_bounds` | `(now=None) -> (today, tomorrow, yesterday)` |
| `page_stats` | `(history, configured_pages=None) -> List[PageStats]` |
| `daily_activity` | `(history) -> pd.DataFrame` |
| `hourly_matrix` | `(history) -> pd.DataFrame` — always 7×24 |
| `response_time_distribution` | `(history) -> pd.Series` |
| `activity_feed` | `(history, limit=25) -> List[ActivityEvent]` |
| `relative_time` | `(moment, now=None) -> str` |
| `format_duration` | `(seconds) -> str` |

#### Browser adapters

| Class | Key methods |
|---|---|
| `login.SessionManager` | `launch()`, `ensure_login(context)`, `save_storage_state(context)`, `session_exists` |
| `login.ProfileLock` | `acquire()`, `release()`, context-manager. Raises `ProfileLocked`. |
| `messenger.MessengerClient` | `open_conversation(url)`, `detect_block()`, `find_composer()`, `send_message(text)`. Raises `MessageBlocked`. |
| `monitor.ReplyMonitor` | `incoming_snapshot()`, `detect_reply(baseline)`, `read_bubbles()` |
| `rotation.MessageRotation` | `next_message(page)`, `pool_for(page)`, `position(page)`, `adopt_indices_from(prev)`, `missing_pages(names)` |
| `health.PageHealth` | `record_reply(page)`, `record_no_reply(page)`, `record_skip(page)`, `down_pages()` → `Optional[Transition]` |
| `notifier.Notifier` | `notify_reply(page, text)`, `notify_alert(title, message)` |

`monitor.DUMP_JS` is exported publicly so `diagnose.py` can run the same traversal the production reader uses.

---

## Internal Modules

### `config.py` — configuration

| | |
|---|---|
| **Responsibility** | Every tunable value in one place; no magic numbers or hard-coded paths anywhere else |
| **Inputs** | `FBA_*` environment variables |
| **Outputs** | Module-level constants |
| **Dependencies** | `os`, `pathlib` only |
| **Side effects** | None beyond computing paths |
| **Failure mode** | An unparseable value raises `ValueError` at import, naming the variable and the offending value |

### `utils.py` — shared helpers

| | |
|---|---|
| **Responsibility** | Data loading, URL validation, connectivity, screenshots, retry, backoff, stats, atomic writes |
| **Dependencies** | `config` only (no Playwright internals — `take_screenshot` takes `page` typed as `object`) |
| **Notable** | `StatsTracker.load()` resumes cumulative counters, so a restart no longer resets the dashboard to zero |

### `logger.py` — logging and CSV writers

| | |
|---|---|
| **Responsibility** | The singleton application logger and the two append-only CSV logs |
| **Outputs** | `errors.log` (rotating, 2 MB × 3), `history.csv`, `replies.csv` |
| **Notable** | `_append` returns `False` on `OSError` rather than raising. `HistoryLogger` performs **no deduplication** — an earlier version suppressed repeated `(page, reply)` pairs forever, which lost real replies from both the log and the counters. |

### `login.py` — session and mutual exclusion

| | |
|---|---|
| **Responsibility** | Persistent Chromium context, first-time login, session export; exclusive profile lock |
| **Notable** | `ProfileLock` uses a **kernel** advisory lock (`msvcrt` / `fcntl`). The OS releases it when the holder exits for any reason, so a crash cannot leave a stale lock that blocks every future run — there is no staleness heuristic to get wrong. |

### `messenger.py` — conversation interaction

| | |
|---|---|
| **Responsibility** | Navigate, detect blocks, locate the composer, send |
| **Notable** | Waits for the composer, not `networkidle` — Messenger keeps long-poll connections open and never reaches it. Uses `keyboard.insert_text` so a multi-line message is inserted verbatim rather than sending on the first newline. Four composer selectors are tried in order. |

### `monitor.py` — reply detection

| | |
|---|---|
| **Responsibility** | Read the thread, classify bubbles by geometry, detect newly-appeared incoming messages |
| **Notable** | `_TRAVERSAL_JS` is shared between the production reader and `DUMP_JS`, so the diagnostic cannot drift. Reads are **rejected** rather than guessed when the geometry is untrustworthy. New replies are detected by multiset difference, not set membership. |

### `rotation.py` — message rotation

| | |
|---|---|
| **Responsibility** | Which message each page gets next |
| **Inputs / Outputs** | `Dict[str, List[str]]` in; a string out |
| **Side effects** | None — pure, no I/O |
| **Notable** | Pools *and* indices are keyed by the same normalised name. Keying indices by the raw name while looking pools up case-insensitively meant two rows differing only in case shared a pool but advanced two independent counters. |

### `health.py` — health tracking

| | |
|---|---|
| **Responsibility** | Consecutive silence per page; emit transitions only |
| **Side effects** | None — pure |
| **Notable** | Alerting on transitions rather than events is what keeps the notification stream signal rather than noise. |

### `notifier.py` — notifications

| | |
|---|---|
| **Responsibility** | Sound and desktop toast for replies and alerts |
| **Notable** | Every external call is guarded and offloaded to a thread via `asyncio.to_thread`, so a missing `plyer` or an unavailable audio device can neither crash nor block the event loop. |

### `main.py` — orchestration

| | |
|---|---|
| **Responsibility** | Sequencing, browser lifecycle, the retry boundary, backoff, the circuit breaker, hot-reload |
| **Notable** | `_browser_is_dead` consults the live Playwright objects first and only falls back to matching exception *text*, because Playwright rewords its messages between releases without that counting as a breaking change. |

### `service.py` — dashboard back end

| | |
|---|---|
| **Responsibility** | Process control, data access, validated writes, destructive maintenance |
| **Dependencies** | `config`, `utils`, `logger`, `pandas`, `psutil`. **Never imports `ui`.** |
| **Notable** | Process identity by start time, not PID alone. Archive-before-truncate on every clear. Every write atomic. |

### `ui/theme.py` — design tokens

| | |
|---|---|
| **Responsibility** | Every colour, radius, shadow and spacing value; all global CSS |
| **Notable** | Light and dark are both CSS custom properties on `:root` and `[data-theme="dark"]`, so the toggle is one attribute flip. Cards use a `.card-marker` sentinel plus `:has()` so only the *innermost* marked wrapper becomes a card — without the `:not()`, an outer layout wrapper that merely *contains* a card would also match and you would get double borders. |

### `ui/components/cards.py` — the `surface()` context manager

Worth calling out because it is a genuine Streamlit constraint, not a stylistic choice:

```python
with cards.surface("Reply rate", "per page"):
    st.plotly_chart(figure)
```

`st.markdown('<div class="card">')` **cannot** wrap widgets — Streamlit's HTML sanitiser closes the div immediately, so the card renders empty and the chart appears outside it. `st.container(border=True)` is the only construct that actually wraps subsequent elements, and `border=True` is required because `border=False` emits no wrapper node at all. `ui/theme.py` then restyles that wrapper to match `.card`.

---

## Error Handling

### Exception hierarchy

| Exception | Raised by | Meaning | Handling |
|---|---|---|---|
| `MessageBlocked` | `messenger` | The conversation cannot receive a message | Caught → skip with the reason, no retry |
| `InvalidTargetURL` | `utils.validate_target_url` | URL fails scheme/host validation | Caught in `read_pages` → row skipped and logged as an error |
| `ProfileLocked` | `login.ProfileLock` | Another process holds the browser profile | Reported to the operator, clean exit |
| `FileNotFoundError` | `utils` loaders | An input file is missing | Fatal at startup; caught during hot-reload |
| `ValueError` | `config`, `utils` loaders | Invalid configuration or data | Fatal at startup; caught during hot-reload |
| `OSError` | Loggers, atomic writes | Locked or unwritable file | Logged and swallowed in the log path; propagated in the write path |
| `TimeoutError` | `login._wait_for_login` | Manual login not completed in time | Propagates; run again |

### Retry strategy

| Layer | Retries | Attempts | Delay | Give-up |
|---|---|---|---|---|
| **Open + send** | Yes | `RETRY_COUNT` (3) | `RETRY_DELAY` (5 s) | Immediately if the browser is dead |
| Everything after a send | **No** | 1 | — | — |
| Page-level errors | No | — | — | Logged, screenshotted, `Error` row; next page continues |
| Cycle-level errors | Yes | Until the breaker | `backoff_delay(n)` | Halts at `MAX_CONSECUTIVE_FAILURES` |
| Browser death | Yes | Until the breaker | `backoff_delay(n)` | Same |

`on_retry` screenshots and reloads the page between attempts, giving the next attempt a clean DOM — which clears most transient rendering and stale-element failures. `give_up` short-circuits the whole retry when the browser is dead, so retries are not burned on an unrecoverable condition.

### Recovery

| Failure | Recovery |
|---|---|
| Browser crash | Detected structurally (`page.is_closed()`, `browser.is_connected()`), context torn down, relaunched after backoff |
| Internet loss | `wait_for_connection` blocks before each page and resumes automatically; both transitions logged |
| One page fails | Isolated — logged, screenshotted, `Error` row written, cycle continues to the next page |
| Session expiry | The next `ensure_login` detects the missing cookie and prompts for a fresh manual login |
| Invalid config edit | Rejected; the previous good configuration stays live |
| Locked CSV | Logged, row lost, run continues, **no retry, no duplicate send** |
| Persistent total failure | Circuit breaker halts and alerts |
| Untrustworthy DOM read | Rejected with a `WARNING`; reports no reply rather than fabricating one |

### Error isolation

```mermaid
flowchart TD
    A["Exception during a page"] --> B{Browser dead?}
    B -->|Yes| C["Re-raise → the loop restarts the browser"]
    B -->|No| D["Log 'Giving up on X after retries'"]
    D --> E["Screenshot error_page_timestamp.png"]
    E --> F["history.log Error, message truncated to 200 chars"]
    F --> G["stats.errors += 1"]
    G --> H["Continue to the next page"]
```

A dead browser is the one exception that bubbles up, because it cannot be handled at page level — every subsequent page would fail the same way.

---

## Logging

### Destinations

| Destination | Level | Format | Rotation |
|---|---|---|---|
| `logs/errors.log` | `WARNING` and above | `timestamp \| LEVEL \| logger \| message` | 2 MB × 3 backups |
| Console (stdout) | `INFO` and above | `HH:MM:SS \| LEVEL \| message` | — |
| `logs/history.csv` | Every processed page | CSV | Pruned by age |
| `logs/replies.csv` | Every received reply | CSV | Pruned by age |

`get_logger()` returns a singleton named `fb_automation` with `propagate = False`, so nothing is double-logged through the root logger.

### What lands at each level

| Level | Examples |
|---|---|
| `DEBUG` | Composer did not render; storage-state save failed on close; reload during retry failed |
| `INFO` | Opening a conversation; message sent; existing session detected; cycle finished; pruning summary |
| `WARNING` | Retry attempt failed; page skipped; **reply reader rejected the thread**; single-message pool; internet lost; alert dispatched; rows skipped in `pages.csv` |
| `ERROR` | Gave up on a page; could not write a CSV; refused an invalid target URL; profile locked; cycle error |
| `CRITICAL` | Halting after `MAX_CONSECUTIVE_FAILURES` consecutive failed cycles |

`print()` is used deliberately, alongside logging, for text that is a **primary instruction or confirmation to the human operator** — the login banner, "Message sent successfully.", "Reply received", alert text. `_announce` mirrors those to the log at `DEBUG`, so they are still recoverable when the dashboard starts the runner as a subprocess without an attached console. `main()` forces line-buffered stdout so they appear immediately when output is redirected.

### Monitoring the logs

```powershell
Get-Content logs\errors.log -Wait -Tail 50     # PowerShell
```

```bash
tail -f logs/errors.log                        # macOS / Linux
```

Or use the dashboard's **Logs** screen, which counts CRITICAL / ERROR / WARNING lines and shows the last 1000 lines alongside the structured event stream.

### Retention

`history.csv` and `replies.csv` are pruned to `LOG_RETENTION_DAYS` (90) at every startup. This bounds both the privacy exposure — these files accumulate third-party conversation content indefinitely — and the dashboard's read cost. Pruning is conservative: any read or parse problem returns 0 and leaves the file untouched, and rows with an unparseable timestamp are **kept**, because losing history is worse than keeping it slightly too long.

Screenshots are pruned to the newest `MAX_SCREENSHOTS` (200) on every write.

---

## Database

**There is no database.** No SQL, no ORM, no migrations, no connection pooling, no schema-versioning system.

Persistence is plain files. This is a deliberate fit to the workload — a single writer, append-only records, a few hundred rows a day, and a reader that wants the whole thing in a DataFrame anyway. It also means the operator can open the data in Excel, and that recovery from any problem is a file copy.

The schemas below are the real contracts, and `ui/analytics.py` documents them as its input contract.

### `logs/history.csv` — the primary record

One row per page processed, per cycle.

| Column | Type | Description | Example |
|---|---|---|---|
| `Timestamp` | `%Y-%m-%d %H:%M:%S` | When the row was written | `2026-07-19 15:09:10` |
| `Page` | string | `PageName` from `pages.csv` | `MSA Page` |
| `Status` | string | `Reply` · `No reply` · `Skipped (reason)` · `Error` | `Reply` |
| `Reply` | string | The reply text; empty otherwise | `Hi! Our fees are...` |
| `Execution Time` | float, 2 dp | Seconds from send to outcome | `32.16` |

Access pattern: append-only by the runner; full-file read by the dashboard.

### `logs/replies.csv` — the raw reply stream

| Column | Type | Description |
|---|---|---|
| `Timestamp` | `%Y-%m-%d %H:%M:%S` | When the reply was detected |
| `Page` | string | Which page replied |
| `Reply` | string | The reply text |

Kept separate from history so the reply stream stays readable on its own, without no-reply and skipped rows interleaved. It is written **first**, before the history row, so a reply is never lost even if the subsequent write fails.

### `logs/stats.json` — cumulative counters

```json
{
  "sent": 35,
  "replies": 24,
  "no_reply": 11,
  "skipped": 0,
  "errors": 0,
  "cycles": 4,
  "started_at": "2026-07-05 22:33:23",
  "last_updated": "2026-07-19 15:13:55"
}
```

Counters are **cumulative across restarts** — `StatsTracker.load()` resumes from disk. `started_at` is preserved from the first ever run. Written atomically after every page.

### `logs/.runner.pid` — process identity

```json
{"pid": 8976, "created": 1784563711.42}
```

A bare integer is also accepted (legacy format).

### Relationships

```mermaid
erDiagram
    PAGES_CSV ||--o{ HISTORY_CSV : "Page name (soft FK)"
    PAGES_CSV ||--o{ MESSAGES_TXT : "matches section"
    HISTORY_CSV ||--o| REPLIES_CSV : "Reply rows duplicated"
    HISTORY_CSV }o--|| STATS_JSON : "aggregated into"

    PAGES_CSV {
        string PageName
        string MessengerURL
    }
    MESSAGES_TXT {
        string Section
        string Message
    }
    HISTORY_CSV {
        datetime Timestamp
        string Page
        string Status
        string Reply
        float ExecutionTime
    }
    REPLIES_CSV {
        datetime Timestamp
        string Page
        string Reply
    }
    STATS_JSON {
        int sent
        int replies
        int no_reply
        int skipped
        int errors
        int cycles
    }
```

`Page` is a **soft** foreign key. A page can exist in history but no longer in `pages.csv` — the analytics keep it and flag `configured=False` rather than dropping it, because page names change and dropping history would lose real data.

### Indexes and migrations

Neither applies. All access is a full-file scan, which is appropriate at this volume. Schema changes would require a manual migration script; none has been needed. Header rows are written on file creation and repaired if the file is empty.

---

## File Storage

### Everything written

| Path | Written by | Format | Growth | Bounded by |
|---|---|---|---|---|
| `logs/history.csv` | `HistoryLogger` | CSV | 1 row / page / cycle | `LOG_RETENTION_DAYS` |
| `logs/replies.csv` | `RepliesLogger` | CSV | 1 row / reply | `LOG_RETENTION_DAYS` |
| `logs/stats.json` | `StatsTracker` | JSON | Fixed size | — |
| `logs/errors.log` | `RotatingFileHandler` | Text | Per warning | 2 MB × 3 |
| `logs/.runner.pid` | `service` | JSON | Fixed size | — |
| `logs/archive/*` | `service._archive` | Copies | Per clear | **Unbounded — prune manually** |
| `screenshots/*.png` | `utils.take_screenshot` | PNG | Per retry / error | `MAX_SCREENSHOTS` |
| `session/user_data/` | Chromium | Binary profile | Cache growth | — |
| `session/storage_state.json` | Playwright | JSON | Fixed size | — |
| `session/.profile.lock` | `ProfileLock` | Text (a PID) | Trivial | — |

### Write guarantees

| Mechanism | Used for | Guarantee |
|---|---|---|
| **Atomic replace** (temp + `os.replace`) | `stats.json`, `pages.csv`, `messages.txt`, `.runner.pid`, pruned CSVs | A reader sees the whole old file or the whole new one, never a truncated one |
| **Append + flush** | `history.csv`, `replies.csv` | Row-level durability; a failed append is logged, never raised |
| **Copy before truncate** | All four destructive actions | The prior content survives in `logs/archive/` |

Atomic writes matter here specifically because these files are read by a *different process*. `Path.write_text` truncates before writing, so a crash mid-write leaves a truncated file — which the reader's error handling would silently swallow as "empty", turning a crash into a plausible-looking zero.

### The session directory — read this

`session/` contains **live Facebook authentication cookies and Chromium's saved-password store**. Anyone who obtains it has full account access, bypassing 2FA — the cookies are already past that gate.

**Never** copy it, zip it, commit it, or include it in a support bundle.

Three defences are in place:

1. `.gitignore` excludes `session/`, `storage_state.json` and `auth.json`.
2. `.gitignore` also excludes **all archive formats** (`*.zip`, `*.7z`, `*.tar*`, `*.rar`), because zipping the working directory is exactly how a 315 MB archive containing live session cookies came to exist at the repo root once.
3. `scripts/package.py` builds distributables from an **allowlist** and refuses to run if any selected path contains `session`, `user_data`, `storage_state`, `.venv` or `logs`. An allowlist fails closed — a new directory of secrets added later is excluded by default rather than silently swept in.

```bash
python scripts/package.py                    # -> dist/facebook_automation.zip
python scripts/package.py --out /tmp/x.zip
```

To move credentials out of the source tree entirely:

```bash
FBA_SESSION_DIR="$HOME/.botchecker/session" python main.py
```

Then no directory-level operation on the project — zip, copy, backup, sync — can sweep them up.

**If a copy may have leaked:** Facebook → *Settings → Security → Where You're Logged In → Log out of all sessions*, then change your password.

---

## Background Jobs

There is **no job queue, scheduler library, worker pool or cron integration**. No Celery, no APScheduler, no Redis.

"Background work" here means three things:

### 1. The main automation loop

An `asyncio` loop in a dedicated OS process. Not a task queue — a single sequential worker.

```python
while True:
    reload_config_if_changed()
    ensure_browser()
    run_cycle()               # every page, sequentially
    await asyncio.sleep(SEND_INTERVAL)
```

Pages are processed **sequentially, not concurrently**, and deliberately so. They share one browser page, and parallel sends from one account would look markedly less like a human. Concurrency is listed under [Future Improvements](#future-improvements) with the caveats attached.

### 2. Threaded notification dispatch

Sound playback and desktop-toast rendering are blocking OS calls. They run via `asyncio.to_thread`, dispatched concurrently with `asyncio.gather`, so a slow notification daemon cannot stall the monitoring loop.

### 3. Dashboard-supervised subprocess

The dashboard's Start button spawns `main.py` with `CREATE_NEW_PROCESS_GROUP` on Windows (so `CTRL_BREAK_EVENT` can be delivered to it specifically without also killing the dashboard). It is tracked by PID **and start time** in `logs/.runner.pid`.

### Scheduled maintenance

These run inline, not on a timer:

| Job | When | What |
|---|---|---|
| Log pruning | Once at startup | Drop history/reply rows older than `LOG_RETENTION_DAYS` |
| Screenshot pruning | On every screenshot write | Keep only the newest `MAX_SCREENSHOTS` |
| Stats persistence | After every page | Atomic write of `stats.json` |
| Config hot-reload | Start of every cycle | Re-read and re-validate both input files |

### Running it under a supervisor

`main.py` is a **long-lived loop, not a one-shot job** — supervise it, do not schedule repeated invocations of it. See [Deployment](#deployment) for Task Scheduler and systemd examples.

---

## Security

An honest account of the model, including its limits.

### Authentication

**To Facebook:** manual, interactive, one-time browser login. The application **never handles your password** — you type it into a real Chromium window. There is no credential storage in code, no password field in the dashboard, and nothing to leak from a config file. 2FA and checkpoint flows work because you complete them yourself.

**To the dashboard:** none by default. It binds to `127.0.0.1` (`.streamlit/config.toml`) and relies on that for single-user desktop use. Setting `FBA_DASHBOARD_TOKEN` adds a token gate, compared with `hmac.compare_digest` — a plain `==` leaks the secret's length and prefix through response timing.

> **Set a token if you ever expose the port**, including through an SSH tunnel or a reverse proxy. The dashboard can start processes, rewrite the list of URLs an authenticated browser visits, and delete stored data. It is a privileged control surface.

### Authorization

There are no roles or permissions. Anyone who can reach the dashboard can do everything. This is a single-operator desktop tool; multi-user access control is out of scope and would need to be designed, not bolted on.

### Secrets

| Secret | Where it lives | Protection |
|---|---|---|
| Facebook session cookies | `session/user_data`, `session/storage_state.json` | `.gitignore`; archive-format ignores; `package.py` allowlist; `FBA_SESSION_DIR` to relocate |
| Chromium saved passwords | `session/user_data` | Same |
| Dashboard token | Environment variable only | Never written to a tracked file — which is precisely why config is env-driven |
| Facebook password | **Nowhere.** Never handled by this code. | — |

### Sensitive data

`history.csv` and `replies.csv` contain **conversation content from third-party pages**. Treat them as you would any customer communication record.

Mitigations: 90-day retention by default; archive-before-delete so a clear is recoverable; both files gitignored; `LOG_RETENTION_DAYS=30` if your policy is tighter.

### Input validation

| Input | Validation |
|---|---|
| `MessengerURL` | `https` scheme + host in `ALLOWED_URL_HOSTS`. Refused rows are logged and skipped. |
| `messages.txt` (dashboard) | Parsed before it replaces the live file |
| `pages.csv` (dashboard) | Every row validated before writing |
| Screenshot prefixes | `safe_filename` strips path separators — no traversal from a page name |
| Environment variables | Typed parsing; invalid values raise at import |
| Rendered strings | `html.escape` on every user- or page-supplied value in the UI |

The URL allowlist matters more than it might appear. Targets come from an operator-editable CSV — writable *through the dashboard* — and are handed straight to `page.goto` on a browser carrying a live Facebook session. Without the check, a typo or an untrusted editor could point that authenticated browser at `file:///` or an arbitrary origin.

### Process safety

- Runner identity verified by **PID + start time** before any signal is sent, so PID reuse cannot cause an unrelated process tree to be killed
- Identity re-verified before escalating from graceful stop to force-kill
- `CREATE_NEW_PROCESS_GROUP` scopes the break signal to the runner
- Kernel advisory lock prevents concurrent use of the Chromium profile

### Known limitations — stated plainly

1. **No dashboard auth by default.** Localhost only. Set a token before exposing it.
2. **No authorization model.** All-or-nothing access.
3. **No encryption at rest.** Logs and session data rely on filesystem permissions.
4. **Terms of Service.** Automating a Facebook account through its web UI may conflict with Meta's terms. Automated activity can attract rate limiting, checkpoints or account restriction. Use an account you are willing to risk; do not use a personal primary account.
5. **The stealth measures are minimal and honest about it** — `navigator.webdriver` hidden, `--enable-automation` suppressed, a realistic user agent. This is not a detection-evasion framework and does not attempt to be.
6. **Session expiry needs a human.** When cookies expire, the next run prompts for manual login. There is no unattended re-authentication, and there should not be.

---

## Performance

### Where the time goes

Measured on a 9-page configuration:

| Operation | Typical | Bounded by |
|---|---|---|
| Browser launch | 2–5 s | Once per run |
| Open a conversation | 2–5 s | `READY_TIMEOUT` (15 s) |
| Send | < 1 s | — |
| Wait for a reply | 17–36 s observed | `WAIT_REPLY` (60 s) |
| Read the thread | ~50–200 ms | `TIMEOUT` |
| **One page, end to end** | **~32 s** | ~65 s worst case |
| **One full cycle (9 pages)** | **~4m 45s** | ~10 min worst case |

### The single biggest optimisation

Polled waiting. The original implementation slept the **full** `WAIT_REPLY` window and then read once, so every page cost a flat 60 seconds regardless of how fast it answered. Polling every `REPLY_POLL_INTERVAL` returns the moment a reply lands — and the worst case is unchanged.

For 9 pages: **~9m 30s of work per cycle → ~4m 45s.** Roughly half the wall-clock time, with no behavioural change.

### Caching

| Cache | Key | TTL | Effect |
|---|---|---|---|
| `_load_frames` | mtimes of the three data files | 5 s | An unchanged file costs no disk I/O; a runner write invalidates immediately |
| Playwright persistent context | — | — | Session and cache survive restarts, so no re-login and a much faster warm start |
| Browser context reuse | — | — | Launched once per run, not per page |

The mtime cache key is what lets auto-refresh run at 5-second intervals without re-parsing hundreds of CSV rows on every tick.

### Memory

Small and flat. The whole history is loaded into a DataFrame — at ~200 bytes a row, 90 days at 9 pages/hour is roughly 20 000 rows ≈ 4 MB. Chromium dominates by two orders of magnitude.

### Concurrency

| Concern | Approach |
|---|---|
| Pages | **Sequential.** One browser page; parallel sends from one account are also more detectable. |
| Notifications | Threaded via `asyncio.to_thread`, so blocking OS calls never stall the loop |
| Connectivity probes | `asyncio.sleep` between attempts; never blocks the loop |
| Dashboard ↔ runner | Separate processes; filesystem is the only shared state |

### Known bottlenecks

1. **`WAIT_REPLY` dominates.** A silent page costs the full 60 s. With many pages that are down, cycles get long. Lower `WAIT_REPLY` if your bots answer fast.
2. **Sequential page processing.** Cycle time scales linearly with page count. ~50+ pages would make cycles impractically long.
3. **Full-file CSV reads.** Fine to tens of thousands of rows; a SQLite migration would be the answer beyond that.
4. **One browser context.** A crash costs a restart plus a re-navigation for the page in flight.
5. **Streamlit re-runs the whole script** on every interaction. Mitigated by caching, but heavy views still re-render fully.

### Tuning for throughput

```bash
# Many pages, bots that answer fast
FBA_WAIT_REPLY=25 FBA_REPLY_POLL_INTERVAL=2 FBA_SEND_INTERVAL=1800 python main.py

# Few pages, slow bots, thorough
FBA_WAIT_REPLY=120 FBA_REPLY_POLL_INTERVAL=5 FBA_SEND_INTERVAL=3600 python main.py

# Headless, after logging in once with a display
FBA_HEADLESS=true python main.py
```

---

## Testing

### Running

```bash
pip install -r requirements.txt -r requirements-dev.txt

python -m pytest tests/ -q            # 195 passed in ~23s
python -m pytest tests/ -v
python -m pytest tests/test_retry.py
python -m pytest -k "duplicate"
```

Configuration lives in `pyproject.toml`: `testpaths = ["tests"]`, `pythonpath = ["."]` (so flat `import config` resolves without any test manipulating `sys.path`), and `asyncio_mode = "auto"` (so async tests need no decorator).

### Strategy

**No browser, no network, no writes outside `tmp_path`.** Every test that touches the filesystem redirects the relevant `config` path into a temporary directory via the fixtures in `conftest.py`, so the suite never reads or writes the operator's real session, logs or data.

Playwright-facing collaborators are substituted with fakes that return the payloads the real ones would. This covers the Python-side contract exhaustively while keeping the suite fast and deterministic. It does **not** cover the in-page JavaScript — see [Coverage gaps](#coverage-gaps).

### Coverage

| File | Covers |
|---|---|
| `test_utils.py` | URL validation, CSV/message loading, atomic writes, backoff, stats resumption, filename safety, screenshot pruning |
| `test_application.py` | The real `Application` methods with the browser faked — the wiring duplicate-send prevention, reply accounting and failure alerting depend on |
| `test_dashboard.py` | Process identity, PID reuse defence, legacy PID format, validated saves |
| `test_service_clear.py` | Archive-before-truncate, row counting, header-only handling, statistics reset |
| `test_ui_analytics.py` | Every derivation: totals, trends, page stats, health, daily fill, hourly grid, activity feed, relative time |
| `test_monitor.py` | Which bubbles count as new; behaviour when a read is rejected |
| `test_retry.py` | **The send/observe boundary** — pinned directly, because the duplicate-send bug lived exactly there |
| `test_logger.py` | No lost replies, tolerant writes under lock, retention pruning |
| `test_rotation.py` | Independent per-page rotation, case-insensitive keying, index adoption across reloads |
| `test_health.py` | Transition emission — one alert per outage, skip resets the streak |
| `test_login_lock.py` | Mutual exclusion, auto-release, PID recording |

### What the tests are actually protecting

Several tests exist because a specific bug reached production. Those are the ones not to delete:

| Test area | The bug it prevents returning |
|---|---|
| `test_retry.py` — send/observe split | A failure *after* a send (a locked CSV was enough) re-ran the whole operation and sent the same message again, up to 3×, to real client pages |
| `test_logger.py` — no deduplication | History suppressed repeated `(page, reply)` pairs forever, losing 36 of 109 real replies from both the log and the counters |
| `test_dashboard.py` — PID + create_time | Stop killed whatever process happened to hold a recycled PID |
| `test_dashboard.py` — legacy bare PID | `json.loads("4242")` returns an `int`, not a decode error, so the legacy fallback was unreachable and an upgrade would orphan a running runner |
| `test_monitor.py` — count-based detection | A page repeating an earlier canned answer was treated as "already seen" and reported as no reply |
| `test_service_clear.py` — archive first | An accidental confirmation destroyed conversation content that exists nowhere else |
| `test_health.py` — transitions only | One alert per cycle turned the notification stream into noise |
| `test_utils.py` — stats resumption | Every restart silently reset the dashboard's totals to zero |

### Coverage gaps

Stated explicitly rather than implied:

1. **The in-page JavaScript is not tested.** `_READ_BUBBLES_JS` needs a real browser and real Messenger markup. This is the highest-value gap; see [Future Improvements](#future-improvements).
2. **No Streamlit rendering tests.** Views are exercised only through the pure functions they delegate to. Rendering was verified manually with Playwright during development.
3. **No end-to-end test against live Facebook.** Not feasible or advisable — it would need real credentials and would send real messages.
4. **No coverage measurement is configured.** `pytest-cov` is not in `requirements-dev.txt`.

---

## Deployment

**Be clear about what this is:** a supervised desktop application, not a service. It needs a display for the first login, drives a real browser, and raises desktop notifications. There is no Dockerfile and no CI pipeline in this repository, and both are non-trivial to add correctly — see below.

### Recommended: a dedicated workstation or VM

```powershell
git clone <repo>
cd BotChecker\facebook_automation
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
Copy-Item data\pages.example.csv data\pages.csv   # then edit it

# Move credentials out of the source tree
$env:FBA_SESSION_DIR = "$HOME\.botchecker\session"

streamlit run dashboard.py
# → press Start, log in once in the Chromium window
```

Leave the session logged in. Consider a token:

```powershell
$env:FBA_DASHBOARD_TOKEN = "<a long random string>"
```

### Autostart

**Windows — Task Scheduler**

```powershell
schtasks /Create /TN "BotChecker" `
  /TR "C:\path\.venv\Scripts\python.exe C:\path\main.py" `
  /SC ONLOGON /RL HIGHEST
```

Run it *on logon*, not as SYSTEM — it needs an interactive session for the browser and notifications.

**Linux — systemd user unit** (`~/.config/systemd/user/botchecker.service`)

```ini
[Unit]
Description=BotChecker Messenger monitoring
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=/opt/botchecker/facebook_automation
Environment=FBA_SESSION_DIR=/var/lib/botchecker/session
Environment=FBA_SEND_INTERVAL=1800
ExecStart=/opt/botchecker/.venv/bin/python main.py
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now botchecker
journalctl --user -u botchecker -f
```

### Docker

**No Dockerfile is provided, and containerising this is not straightforward.** The obstacles are real:

- The **first login is interactive** and needs a visible browser. You would need a one-time flow with X11 forwarding or VNC, or you would have to mount a session directory populated elsewhere.
- **Desktop notifications do not cross the container boundary.** Alerts would need a different channel (see [Future Improvements](#future-improvements)).
- The **dashboard's Start/Stop spawns and signals a sibling process**, which assumes both live in the same process namespace.

If you containerise anyway: use `mcr.microsoft.com/playwright/python` as the base, mount `session/`, `data/` and `logs/` as volumes, run headless after seeding the session, and replace desktop notifications before you rely on alerting at all.

### CI/CD

**None is configured.** There is no `.github/workflows/`, no `.gitlab-ci.yml`, no Jenkinsfile.

The test suite is CI-ready as it stands — no browser, no network, ~23 seconds. A minimal workflow:

```yaml
name: tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.10" }
      - working-directory: facebook_automation
        run: |
          pip install -r requirements.txt -r requirements-dev.txt
          python -m pytest tests/ -q
```

Note `pip install -r requirements.txt` pulls the `playwright` package but **not** its Chromium build; the tests do not need it.

### Distribution

Never zip the working directory. Use the packaging script, which builds from an allowlist and refuses to include anything sensitive:

```bash
python scripts/package.py       # -> dist/facebook_automation.zip
```

### Production checklist

- [ ] `FBA_SESSION_DIR` points outside the source tree
- [ ] `FBA_DASHBOARD_TOKEN` set if the dashboard is reachable by anything but localhost
- [ ] `FBA_LOG_RETENTION_DAYS` matches your data-retention policy
- [ ] `data/pages.csv` populated and every URL validated (start the runner and check `errors.log` for skipped rows)
- [ ] Each page has ≥ 3 messages in its pool
- [ ] `python -m pytest tests/ -q` passes
- [ ] Logged in once; `session/storage_state.json` exists
- [ ] Autostart configured and verified across a reboot
- [ ] Desktop notifications confirmed working, or replaced with a channel that reaches you
- [ ] `logs/archive/` on a cleanup schedule (nothing prunes it)

---

## Troubleshooting

### Installation

**`playwright._impl._errors.Error: Executable doesn't exist at ...`**

The Chromium build was never downloaded.

```bash
python -m playwright install chromium
```

This is separate from `pip install` and is the most common setup failure.

---

**`ModuleNotFoundError: No module named 'config'`**

You are not in the `facebook_automation/` directory. The modules are flat and import each other by bare name.

```bash
cd path/to/BotChecker/facebook_automation
python main.py
```

For tests this is handled by `pythonpath = ["."]` in `pyproject.toml`.

---

**`ModuleNotFoundError: No module named 'streamlit'` / `'plotly'`**

The dashboard's dependencies are in the same `requirements.txt`, but your virtual environment may not be active.

```bash
.\.venv\Scripts\Activate.ps1     # Windows
source .venv/bin/activate        # macOS / Linux
pip install -r requirements.txt
```

---

### Startup

**`Another process is already using the browser profile at ...`**

Working as designed. Something else holds the profile lock — a terminal `main.py`, a dashboard-launched runner, or `diagnose.py`.

Find and stop it:

```powershell
Get-Process python | Select-Object Id, StartTime, Path
```

```bash
ps aux | grep main.py
```

If nothing is running, the lock is already gone — the OS releases it on process death, so there is no stale lock to clear. If the message persists with no matching process, check `session/.profile.lock` for the recorded PID.

> **A single `main.py` showing as two processes on Windows is normal.** The venv launcher (`.venv\Scripts\python.exe`) re-execs the base interpreter as a *child*. One is the parent of the other, not a second run.

---

**`ValueError: FBA_SEND_INTERVAL must be an integer, got '30m'`**

Intentional fail-fast. Use bare seconds:

```bash
FBA_SEND_INTERVAL=1800    # not "30m"
```

---

**`messages.txt has no messages for: Foo Page, Bar Page`**

Those pages resolve to no pool. Either add a `[Foo Page]` section, or add a `[default]` section as a fallback. Section names match `PageName` case-insensitively — check for a typo or trailing whitespace.

---

**`No valid page rows found in data/pages.csv`**

Every row was rejected. Check `errors.log` for the specific reason per row. Usually: the URL is not `https`, or the host is not in the allowlist (a shortened or redirect link will be refused).

---

**`pages.csv must contain 'PageName' and 'MessengerURL' columns`**

The header row is missing or misspelled. Matching is case- and whitespace-insensitive, so `page name` fails but ` PageName ` works.

---

### Login

**The login window opens every run**

Cookies are not persisting. Check that:
- `session/user_data/` exists and is writable
- `session/storage_state.json` was created after your last successful login
- You are not overriding `FBA_SESSION_DIR` to a different path each run
- Chromium is not clearing data on exit (a corrupted profile can do this — delete `session/user_data/` and log in once more)

---

**`TimeoutError: Timed out waiting for manual Facebook login`**

Login was not completed within `LOGIN_WAIT_TIMEOUT` (600 s). Run again, or extend it:

```bash
FBA_LOGIN_WAIT_TIMEOUT=1800 python main.py
```

---

**Facebook shows a checkpoint or security review**

Meta flagged the automated activity. Complete the checkpoint manually in the browser window, then:
- **Increase** `FBA_SEND_INTERVAL` — more frequent than hourly is aggressive
- Reduce the number of monitored pages
- Do not run headless from a datacentre IP
- Accept that this is inherent to the approach

---

### Runtime

**Every page reports "No reply" although the bots are working**

Almost certainly a **rejected read**, not a real outage. Check `errors.log` for:

```
Reply reader rejected this thread (composer not found; cannot orient the thread)
Reply reader rejected this thread (composer is 84px wide (min 200); geometry is unreliable)
Reply reader rejected this thread (found 512 candidate text nodes (max 300); the markup likely changed)
```

| Reason | Cause | Fix |
|---|---|---|
| composer not found | The thread did not render, or the page cannot be messaged | Open the URL manually and confirm you can type in it |
| composer too narrow | **Browser window too small** — Messenger collapsed to a narrow layout | Maximise the window; `--start-maximized` is already set, but a small screen or a VM display can still trigger it |
| too many text nodes | Messenger's markup changed | Run `python diagnose.py` and inspect the dump |

Then run the diagnostic, which prints exactly what the reader sees:

```bash
python diagnose.py "Page Name"
```

---

**Replies attributed to the wrong page**

This was a real bug and is fixed — the reader excludes anything inside a conversation link, which is what every left-sidebar row is. If you see it again, the sidebar filter has stopped matching. `python diagnose.py` marks each node `LINK(sidebar)` or not; if sidebar rows are *not* marked, Facebook changed the link structure and `inConversationLink` in `monitor.py` needs updating.

---

**`Could not write to history.csv ([Errno 13] Permission denied)`**

You have the CSV open in Excel, which takes an exclusive lock on Windows. The run continues and **that row is lost** — deliberately, because raising here used to trigger a retry that re-sent the message. Close Excel.

---

**A message was sent twice**

This should no longer be possible; the retry boundary was restructured specifically to prevent it, and `tests/test_retry.py` pins the boundary. If you observe it, that is a genuine regression — check whether anything was added to `_process_page` *above* the "past this line the message has been sent" comment.

---

**"Automation halted" alert**

The circuit breaker fired after `MAX_CONSECUTIVE_FAILURES` (10) consecutive failed cycles. Read `errors.log` for the last error. Common causes: an account checkpoint, an expired session, a sustained network outage, a Messenger redesign.

---

**Statistics reset to zero**

`StatsTracker.load()` resumes from `stats.json`, so this should only happen if the file was deleted, became invalid JSON, or **Reset statistics / Clear everything** was used in the dashboard.

---

**`history.csv` suddenly has far fewer rows**

Check `logs/archive/`. Every in-app clear archives first, so an archive should exist with a matching timestamp. **If there is no archive, it was not the dashboard** — check retention pruning (rows older than `LOG_RETENTION_DAYS` are dropped at startup) or manual/external modification. There is no recovery without a copy.

---

### Dashboard

**Start does nothing / the runner exits immediately**

Check `errors.log` first. Usually a `ProfileLocked` (something else holds the profile) or a config-validation failure. The subprocess's stdout is not captured, which is why `_announce` mirrors operator-facing messages to the log.

---

**Status shows "Stopped" but Chromium is clearly running**

The tracked runner died without cleaning up and something else inherited the browser. `is_running()` verifies PID *and* start time, so it correctly reports that our tracked process is gone. Kill the orphaned Chromium and press Start again.

---

**Stop does not work**

Graceful stop is given 12 seconds before escalation, and identity is re-verified before force-killing. If it persists, kill it by hand:

```powershell
Get-Process python | Where-Object { $_.Path -like "*facebook_automation*" } | Stop-Process -Force
```

Then delete `logs/.runner.pid`.

---

**Charts are empty but history exists**

Press **↻ Refresh** to clear the cache. If it persists, `Timestamp` values may not match `%Y-%m-%d %H:%M:%S` — unparseable rows are dropped by design. Open the CSV and check the first column.

---

**Dark mode leaves parts of the page light**

The sidebar navigation renders in its own iframe and cannot inherit CSS custom properties, so its colours are passed explicitly and its component key is theme-keyed to force a re-mount. If something is still light after a toggle, it is a component that needs the same treatment — see the comments in `ui/components/sidebar.py`.

---

**Port 8501 already in use**

```bash
streamlit run dashboard.py --server.port 8502
```

To find and kill a stale server:

```powershell
Get-NetTCPConnection -LocalPort 8501 | Select-Object OwningProcess
taskkill /F /T /PID <pid>
```

> Be careful: `/T` kills the whole tree. If a running automation was started from that dashboard, it is a child and **will also be killed**.

---

### Notifications

**No sound or desktop toast**

Sound uses `winsound` on Windows and the terminal bell elsewhere. Toasts use `plyer`, which needs a notification daemon on Linux. Both are **best-effort by design** — failures are logged at `DEBUG` and never crash the run. Check with:

```bash
python -c "from plyer import notification; notification.notify(title='Test', message='Works')"
```

Replies are always written to `replies.csv` regardless, so a missed notification is never a lost reply.

---

## FAQ

**Does this need a Facebook Developer app or page access token?**
No. It drives the public Messenger web UI with your own logged-in account. No app review, no tokens, no permissions from the page owner.

**Can I monitor pages I do not own?**
Yes — it sends a message like any customer would. You need an account that can message the page.

**Is this against Facebook's Terms of Service?**
Possibly. Automating an account through the web UI may conflict with Meta's terms, and automated activity can attract rate limiting, checkpoints or restriction. Use an account you are willing to risk. Do not use a personal primary account.

**Will page owners see the messages?**
Yes. These are real messages in a real conversation. Choose questions that read as genuine customer enquiries — the shipped pools are written that way.

**How often should it run?**
The default is hourly (`SEND_INTERVAL=3600`). More frequent than that is aggressive and increases detection risk. For most monitoring, 30–60 minutes is the right range.

**Can it run headless?**
Yes, after logging in once with a display: `FBA_HEADLESS=true`. The first login cannot be headless. Note headless browsers are somewhat easier to fingerprint.

**Can it run on a server?**
With caveats. It needs a display for the first login (or a session directory seeded elsewhere), and desktop notifications will not reach you. See [Deployment](#deployment).

**Does it work with non-English messages?**
Fully. Reply detection uses DOM geometry, not text matching. The shipped pools mix English and Arabic.

**What happens if my internet drops?**
`wait_for_connection` blocks before each page and resumes automatically. Both transitions are logged.

**What if Facebook redesigns Messenger?**
Reply detection will likely start rejecting reads — which is deliberately loud: a `WARNING` per thread and a visible drop to "No reply". Run `python diagnose.py` to see what changed. Sending is more resilient, using four fallback composer selectors.

**Can two people use one dashboard?**
Not safely. There is no authorization model, and only one process can hold the browser profile. It is a single-operator tool.

**Why is the automation not inside Streamlit?**
Streamlit re-executes its whole script on every interaction; an infinite `asyncio` loop would block the UI permanently. Running the loop as a separate process also keeps the visible browser, manual login and desktop notifications working identically whether you started it from a terminal or the dashboard.

**Can I add a page while it is running?**
Yes. Edit `pages.csv` (or use the Pages screen) and save. The runner re-reads both input files at the start of every cycle. An invalid edit is rejected and the previous config stays live.

**Why does a page show "Down" when I know its bot works?**
Two consecutive sends got no reply within `WAIT_REPLY`. Either the bot is genuinely slow (raise `FBA_WAIT_REPLY`), or reply detection is rejecting the read (check `errors.log` and run `diagnose.py`).

**Where do deleted logs go?**
`logs/archive/`, with a timestamped filename. The success message names the file, and the Settings screen lists all archives. Nothing prunes that directory — clean it up yourself.

**Is my Facebook password stored anywhere?**
No. You type it into a real browser window; the application never sees it. Only session cookies are persisted, in `session/`.

**Can I use this for Instagram?**
Yes. Paste an `https://www.instagram.com/direct/t/<id>` link into `pages.csv` and it is monitored alongside your Messenger targets — same cycle, same browser, same dashboard. The platform is inferred from the URL host, so there is no extra column and no migration. You will be prompted once for an Instagram login, because it is a separate account from Facebook. See [Monitoring Instagram](#monitoring-instagram).

**Why is `pages.csv` gitignored but `pages.example.csv` tracked?**
Your target list identifies real client conversations. The example is a template.

---

## How It Stays Reliable

A short summary of the properties that matter most, and why each exists. Every one of these came from something that actually broke.

| Property | Mechanism | The failure it prevents |
|---|---|---|
| **Never sends twice** | Only open-and-send is retried; loggers swallow `OSError` | A locked CSV re-sent the same message up to 3× to real client pages |
| **Never loses a reply** | No deduplication; `replies.csv` written first; counters incremented unconditionally | 36 of 109 real replies vanished from both the log and the statistics |
| **Never fabricates a reply** | The reader rejects untrustworthy reads with a `WARNING` | A layout change would have written page chrome into the reply log as if a bot had said it |
| **Never mis-attributes a reply** | Sidebar rows (inside conversation links) excluded from the read | MSA's tuition answer surfaced as a B.well reply |
| **Never corrupts the browser profile** | Kernel advisory lock, auto-released by the OS | Concurrent use forced a full re-login through 2FA |
| **Never kills the wrong process** | PID **and** start time verified, re-verified before escalation | A recycled PID meant Stop could kill an unrelated process tree |
| **Never spams alerts** | Transitions only, one per outage | One alert per cycle made the stream noise, which is the same as no alerting |
| **Never grinds forever** | Exponential backoff + circuit breaker | A checkpointed account retried endlessly, one screenshot per attempt |
| **Never fills the disk** | Screenshot count cap; log age cap | Unattended failure could exhaust the disk |
| **Never loses config on a bad edit** | Validate before overwrite; reject and keep the previous good config | A truncated `messages.txt` crashed the next start, after the good content was gone |
| **Never leaks credentials in a bundle** | Allowlist packaging; archive formats gitignored | A 315 MB zip at the repo root contained live session cookies and Chromium's password store |
| **Never visits an arbitrary origin** | https + host allowlist before `page.goto` | An operator-editable CSV could point an authenticated browser anywhere |
| **Never loses history to a click** | Archive before truncate | Conversation content that exists nowhere else, one confirmation away from gone |
| **Never shows a torn file** | Atomic temp-file-plus-rename everywhere | A crash mid-write left a truncated file the reader swallowed as "empty" |

---

## Future Improvements

Ordered by value, with the real trade-offs attached.

### High value

**1. Test the in-page JavaScript.** The single largest coverage gap. `_READ_BUBBLES_JS` is the most fragile and most consequential code in the project, and it is untested. A Playwright test against a *static HTML fixture* reproducing Messenger's structure would catch geometry regressions without needing Facebook. Effort: medium. Value: high.

**2. A durable alert channel.** Desktop notifications require someone at the machine. Email, Slack or a webhook would make overnight and remote monitoring actually work — and would unblock containerised deployment, which currently cannot alert at all. Effort: low. Value: high.

**3. Concurrent page processing.** Cycle time is linear in page count. Two or three browser contexts would cut it proportionally. **Caveat:** parallel sends from one account are more detectable, and it multiplies memory. Gate it behind a `FBA_CONCURRENCY` setting defaulting to 1. Effort: medium. Value: high above ~20 pages.

### Medium value

**4. SQLite instead of CSV.** Indexed queries, no full-file scans, transactional writes, and no Excel-lock class of failure. **Caveat:** loses the "just open it in Excel" property, which operators genuinely use. Worth it beyond tens of thousands of rows.

**5. Selector self-healing.** When the composer selectors all fail, capture the DOM and log a candidate list, so recovering from a Messenger redesign is diagnosis-then-edit rather than reverse-engineering from scratch.

**6. Per-page schedules.** `pages.csv` could carry an interval column, so a high-value page is checked every 15 minutes and a low-value one daily.

**7. Reply *content* validation.** Currently any reply counts as healthy. A bot answering "I don't understand" to every question is technically replying but functionally broken. An expected-keyword column would catch that.

**8. Historical health timeline.** An uptime-strip chart per page (green/amber/red per cycle) would make intermittent failures obvious at a glance in a way the current point-in-time health cannot.

### Lower value / larger effort

**9. Multi-account support.** Distribute pages across several Facebook accounts to reduce per-account activity and detection risk. Needs profile isolation per account.

**10. Dashboard authorization.** Roles, so a viewer can read analytics without being able to start processes or delete data.

**11. Encryption at rest** for `session/` and the conversation logs.

**12. WhatsApp Business support** as a third platform. The adapter seam already exists (`platforms.py`); WhatsApp Web would need one `Platform` entry plus a login flow, since it authenticates by QR rather than by password.

**13. Export.** PDF or scheduled email reports for client-facing uptime summaries.

**14. A CI workflow.** The suite is already CI-ready; a workflow file is ~15 lines (see [Deployment](#deployment)).

### Known inconsistency worth cleaning up

`pyproject.toml` declares `version = "1.1.0"` while `dashboard.APP_VERSION` is `"1.2.0"`. They should be a single source — read the version from package metadata, or have `pyproject.toml` be the only place it is written.

---

## Contributing

### Setup

```bash
git clone <repo> && cd BotChecker/facebook_automation
python -m venv .venv && source .venv/bin/activate   # or .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium
python -m pytest tests/ -q                          # expect 195 passed
```

### Workflow

1. Branch from `main`: `git checkout -b fix/duplicate-send-on-timeout`
2. **Write the failing test first.** Almost every test in this suite exists because a specific bug reached production; that is the pattern to follow.
3. Make the change.
4. `python -m pytest tests/ -q` — all 195 must pass.
5. Commit with a message explaining *why*, not what.
6. Open a PR describing the failure mode, the fix, and the trade-offs.

### Code style

- **Line length 100**, `ruff`, target `py310` (configured in `pyproject.toml`)
- `from __future__ import annotations` at the top of every module
- Type hints on every public function
- **Docstrings explain *why*, not *what*.** This is the strongest convention in the codebase. Compare:

  ```python
  # Not this:
  def _append(self, row):
      """Append a row to the CSV."""

  # This:
  def _append(self, row) -> bool:
      """Append *row*; return ``False`` (and log) if the file could not be written.

      A locked file - the common case is the operator having the CSV open in
      Excel, which takes an exclusive lock on Windows - must not propagate an
      exception into the caller's retry boundary.
      """
  ```

  If a future maintainer might reasonably "simplify" your code back into a bug, the comment explaining why it is shaped that way is the most valuable thing you can write.

### Architecture rules

1. `ui/` never imports orchestration; `service.py` never imports `ui/`. One direction.
2. `ui/analytics.py` imports **no** Streamlit and **no** Plotly. That is what keeps it testable.
3. `rotation.py` and `health.py` stay pure — no I/O.
4. All constants go in `config.py` with an `FBA_` override. No magic numbers anywhere else.
5. All colours come from `ui/theme.py`. No hex values in components.
6. Nothing goes below the "past this line the message has been sent" comment in `_process_page` unless it is genuinely safe to run exactly once.

### Testing rules

- Every filesystem-touching test redirects `config` paths into `tmp_path`. Never touch the real `session/`, `logs/` or `data/`.
- Fake the Playwright surface; do not require a browser.
- Test the *contract*, not the implementation.
- When you fix a bug, the test's name should describe the bug: `test_locked_history_does_not_trigger_a_second_send`.

### Areas that most need help

1. In-page JavaScript testing (see [Future Improvements](#future-improvements))
2. A durable alert channel
3. macOS and Linux verification — the project has been exercised most heavily on Windows
4. Reply-content validation

---

## License

**No license file is currently present in this repository.**

Without one, default copyright applies: the work is proprietary and no rights to use, copy, modify or distribute are granted. If this is intended to be open source, add a `LICENSE` file. MIT is the conventional choice for a project of this shape:

```
MIT License

Copyright (c) 2026 <copyright holder>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Also note: this tool automates a Facebook account. Whatever license you choose, users remain responsible for compliance with Meta's Terms of Service and with data-protection obligations for the conversation content it stores.

---

<div align="center">

**BotChecker** — because a chatbot that stopped answering does not send you an error.

</div>
