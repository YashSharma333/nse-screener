# New frontend and API: design

Date: 2026-12-09 · Status: approved 2026-12-09 · Roadmap item: N-3 · Replaces the Streamlit page

## 1. Why

Streamlit is heavy on a 1 GB server, reruns the whole page on every click and limits what we can
build (charts, a condition builder, backtest screens). We want a fast page that is easy to use and
a backend that does only the real work.

**Goals**
- The same features as today's scanner page, but faster and easier to understand.
- The backend runs only the work that needs the cache or the engine. Everything else runs in the browser.
- The server stays light: no Node process on the server.
- A visual rule builder (roadmap P11, brought into this project) that offers only what the engine can run.
- Room to grow: backtest screens (P8) come later.

**Non-goals (for now)**
- Logins or user accounts. The app stays read-only behind the tunnel (decision 27).
- Saving conditions on the server. Your own scans ("My scans") are kept in the browser. Library scans come from `strategies/library/` and change only by commit.
- Live or intraday prices.

**Anti-goals (a failure even if it works)**
- Any screen that shows "0 matches" without saying why.
- Moving engine logic into JavaScript, so that the browser and the backtest could disagree.
- The server running out of memory during a scan.

## 2. FastAPI in plain words

FastAPI is a small Python library that turns Python functions into web addresses (URLs).

- You write `def run_scan(condition): ...` and add `@app.post("/api/scan")` above it.
- The browser sends JSON and gets JSON back.
- It checks the input for you. Bad JSON gets a clear error, not a crash.
- It writes the API documentation for you: open `/api/docs` and you can try every call in the browser.
- It runs as one small process called `uvicorn`, next to nginx, much lighter than Streamlit.
- It is Python, so it imports our existing engine (`src/conditions`, `cache_reader`) as it is.
  The scan logic is not rewritten.

## 3. Stack: what we picked and why

**Picked: React + Vite + TypeScript.** You confirmed on 2026-12-09 that having Next.js on your CV
no longer matters. This changes decision 26, which gets updated in the first PR.

| Option | Good | Bad for this app | Verdict |
|---|---|---|---|
| **React + Vite** | Simplest React setup. The build is plain files that nginx serves. Fast dev server. The largest set of libraries for tables and charts. | Less of a "brand name" than Next.js. | **Picked** |
| Next.js (static export) | Well known, good for a CV. | Its main strengths (server pages, SEO, image server) are switched off in static export. Extra rules and errors for no gain. | Not needed |
| SvelteKit | Small and fast, nice to write. | Fewer ready-made table and chart parts, so more is built by hand. | No |
| HTMX + server templates | No JavaScript build. | Pushes filters, sorting and charts back to the server, which is what we are trying to avoid. | No |
| Keep Streamlit | Already works. | Heavy, reruns everything, hard to grow. | Being replaced |

**Libraries (frontend)**
- **TanStack Table:** results table with sort, filter, column choice and virtual scrolling.
- **TanStack Query:** calls the API, caches answers, shows loading and error states.
- **Tailwind CSS + shadcn/ui:** clean, accessible buttons, dialogs, chips and drawers. Light and dark themes.
- **TradingView Lightweight Charts:** candlestick and volume charts (small, free, fast).
- **React Router:** a few pages with shareable URLs.
- **openapi-typescript:** generates TypeScript types from FastAPI's schema, so the frontend and backend cannot drift apart.
- **Vitest** for unit tests and **Playwright** for one end-to-end test of "run a scan, open a stock".

## 4. Who does what: backend vs frontend

The rule: **if it needs the cache or must match the backtest, it is backend. If it only reshapes
data that is already on the screen, it is frontend.**

| Work | Where | Why |
|---|---|---|
| Run a scan over every stock | Backend | Needs the 1.3M-row cache and the engine. Must match backtests. |
| Count how many stocks pass each group and each rule, per series | Backend | Done during the scan anyway. Explains a "0 matches" result. |
| % Change for each match (close vs the previous close) | Backend | Needs yesterday's close from the cache. Returned with each match. |
| Last match count shown on each scan card | Backend | Read from the nightly pre-run (N-2b). No scan is run when the page opens. |
| Check and describe a condition in plain English | Backend | `describe()` and `parse_condition()` already exist. One source of truth. |
| Stock price history and indicators for the chart | Backend | Reads the cache. |
| "Why did it match": pass or fail per part | Backend | Uses the engine. |
| One scan at a time, 120 s time limit | Backend | Protects the 1 GB server (decision 27). |
| **Series and market-cap filters** | **Frontend** | The scan returns matches for every series, so changing the filter is instant with no rescan. |
| Sorting, searching and hiding columns | Frontend | Data is already loaded. |
| CSV and JSON download | Frontend | Built from the table in the browser. |
| Switching groups or rules on and off, All/Any switch | Frontend | Only edits the condition JSON. The backend runs it. |
| My scans: copy, edit, rename, delete, download and import JSON | Frontend | Kept in the browser (localStorage). The server stays read-only. |
| Searching the scan cards | Frontend | Only a few scans; already loaded. |
| What the "+" menu may offer (catalog) | Backend | Generated from the engine, so it can never offer something that can't run. |
| Checking a rule tree and its plain-English lines while you edit | Backend | `parse_condition()` and `describe()` already exist. Reads no market data. |
| Building, editing, copying, pasting, reordering and undoing rules | Frontend | Only edits the tree in the browser. |
| Watchlist, recent scans, last-used settings | Frontend | Stored in the browser (localStorage). No accounts. |
| Theme, layout, number formatting (₹, crore, %) | Frontend | Display only. |

## 5. API: the endpoints

All live under `/api`, return JSON and are read-only.

| Call | Does | Notes |
|---|---|---|
| `GET /api/health` | Says whether the API is up and how fresh the data is | For the uptime alert |
| `GET /api/meta` | Data date, the series codes with their plain-English labels, the time limit and the settings the page needs | Reads only the small meta file, never the Parquet cache (decision 30: opening the page reads no Parquet) |
| `GET /api/scans` | Library scans, each with its name, description, grouped rules in plain English and its last match count | The count comes from the nightly pre-run when it exists |
| `GET /api/catalog` | Everything the rule builder may offer: fields, indicators with their numbers and defaults, math, functions, operators and stored indexes | Generated from the engine, so the menu never offers something the engine can't run |
| `POST /api/conditions/check` | Checks a condition tree and returns a plain-English line for each part, or a clear error pointing at the broken part | Called while you edit; reads no market data |
| `POST /api/scan` | Runs a condition on the newest day | Returns all matches in **every series** with their values and % change, the time taken, the pass counts per group, rule and series, and how many stocks each series had that day (so the page can say "2 of 383 SME stocks pass") |
| `GET /api/stocks/{symbol}?days=250` | Price and volume history plus key indicators | For the chart and the facts panel. With `days=63` it serves the small hover chart. |
| `POST /api/explain` | `{symbol, condition}`: each part, pass or fail, with the values | "Why it matched" |

**Busy and slow scans**
- A second scan while one is running gets `429 busy`. The page says "Another scan is running, trying again…" and retries.
- A scan over 120 s gets `408` with today's message.
- Results are cached by (condition, data version), as they are today, so repeating a scan is instant.

**Read-only rule:** the API code lives in `api/` and may not import `src.db`, `src.ingestion` or
`src.etl`. The existing test is extended to cover `api/`.

## 6. Architecture after the change

```
                         ┌──────────────── Your laptop / CI ─────────────────┐
                         │  web/ (React + Vite + TS)  ── npm run build ──▶ dist/  │
                         │  openapi-typescript ◀── /api/openapi.json (types)      │
                         └───────────────────────────┬────────────────────────┘
                                                     │ copy dist/ (rsync)
Browser (phone / laptop)                             ▼
   │  HTTPS                   ┌──────────────────── Server (1 GB) ─────────────────────┐
   ▼                          │                                                         │
Public tunnel ───────────────▶│  nginx                                                  │
                              │   ├─ /        → static files (dist/)  — no Node running │
                              │   └─ /api/*   → uvicorn 127.0.0.1:8000                  │
                              │                     │                                   │
                              │               FastAPI (api/)  — read-only               │
                              │                ├─ one-scan-at-a-time lock, 120 s limit  │
                              │                ├─ result cache (condition + data version)│
                              │                └─ imports src/conditions, cache_reader  │
                              │                     │ reads (streamed in batches)       │
                              │                     ▼                                   │
                              │          data/ indicators.parquet + meta                │
                              │                     ▲ writes                            │
                              │   nightly job 23:59 (systemd timer), runs alongside:    │
                              │   NSE files → MySQL → adjusted prices → cache (atomic   │
                              │   swap) → health check. The API is never stopped: a new │
                              │   cache file just makes its result cache start afresh.  │
                              └─────────────────────────────────────────────────────────┘
```

**Data flow for one scan**
1. The page loads. Static files come from nginx. The page calls `/api/meta` and `/api/scans`.
2. You pick a scan and press **Run**. The browser sends the condition JSON to `POST /api/scan`.
3. FastAPI takes the lock, streams the cache in batches, keeps only the matches and returns them with the pass counts.
4. The browser shows the table. Series and market-cap filters, sorting and search run in the browser.
5. You click a stock. The browser calls `/api/stocks/{symbol}` and `/api/explain`, and the drawer shows the chart and the checklist.

**Repository layout**
```
api/            FastAPI app: main.py, routes/, schemas.py (Pydantic), deps.py (lock, cache)
web/            React app: src/pages, src/components, src/api (generated types + hooks)
deploy/nginx/   site.conf: / → web/dist, /api → 127.0.0.1:8000
deploy/systemd/ nse-api.service (replaces nse-dashboard.service)
ui/             Streamlit: deleted in the last step
```

## 7. Screens (human-friendly design)

The layout follows the two references you gave: a **dashboard** with a list of scans and a
**screener page** with grouped rules above a results table. **We only show what we have.**

| Kept from the reference | Dropped (we don't have it) |
|---|---|
| Header with the app name and a theme switch (light, dark, system) | Logo branding, notifications, the user menu and profile |
| A message strip for success, warning and error | Subscription, support, "What's new" |
| Sidebar: **Scans**, **Watchlist** | Alerts, Xpress indicators |
| Scan cards with a rules preview and Run / Edit / Copy / Delete | "Paste stocks" modal, likes, public/private visibility, ads |
| Screener: the header, numbered rule groups with on/off switches, the results table, a small chart when you hover a symbol | Segment selector (cash is the only segment we have) |
| A place for a backtest section | The backtest itself: hidden until the engine exists (P8) |

Principles:
- Use plain words.
- Never show a bare "0".
- Every action answers quickly.
- Works on a phone (the sidebar becomes a bottom bar).

### 7.1 App frame (every page)

```
+------------------------------------------------------------------------------+
| NSE Screener          Data as of Tue 8 Dec 2026 ● fresh        [☀/☾/Auto]    |
+------------------------------------------------------------------------------+
| [Message strip: "Scan finished in 8.2 s" / "Another scan is running…"]       |
+--------------+---------------------------------------------------------------+
| ▸ Scans      |  page content                                                 |
|   Watchlist  |                                                               |
+--------------+---------------------------------------------------------------+
```

- The data date turns amber when the data is older than the last trading day, and red when the nightly job failed. It comes from `/api/health`.
- Messages appear as short toasts in the strip and never show a stack trace.

### 7.2 Dashboard: My Scans (`/`)

```
+----------------------------------------------------------------------------+
| My Scans                         [+ New scan]   [🔍 Search scans…]         |
+----------------------------------------------------------------------------+
| ▾ Swing Momentum 2R                                 Library · 42 on 8 Dec  |
|   Stock passes ALL of:                                                     |
|   1. Trend          EMA(20) > SMA(50) · SMA(50) > SMA(200)                 |
|   2. Volume         20-day avg volume > 2,50,000                           |
|   3. Returns        6-month return > 20%   (1 rule off)                    |
|   [Run]  [Copy]  [Download JSON]                                           |
+----------------------------------------------------------------------------+
| ▸ My copy of Swing Momentum (edited)                 Mine · not run yet    |
|   [Run]  [Edit]  [Copy]  [Delete]  [Download JSON]                         |
+----------------------------------------------------------------------------+
| ▸ RSI Momentum Swing Trail                          Library · 17 on 8 Dec  |
+----------------------------------------------------------------------------+
```

There are two kinds of scans:
- **Library scans** are the strategy files in `strategies/library/`, served by the API. They are read-only on the page: **Run**, **Copy** and **Download** only.
- **My scans** are copies you made, kept in this browser. They can be edited and deleted. To make one a library scan, download its JSON and commit it.
- This keeps the public, login-free server read-only (decisions 19 and 27).

Each card:
- shows the rules in plain English, grouped and numbered, with switched-off rules counted
- shows the last match count when the nightly job has already run that scan (N-2b); otherwise "not run yet"
- has a search box that filters cards by name or rule text.

With only a few scans there is no pagination; a "Show more" button appears after 20.

**+ New scan** opens the screener with an empty scan. Rules are added with the "+" builder (7.3a).

### 7.3 Screener page (`/scan/:id`)

```
+----------------------------------------------------------------------------+
| Swing Momentum 2R                              Library   [Copy] [JSON ↓]   |
| Fast momentum swing with 4% stop…               (description, one line)    |
+----------------------------------------------------------------------------+
| Stock passes [ all ▾ ] of the groups below                                 |
|                                                                            |
| 1. Trend                                     ● on      ✓ 1,284 pass        |
|    ● EMA(20) > SMA(50)                                 ✓ 1,610             |
|    ● SMA(50) > SMA(200)                                ✓ 1,402             |
|    ○ EMA(10) > EMA(20)                     (off)                           |
| 2. Volume                                    ● on      ✓ 1,031 pass        |
|    ● 20-day avg volume > 2,50,000                      ⚠ SM 2 · ST 0       |
| 3. Returns                                   ● on      ✓ 640 pass         |
|    ● 6-month return > 20%                                                  |
|                                                                            |
| Universe: Series [EQ 38] [BE 3] [BZ 1] [SM 0] [ST 0]   Mcap ≥ [____] ₹ cr  |
|                                               [ Run scan ]  [Edit as JSON] |
+----------------------------------------------------------------------------+
| 42 matches · 3,101 stocks scanned · 8.2 s · 8 Dec 2026                     |
| 🔍 symbol   [Columns ▾]  [Download CSV]                                    |
| Symbol ⓘ | Series | Close  | % Change | RS  | 6M ret | Mcap ₹ cr          |
| ABC      | EQ     | 412.50 |  +2.45%  | 87  | 31.0%  | 5,210              |
|  └ hover: small 3-month chart pops up next to the symbol                   |
+----------------------------------------------------------------------------+
| (Backtest — appears here once P8 is built)                                 |
+----------------------------------------------------------------------------+
```

- **Groups and rules work like the reference.**
  - Each group has a name and an on/off switch.
  - Each rule has its own switch.
  - Switching changes only the scan you are looking at. For a library scan, a "Save as my scan" button appears.
- **Pass counts.** After a run, every group and rule shows how many stocks pass it, with a warning when a series drops to 0. The empty state says why, for example: *"No SM or ST stocks pass '20-day avg volume > 2,50,000'. SME stocks trade in lots, so their volume is low. Switch this rule off to include them."*
- **Universe filters** (Series chips with counts and minimum market cap) apply in the browser at once, with no rescan.
- **Results table**
  - % Change is green above 0 and red below 0.
  - The value columns come from the scan's rules.
  - You can choose columns and download a CSV.
  - Hovering a symbol shows a small chart: the last 3 months, loaded after a short pause and then kept.
  - Clicking a row opens the stock drawer (7.4).
- **While a scan runs:** a progress bar, the elapsed time and a Cancel button. "Busy" and "too slow" show as friendly messages.
- **URL:** it holds the scan and the filters, so a result can be bookmarked.

### 7.3a Rule builder (the "+" button)

Each rule is edited in place, as one line of clickable words, as in the reference you showed. There
is no JSON typing: "Edit as JSON" stays only as an advanced option.

**How the reference page works (seen on 2026-12-09, read-only)**
- **The scan is a tree.** "Stock passes all of the below filters" is a group. A group holds rules and smaller groups, nested as deep as you like.
- **Every word in a rule is a button.**
  - The field (Close), the timeframe and offset (Daily, 1 day ago, 252 days ago, n days ago) and the operator (Greater than…) each open a short menu.
  - The number opens an edit box.
  - An indicator's numbers (`Sma(Close, 50)`) are also editable.
  - The ⇄ icon next to a value switches it to an index's value (NIFTY500's Close).
- **Buttons at the end of every rule and group:**
  - 💬 add a note
  - copy to the clipboard
  - duplicate
  - **on/off switch**
  - 🐞 debug: what % of stocks pass this rule
  - ✕ delete
- **Group-only buttons:** collapse, and a second button next to "+" that pastes copied rules or groups. Hovering a rule shows an **Explain** pill with the rule in plain words.
- **"+" opens a search box** with sections: Measures (sub-group, number), Stock attributes, Math functions, Indicators, Fundamentals, Order book and others. You can also insert another saved scan as a group.
- **How it reaches the server:** the page keeps the tree in the browser. On Run it turns the tree into a text formula (visible as the "Clause" column on the dashboard) and posts it to `/screener/process`. The backtest is a separate call.

**Ours works the same way, with one simpler step:** the browser keeps our condition tree (the
same JSON as the strategy files) and posts it to `POST /api/scan` as it is. The backend checks it
with the existing Pydantic models. There is no text formula and no extra parser, so the scan
the page runs and the backtest always read the same tree.

```
 Stock passes [all ▾] of:                                    💬 ⧉ ⎘ ●on 🐞 ✕
 ├─ Daily Close  [Greater than ▾]  Sma( Close ,[50])          💬 ⧉ ⎘ ●on ✓1,402 ✕
 │     “Today's close is above its 50-day simple average”      ← plain-English line
 ├─ ▾ Group: Trend [all ▾]                                    💬 ⧉ ⎘ ●on ✓1,284 ✕
 │   ├─ Ema(Close,[20]) [>] Sma(Close,[50])                   …
 │   └─ [+]  [paste]
 └─ [+]  [paste]
        ┌────────────────────────────────────────────┐
        │ 🔍 Search: rsi, close, max…                │
        │ ★ Favourites                               │
        │ Build    Group · Number · Saved scan…      │
        │ Price    Open High Low Close Volume Mcap   │
        │ Index    NIFTY 500 … (open/high/low/close) │
        │ Indicat. SMA EMA WMA RSI MACD Bollinger    │
        │          ATR True range Volatility %Change │
        │ Math     Max Min Sum Mean Count (n days)   │
        │          Abs Sqrt Log Log10 Round Floor…   │
        └────────────────────────────────────────────┘
```

**What the "+" menu offers: only what our engine can run.** The menu is built from a new
`GET /api/catalog`, which the backend generates from the engine itself (the node types, the
indicator registry and its parameters, the stored indexes). Anything the engine cannot run cannot
be shown.

| Reference menu | Ours | Notes |
|---|---|---|
| Sub-filter/group, Number | ✓ | Groups also offer "exactly one" and "at least two" |
| Open, High, Low, Close, Volume, Market cap | ✓ | Each with "n days ago" |
| % Change | ✓ | `percent_change(length)` |
| Index prices (⇄ "relative symbol") | ✓ | Only the indexes in our benchmarks file, listed by the catalog |
| SMA, EMA, WMA, RSI | ✓ | Editable length and source |
| MACD line / signal / histogram | ✓ | `macd` output |
| Bollinger upper / middle / lower | ✓ | `bollinger_bands` output |
| ATR, True range | ✓ | Plus Volatility (ours) |
| Max, Min, Count over n days | ✓ | Plus Sum and Mean |
| Abs and other single-value functions | ✓ | sqrt, log, log10, floor, ceil, round, square |
| + − × ÷, brackets | ✓ | Brackets come from nesting. The line shows them where needed. |
| = ≠ > ≥ < ≤, crossed above / below | ✓ | |
| Daily timeframe, n days ago | ✓ | |
| Insert a saved scan as a group | ✓ | Library scans and My scans |
| Intraday, weekly, monthly candles | ✗ | We have end-of-day data only |
| VWAP, Heikin-Ashi, HL2/HLC3/OHLC4, F&O lot size | ✗ | VWAP is roadmap N-4 |
| Symbol, Industry, Sector, Market-cap name | ✗ | We don't store these |
| Greatest/Least, Pivots, Supertrend, Ichimoku, ADX, Stochastic, Aroon… | ✗ | Each could be added to the engine later; it then shows up in the menu by itself |
| Fundamentals, order book, trade book, group functions | ✗ | No data |
| Paste scan URL, Magic filters (AI), Draw a pattern | ✗ | |

**Our buttons on each rule and group**

| Button | Ours | Where it runs |
|---|---|---|
| On/off switch | ✓ | Saved in the tree as `enabled` (engine change). A rule that is off is greyed out and skipped. |
| 💬 Note | ✓ | Saved in the tree as `note` (engine change). It is shown under the rule. |
| Copy / paste | ✓ | Browser clipboard, as JSON, so a rule can move between scans |
| Duplicate, delete, collapse, drag to reorder | ✓ | Browser |
| 🐞 Debug: how many pass | ✓ | Shown on every rule and group after each scan. The counts come back with `/api/scan`, so no extra button is needed. |
| Explain | ✓ | A plain-English line under each rule, from `describe()`, returned by `/api/conditions/check` |
| Group name | ✓ | Saved as `label` (engine change) |

**While you edit**
- Each edit sends the tree to `POST /api/conditions/check` after a short pause (about 400 ms). That call is cheap: it reads no market data.
- The reply marks each wrong part with a red outline and a plain message, for example "RSI length must be 2 or more", and refreshes the plain-English lines.
- **Run scan** is disabled until the check passes.
- Undo and redo (Ctrl+Z, Ctrl+Y) work in the browser.
- Leaving with unsaved edits asks "Save as my scan?".

### 7.4 Stock drawer (click a row) and stock page (`/stock/ABC`)

```
+ ABC Ltd · EQ · ₹412.50 ▲2.45% ─────────────────── [Open full page] [✕] +
| [ candlestick chart, 1 year · 50/200-day averages · volume bars ]       |
| 1M  3M  6M  1Y  All                                                     |
| Why it matched (by group)           Key facts                           |
| 1. Trend   ✓ EMA20 401 > SMA50 388  52-week high 455 · low 280          |
| 2. Volume  ✓ 3.1 L > 2.5 L          Mcap ₹5,210 cr                      |
| 3. Returns ✓ 31% > 20%                                                  |
| [☆ Add to watchlist]                                                    |
+-------------------------------------------------------------------------+
```

- The ↑ and ↓ keys move between rows, and the drawer follows.

### 7.5 Watchlist (`/watchlist`)

- Symbols starred from the drawer, kept in the browser.
- Each shows the latest close and % change. Hover it for the small chart; click it for the drawer.

### 7.6 Later (not in this project)

- **Backtest section (P8):** goes in the slot at the bottom of the screener.

## 8. Memory and speed on the 1 GB server

- One uvicorn worker. Scans run in a thread, one at a time (a lock).
- The batch streaming of the cache is unchanged (decisions 30 to 32).
- There is no Node on the server. nginx serves the built files with gzip and long cache headers on the hashed file names.
- The API is never stopped for the nightly job (decision 32: the page and the job run together). It
  runs as a systemd service with the same limits Streamlit has today: protected from reclaim up to
  150 MB, slowed above 400 MB, restarted at 650 MB, a 10 s stop limit, `MALLOC_ARENA_MAX=2` and
  Arrow's system allocator. The nightly job swaps the cache file atomically, so a running scan keeps
  reading the old file and the next scan sees the new one (the result cache is keyed by the file's
  modified time and the meta file's hash, as today).
- Opening the page reads no Parquet from the indicator cache: `/health`, `/meta`, `/scans` and
  `/conditions/check` never open it, and `/catalog` reads only the small benchmarks file. A test
  refuses any Parquet read on those calls, like `tests/test_ui_pages.py` does for the page today.
- Saved scans run right after the nightly update (roadmap N-2b) is a separate job. It writes the
  counts that `/api/scans` shows as "last match count".
- Expected: the API at rest uses less memory than Streamlit. This must be measured, not assumed:
  the peak RSS of a saved scan is recorded in the PR (as for decision 32).

## 9. How we get there (one PR each)

1. **Docs:** update decision 26 to "React + Vite static build over a FastAPI JSON API", and update ROADMAP N-3.
2. **Engine: group names, on/off rules and notes.** Add an optional `label` to groups, and an optional
   `enabled` (default on) and `note` to every true/false part. A part that is off is skipped everywhere:
   scans, `explain` and backtests, so all three agree. `describe()` shows labels and marks parts that are off.
   This is backward compatible, because existing files mean the same thing. Tests cover all of it.
   Give the three library scans group names.
3. **API:** `api/` with the endpoints in section 5, the lock and time limit, the result cache and the
   pass counts per part and series. Tests with FastAPI's test client on the existing fake cache.
   Extend the read-only import test.
4. **Web scaffold and dashboard:** Vite, Tailwind, shadcn, generated types, an API client, the app frame (7.1) and the My Scans dashboard (7.2), including My scans in the browser.
5. **Screener page:** grouped rules with switches, pass counts, Universe filters, the results table with % change and the hover chart, CSV download, the "why 0" messages (7.3).
5b. **Rule builder:** `/api/catalog`, the "+" menu, clickable words, notes, copy/paste/duplicate, live checking, undo (7.3a). It may be split into two PRs: editing existing rules first, then adding new ones.
6. **Stock drawer and page, watchlist** (7.4, 7.5).
7. **Deploy:** `nse-api.service` with a `nse-api.service.d/override.conf` that copies the memory settings of `nse-dashboard` (decision 32), the nginx `/` and `/api` routes, a build-and-rsync script, and the deploy notes in `deploy/README.md`. The nightly job is not changed. Run it next to Streamlit for a few days; the two processes have separate scan locks, so do not scan in both at once (about 230 MB each).
8. **Remove Streamlit:** delete `ui/`, `nse-dashboard.service` and the Streamlit pin, and update the README and ARCHITECTURE.

## 10. Left to the builder

- Exact folder names inside `web/src`, the component structure and the styling details.
- Whether `/api/meta` series counts come from the meta file or a quick cache read. Use whichever costs less memory.
- How the pass counts per part are collected inside `scan.py`, as long as the scan stays as fast and as light (measure it).
- The retry timing for `429 busy`.
- These defaults, which are my calls and can be changed:
  - The default chart range is 1 year.
  - The default Series selection stays EQ only, as in `SCAN_DEFAULT_SERIES`.
  - The watchlist is kept in the browser only.
  - My scans are kept in the browser only. Clearing the browser data loses them, so the page offers "Download all" as a backup.
  - The hover chart covers 3 months and appears after a short pause (about 300 ms) so it does not flicker.
  - There is no pagination until there are more than 20 scans.
  - The backtest slot stays hidden until P8.

## 11. Open item from the Series check (not part of this project)

- The Series filter itself works. Saved scans show 0 SM or ST stocks because of their
  "20-day average volume > 2,50,000" part. The screener page (section 7.3) makes this visible.
- A lower threshold for SME stocks is a separate small change, if you want it.
- "Swing Momentum 2R" seems to have 252 and 180 swapped in its return formula. This should be checked separately.
