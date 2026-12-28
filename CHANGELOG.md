# Changelog

Notable changes to the project, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project has no version numbers yet,
so entries are grouped by period and point to their pull requests. The reasons behind the larger
changes are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Unreleased

### Fixed
- web/rules: **Dynamic nested indicator sources & Bracket option** (`fix/dynamic-nested-operands`): enabled `Switch to another type…` inside indicator source menus (e.g. inside `WMA(Close, 21)`) so any operand — including nested indicators like `WMA(RSI(Close, 9), 21)` — can be selected; added `Bracket ( … )` to `OperandPicker` under `Math`; and rendered parentheses around nested `MathNode` expressions.

### Added
- api/db: **Saved strategy presets per user** (`feat/saved-strategy-presets`): added migration `017` (`user_strategies` table), `nse_web` SQL grants, and login-gated `GET/POST /api/my-strategies`, `PATCH/DELETE /api/my-strategies/{id}`, and `POST /api/my-strategies/{id}/duplicate` with strict per-user isolation.
- web/backtest: **Trade chart stop-loss & level overlays** (`feat/trade-chart-stop-overlay`): opening a trade from `/backtests/:id` draws horizontal Entry, Initial SL, Partial exit, and Exit price lines on the Lightweight Charts candlestick chart alongside a compact legend strip.
- web: **Server-synced watchlist** (`feat/watchlist-api-sync`): added `<WatchlistSync />` wired to `GET/POST/DELETE /api/watchlist` while signed in, merging any local-only symbols on sign-in and keeping `localStorage` as the guest fallback. Shows a subtle `Synced to your account` status on `/watchlist`.

### Removed
- Streamlit: the old scanner page (`ui/`, `scripts/run_app.sh`, `.streamlit/`, the `nse-dashboard` unit and the `/classic/` route in the nginx example) and the `streamlit` and `plotly` pins. The web app and the API replace it ([decision 37](docs/DECISIONS.md)). On the server: [deploy/README.md](deploy/README.md#streamlit-is-removed).

### Changed
- web: **Rule Builder dynamic operands & clean drafts** (`fix/rule-builder-dynamic-operands`): wrapped numeric operands as `Number(0)` (click value to edit, click `Number` to switch operand type); added cross-category `OperandPicker` (`Number`, `Price`, `Index`, `Indicators`, `Math`) so any operand can switch outside its category; new scans and new sub-groups now start empty instead of inserting `Daily Close > 0`; and edits on `/scan/new` stay in memory until the user explicitly clicks Save (no auto-saved `Untitled scan`).
- web/conditions: **Phase 5B** Screener & Rule Builder overhaul (all 12 updates): moved series selection into the root group header (`Stock [passes|fails] [all|any 1..5] of the below filters in [EQ] segment:`) and removed the series pill bar; tightened rule spacing around parentheses and commas; neutral `Add new rule` dialog title; removed starter `New rule:` prose and `Saved scan:` entries; Index picker lists names only (defaulting to `close`); short indicator labels (`NAME: Full Name`) with `percent_change` displayed as `%Change` and `RS Rating` moved under `Indicators`; removed *"over n days"* phrasing from Math window stats; searchable `DayEditor` with presets and custom `n days ago`; editable `WindowEditor` (`days_ago`, stat, period, inner operand); single `Sub-group` entry with unlimited nesting; backend `GroupNode` `negate` (`passes`/`fails`) and `any_1..any_5` (*at least k*, keeping `any` as a legacy alias for `any_1`); and `±=` operation selector with recursive `Bracket( ... )` expression editing. Also aligned `FIELD_NAMES` in `src/conditions/nodes.py` to include `rs_rating`.
- web: the rule builder offers RS Rating (1 to 99) as a field, with the label "RS Rating". `GET /api/catalog` lists `rs_rating` in `fields`; the web `FIELD_NAMES` accepts it. Needs `rs_rating.parquet` (built by the cache refresh); without it a scan says "RS Rating is not built yet".
- web: rules read day first and indicators like calls: `Daily Close  Greater than  Daily SMA(Close, 50)` instead of `Close today Greater than SMA Close 50 today`. `days_ago` 0 or missing shows `Daily`, any other number shows `N day ago` (always "day ago", the owner's wording; the grey sentence and the read-only math/window text still say "N days ago"). The day word, the indicator name, its `(` and the first part stay together on a phone, a long call wraps between its parts (never scrolls), and the price/index switch stays with its field word. Nothing sent to the API or saved changes.
- web: phone layout (below 640 px): word buttons, the switch and the row action buttons are 40 px tall; long read-only text wraps; the Screener results are cards (symbol, series, close, signed % change, market cap; first 100 with Show more; a Sort by select with Default order and a direction toggle; `Columns` hidden; Download CSV kept) instead of the wide table. Cards share the table's rows, sort and filters; tapping one opens the stock drawer. Not measured on a real phone.

### Fixed
- web/backtest: **Use `GroupView` for Initial Stop-Loss `Custom condition`** (`fix/initial-stop-groupview`): replaced the single-operand `OperandBody` box in **2. Initial Stop-Loss** with the same empty `GroupView` rule builder used for Entry Rules and Trailing stop (`+ Add` / `Paste`).
- web/backtest: **Removed pre-filled stop expression & hardcoded example text** (`fix/no-hardcoded-stop-defaults`): `Custom expression` initial stop now starts empty (`Select stop expression` with a `Clear` button) instead of pre-filling `Daily Min(5, Daily Low)`, and removed hardcoded example strings from the Trailing stop dropdown (`Custom condition`) and helper paragraphs.
- web: **Landing starter links, compact rule actions & Backtest scan picker** (`fix/landing-links-row-gap-backtest-picker`): linked Landing **Starter scan ideas** cards directly to `/scan/golden_cross`, `/scan/rsi_oversold_bounce`, `/scan/near_52w_high`, and `/scan/volume_surge`; removed `ml-auto` in `RuleRow.tsx` so note/copy/duplicate/reorder/delete sit right next to the condition; and added a saved-scan dropdown picker in the Backtest launcher while moving raw JSON into a collapsed **Advanced** section.
- web: **Rule row layout, top bar Scans link & Dashboard/Landing cleanup** (`feat/ui-cleanup-batch`): removed the `PassBadge` count from rule rows and moved row actions (note/copy/duplicate/reorder/delete) to the right of the condition line instead of below it; added a **Scans** link to the top navigation bar (and mobile menu) opening `/scan/new` directly; removed **Import JSON** and **Download all (backup)** from `/dashboard`; hid the **Sign in with Google** button on `/` once signed in; and required sign-in before saving a scan (guests clicking **Save scan** / **Save as my scan** now see the **Sign in** dialog instead of saving to `localStorage`).
- web: **Delete on Right & deduplicated `±=` operator button** (`fix/rule-delete-right-dedup-op`): added **"Delete on Right"** inside the math operator menu (`+`/`-`/`*`/`/`) and renamed `"Remove all on right"` in `OperationMenu` to `"Delete on Right"` so users can remove only the right side of a math expression without deleting the whole rule; removed the duplicate `±=` button next to the comparison operator and removed comparison/cross duplicates from the right-side `±=` menu. Added progressive rule creation (`Select an operation` -> `Select an operand`) when adding a new rule from `+ Add` so `Greater than Number(0)` is never autofilled. Also added a **Save scan** name dialog on `/scan/*` and removed the **Edit as JSON** button and **Min market cap (₹ cr)** box from the scan page (Market cap is available directly in the rule picker).
- web: **UI polish & rule-builder switching fixes** (`fix/ui-polish-feedback`): removed the CLI command from the `/backtests` empty state; fixed `SymbolJumpForm` autocomplete clipping inside the Landing hero card (`overflow-hidden` moved to background SVG wrapper) and Header `Charts` dropdown (in-flow list when `compact`, `limit=25`); made the entire **Starter scan ideas** cards clickable links without `"Build scan ->"`; renamed `"60-Day History Grid"` to `"History Grid"`; tightened punctuation spacing around `(`, `,`, and `)` in `WindowEditor`, `IndicatorParams`, and `RuleLine`; and added `"Switch to another type…"` directly inside field, indicator, and window menus (plus `OperandPicker` on `WindowNode`) so clicking `Close` or `Max` directly can switch to any operand category.
- backtest: fixed the extraordinary-dividend double-counting and split-scaling bug (`src/backtest/dividends.py`): cash dividends are now multiplied by the cumulative backward `adj_factor` of events strictly after `ex_date` (matching `src.etl.adjusted_prices.cumulative_factors`), and `(symbol, ex_date)` rows already present in `adj_factors` are skipped and counted in `dividends_absorbed`. Added `--no-dividends` CLI flag (`include_dividends` in `run.json` `params`) for price-only backtests.
- data health: the `benchmark_dates` check no longer fails for days before an index's first close. NIFTY MIDCAP 100 and SMALLCAP 100 start on 2018-04-02 and NIFTY TOTAL MARKET on 2021-10-14, so the nightly was failing on dates NSE never published. Gaps after an index's first close, and an index with no closes at all, still fail.
- deploy: the nginx example uses `http2 on;` instead of `listen ... http2`, which nginx 1.25.1 deprecated (the live site file was changed the same way, so `nginx -t` shows no warnings).
- deploy: the README and plan keep the old nginx site file outside `sites-available` (the server's `nginx.conf` includes that folder, so a `.bak` there breaks `nginx -t`); Phase 3 results and the Cloudflare real-address follow-up are in the deploy plan.
- deploy: `scripts/smoke_api.py` sends its own `User-Agent`; Cloudflare in front of the site blocked urllib's default one with error 1010 (403) while `curl` worked.

### Added
- api/deploy: **Server-synced watchlist API & backtest worker unit** (`feat/server-synced-watchlists`): added login-gated `GET /api/watchlist`, `POST /api/watchlist`, and `DELETE /api/watchlist/{symbol}` backed by the existing `user_watchlists` table (zero migrations), and committed `deploy/systemd/nse-backtest-worker.service` matching the live server.
- web/pairs: **Pair Trading UI (`/pairs`)** (`feat/pair-trading-ui`): added lazy-loaded `/pairs` page calling `POST /api/pair-trading` with configurable lookback, universe size, min |Z-Score|, min correlation, optional direct pair lookup, results table (ratio, mean, SD, z-score, correlation, hedge ratio β, half-life, ADF score), and inline SVG ratio ±2 SD band chart, linked as **Pairs** in the top bar.
- web/backtest: **Run comparison table, trades CSV export & live queue polling** (`feat/backtest-compare-and-csv`): added **Compare** checkboxes (2–3 runs) rendering a side-by-side comparison table on `/backtests`, a **Download Trades CSV** button on `/backtests/:id`, and automatic 5 s polling in `useBacktestJobs()` while any job is `queued` or `running`.
- web/scans: **Server-backed private scans (`/scan/db-<id>`)** (`feat/server-backed-scans`): `Dashboard.tsx` now links private server scans to `/scan/db-<id>` (fixing `Scan not found`), and `Screener.tsx` loads, creates (`POST /api/scans`), and auto-saves edits (`PATCH /api/scans/{id}`) directly against the signed-in user's account database.
- web: **1-click Backtest button from Screener** (`feat/scan-to-backtest-link`): added a **Backtest** button on `/scan/:id` that opens `/backtests` with the scan's name and entry rules pre-loaded into `StrategyBuilder`, and clarified the `structure_low` stop label to **`Signal candle Low (or N-day Low)`** / **`Lookback (1 = signal candle low)`**.
- web/backtest: **Full custom stop expression editor, custom trailing stop condition & Run Backtest button** (`feat/backtest-custom-stop-and-tsl`): replaced the static stop expression label with the full editable `OperandBody` + `OperationMenu` (`±=`) inside **2. Initial Stop-Loss**; added **Custom condition** (`custom_rule` -> `exit.exit_rules` via `GroupView`) to **Trailing stop** so rules like `Close <= SMA(20)` work directly; and renamed **Queue Backtest** to **Run Backtest** with an inline queue notice when another backtest is already running.
- web/backtest: **4-card visual Strategy Builder** (`feat/backtest-visual-builder`): replaced the raw-JSON launcher form on `/backtests` with `web/src/components/backtest/StrategyBuilder.tsx` featuring **1. Entry Rules** (reusing `GroupView` + saved-scan preset loader), **2. Initial Stop-Loss** (Signal bar / N-day Low with % buffer, ATR multiple, Fixed %, or Custom Expression via `OperandPicker`), **3. Exit & Trade Management** (Target, Trailing stop, Breakeven R, 1 partial exit, **togglable max holding days** off by default with no hardcoded cap, and custom `exit_rules` via `GroupView`), and **4. Position Sizing & Costs**, plus a live plain-English summary strip.
- backtest: **Dynamic initial stop-loss expressions & optional holding periods** (`feat/backtest-dynamic-stop`): added `stop_loss_type="expression"` with numeric `stop_loss_expr: Node | None` on `ExitSpec` (evaluated strictly at signal bar `t` close with zero look-ahead, skipping `stop >= entry_open` or non-finite/non-positive stops as `bad_stop`), and made `max_holding_days` optional (`default=None`, `ge=1`, no upper cap). Preserves `spec_hash` for existing strategies when `stop_loss_expr` is `None`.
- auth/admin/web: **Email/password auth, owner admin panel & per-user scoping** (`feat/auth-email-admin-scoping`): added nullable `users.password_hash` (migration `016`, `c3d4e5f6a7b8`), `POST /api/auth/register` and `POST /api/auth/login` using stdlib `hashlib.scrypt` alongside Google OAuth, owner-only `GET /api/admin/overview` and `/admin` page (with `Admin` nav link visible only to `role == 'owner'`), per-user scoping on `/api/backtests*` (legacy CLI runs visible to owners only; optional `?show_all=true`), **My Scans** vs **Starter Templates** sections on `/dashboard` (loading `GET /api/my-scans` when signed in), a prominent **+ New Backtest** button on `/backtests`, and `EnvironmentFile=/home/nse/nse-screener/.env` in `deploy/systemd/nse-api.service`.
- stocks/web: **Symbol autocomplete** (`feat/symbol-autocomplete`): added `GET /api/stocks/search?q=...&limit=...` reading only the cached `symbol` column and ranking prefix matches before substring matches; upgraded `SymbolJumpForm.tsx` into a debounced keyboard-navigable autocomplete combobox across the header, mobile menu, and landing page.
- indicators/conditions: **Phase 7C** `rs_line` indicator (`feat/rs-line`): added `rs_line(df, source="close", index="NIFTY 500")` computed on demand (never in `PRECOMPUTED_INDICATORS`), registered in `REGISTRY` and `api/catalog.py` alongside `sma`/`ema` (with `benchmark_close` hidden), updated `uses_index()` so scans and backtests auto-load `benchmarks.parquet`, and aligned benchmark closes inside `src/conditions/evaluate.py` with no look-ahead.
- pairs/api: **Phase 7C** pair-trading scanner (`feat/pair-trading`): added `src/pairs/` streaming the top liquid `EQ` universe (default 100, capped at 200) via `cache_reader.iter_stock_batches` with pure NumPy/Pandas formulas (`Ratio`, `Mean`, `SD ddof=1`, `Z-Score`, `Return Correlation`, `Hedge Ratio β`, Ornstein-Uhlenbeck `Half-Life`, and DF/ADF(0) `adf_score` + ±2 SD band series), plus read-only `POST /api/pair-trading` with OpenAPI schema and no-lookahead tests.
- db/api/backtest/web: **Phase 7B** backtester UI & P8 queue (`feat/backtest-ui-queue`): `BacktestJob` model and Alembic migration `015` (`b2c3d4e5f6a7`, chained from `014`) with `nse_web` privileges in `scripts/provision_nse_web.sql`; `GET/POST /api/backtests/jobs`, `GET /api/backtests/jobs/{job_id}`, and `POST /api/backtests/jobs/{job_id}/cancel` (login required, isolated on `api/user_db.py`, zero `src.db`/`src.backtest` imports in `api/`); optional Phase 7A 27-metric summary fields and partial-exit trade columns returned by `api/backtests.py`; single-job FIFO worker `src/backtest/worker.py` pausing during the nightly update window (`17:55–19:00 UTC`); and frontend updates (`Backtest.tsx` **With Dividends / Price-Only** toggle + two 27-metric tables, `TradesTable.tsx` partial-exit & cost columns, `Backtests.tsx` queue list and collapsible launcher form).
- backtest: **Phase 7A** engine upgrades (`feat/backtest-engine-upgrades`): configurable `max_allocation_percent`, optional `fixed_amount`, `compounding_mode` (`fixed` | `continuous` | `step_ratio`) with strict `.5`/`.0` `step_ratio` validation and multiplicative threshold semantics for `step_ratio >= 1` (`1 + ratio` for `0.5`); single partial exit (`PartialExitSpec`) with `move_sl_to_breakeven_after_partial` toggle and exact multi-leg cost accounting (buy, partial sell, final sell with per-sell-day DP fee); and all 27 metrics (`overall_metrics` 12 + `performance_averages` 15) in `run.json` `summary`.
- docs: added post-Phase 3 session handover notes (`docs/HANDOVER.md`), marked Phases 5A (#247), 5B (#248), 2 (#249), and 3 (#250) merged in `docs/ROADMAP.md` and `docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`.
- auth/api/web: **Phase 3** Google OAuth 2.0 (`GET /api/auth/google`, `/callback`, `/me`, `/logout`) with PKCE + CSRF `state`, `HttpOnly` `Secure` `SameSite=Lax` signed session cookie (`google-auth==2.63.7`, `itsdangerous==2.2.0`), isolated `api/user_db.py` using scoped `nse_web` credentials (zero `src.db` imports in `api/`), private user scan CRUD (`GET /api/my-scans`, `POST/PATCH/DELETE /api/scans`, `POST /api/scans/import` with 1-click browser-scan migration button on `Dashboard.tsx`), `401` gating on all `/api/backtests*` routes for guests, wired `SignInDialog.tsx` and `Header.tsx` avatar/Sign out menu, friendly sign-in state on `Backtests.tsx`, and Phase 3 nginx template cutover (removed `auth_basic` / `auth_basic_user_file`, added `nse_auth` rate limit on `/api/auth/` and kept `nse_scan` on `/api/(scan|explain|history)`).
- db/api: **Phase 2** user tables and scan separation: added `User`, `UserScan`, and `UserWatchlist` ORM models (`src/db/models.py`), Alembic migration `014` (`a1b2c3d4e5f6`, chained from `013`), strictly scoped `nse_web` MySQL provisioning template (`scripts/provision_nse_web.sql`, zero access to market tables), 4 generic starter scans in `strategies/public/` (`golden_cross`, `near_52w_high`, `rsi_oversold_bounce`, `volume_surge`), idempotent owner scan seeder (`scripts/seed_owner_scans.py`), `STRATEGY_PUBLIC_DIR` / `OWNER_EMAIL` settings, and switched public `GET /api/scans` away from private `strategies/library/`. Nginx `auth_basic` remains enabled until Phase 3 cutover.
- web: **Phase 5A** sticky top navigation bar (`Header.tsx` replacing `Sidebar.tsx`, with `Screener` and `Charts` dropdowns, quick symbol jump `SymbolJumpForm.tsx`, mobile `Sheet` drawer, and `SignInDialog.tsx` Google OAuth stub), public `Landing.tsx` at `/` with custom SVG graphics in `web/public/images/` (`hero-grid.svg`, `hero-preview.svg`), static `About.tsx` at `/about` (NSE EOD coverage, corporate-action adjustment accuracy, survivorship-bias disclosure), and moved `Dashboard.tsx` to `/dashboard` (nginx `auth_basic` remains enabled until Phase 3).
- docs: complete master plan for Phases 5A, 5B, 2, 3 and 7 (`docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`), decision 42 (public landing, scoped `nse_web` MySQL user for user data, Google OAuth cutover, and backtester upgrades), missing index rows 30–41 in `docs/DECISIONS.md`, and updated `docs/ROADMAP.md` with the completed Phase 1 production baseline (`becfaca`, `backtest_prices.parquet`, `AURUM` special-dividend bug).
- docs: decision 41 (the backtester: two stages, a ten-year price file, run from the command line and viewed on the web), a "Backtests" section in ENGINE_REFERENCE (the fill, stop, gap, time-exit, portfolio and dividend rules in plain words, what a run saves, the limits), the `src/backtest/` row and the web pages in ARCHITECTURE, a "Run a backtest on the server" runbook in `deploy/README.md` (build the price file, run a strategy, the stop rules, how to judge the numbers), and a refreshed ROADMAP (P4 deployed, the history view and RS Rating live, P5 built and not yet run on real data). The stale `ui/` row of ARCHITECTURE (Streamlit was removed) is gone. Last step of the P5 backtester.
- web: one backtest page (`/backtests/<run id>`): the strategy, period, capital, series, tax switch, data date and code version; an always-visible survivorship-bias notice; summary tiles with price return and total return as two numbers; the equity curve (Lightweight Charts, loaded on demand, with a text summary); a paged trades table (50 a page, sort on symbol, entry, exit, net profit, R and days, series filter, cards on a phone) where a symbol opens the stock drawer; and a "How this was run" panel with the recorded cost rates, the signals not traded, the unread dividend rows and the strategy JSON. Hooks `useBacktestTrades` and `useBacktestEquity`. Ninth step of the P5 backtester.
- web: a Backtests page (sidebar link, `/backtests`) lists the saved backtest runs newest first: strategy, period, trades, win rate, total return and max drawdown with their signs, a survivorship-bias note on every card, and a link to each run. Empty state shows the command to run (`python -m src.backtest.cli run <strategy>`); loading and error states like the Scans page. New hooks `useBacktests` and `useBacktest(id)`. Eighth step of the P5 backtester.
- api: `GET /api/backtests` (saved runs, newest first), `/api/backtests/{run_id}` (the whole record with the strategy and the resolved cost rates), `/trades` (paged, sorted, filtered by series) and `/equity` (parallel lists) read the runs the backtest command line saved. Read-only and without importing the engine; a run id must be 12 hex characters, else 404. Settings `API_BACKTEST_TRADES_DEFAULT` (100) and `API_BACKTEST_TRADES_MAX` (500). Seventh step of the P5 backtester.
- backtest: `python -m src.backtest.cli run|list|show` runs a strategy over the ten-year price file and saves the run as `data/backtests/<run id>/` (`run.json`, `trades.parquet`, `equity.parquet`). The record keeps the strategy and its `spec_hash`, the resolved cost rates (issue #140: `spec_hash` does not cover `config/costs.json`), the parameters, the price file token, `survivorship_biased` (always true), the signals and skips of both stages, the dividend rows left out, and a summary (trades, win rate, profit and costs, dividends, price and total return separately, max drawdown, average R and days held). The run id changes with any of those inputs; running twice gives byte-identical Parquet files. Settings `BACKTESTS_DIR`, `BACKTEST_WARMUP_BARS`, `BACKTEST_DEFAULT_CAPITAL`. Sixth step of the P5 backtester.
- backtest: `src/backtest/portfolio.py`: `allocate` takes or skips each candidate trade in entry order (one position per stock; `max_positions`; total risk against `max_portfolio_heat_percent`; shares sized by risk on the slipped fill price and cut to the cash left; skip reasons `already_open`, `slots_full`, `heat_limit`, `no_cash`, `zero_shares`), with the costs from the rates passed in and cash dividends credited when `entry_date < ex_date <= exit_date`; `equity_curve` marks the taken trades to the closes, one number per trading day. A position that exits at the open (time, exit rule, gap) frees its slot before that day's entries. Fifth step of the P5 backtester.
- backtest: `src/backtest/candidates.py` (`find_candidates`) streams the ten-year price file a batch of whole stocks at a time, evaluates the entry condition and the exit rules per stock (RS Rating, index parts and the Wilder ATR included) and walks every signal in the period to its exit: a table of candidate trades sorted by entry day, then turnover on the signal day (highest first), then symbol, plus the signal count and how many gave no trade (`no_fill`, `bad_stop`). Prices after the end date are never read. A condition that matches on more than `BACKTEST_MAX_SIGNALS` (300,000) stock-days stops with a message. `scan()` now gets its benchmarks and RS Rating lookup from a shared `scan_inputs` (same behaviour). Fourth step of the P5 backtester.
- backtest: `python run_pipeline.py --backtest-prices` builds `data/processed/backtest_prices.parquet`, ten years (every day in the database) of adjusted prices with the price columns only, a batch of whole stocks per row group; `src/backtest/prices.py` reads it (`iter_price_batches`, `prices_token`, and `BacktestPricesMissingError` with the command to run). `cache_reader.iter_stock_batches` can read another file (`cache_path`). The nightly job does not build it. Second step of the P5 backtester.
- backtest: `src/backtest/simulate.py` walks one trade forward under the locked rules (`walk_trade`, `Bars`, `Walk`): fill at the next open, the stop checked before the target in the same bar, a gap through the stop or target exits at the open, trailing stop and break-even updated at each close and applied from the next bar, time exits and exit rules filled at the next open, the entry day counted as session 1, data ending while open exits at the last close. `support` stops and `resistance` targets are refused (no price level to use). Third step of the P5 backtester.
- backtest: `src/backtest/dividends.py` reads the cash dividend per share from NSE's corporate-action text (`read_dividend`, `load_dividends`): per-share amounts in all common spellings (several in one text add up), percent-of-face-value texts, and a count of unreadable rows (`unparsed`) apart from bond interest and REIT/InvIT distributions that also carry the `DIVIDEND` type (`ignored`, never credited). First step of the P5 backtester (issue #183).
- docs: decision 40 (the history table is computed on demand by the API and stores nothing), a "History grid" section in ENGINE_REFERENCE, `POST /api/history` in ARCHITECTURE, ROADMAP P4 note; the P5 plan now says decision 41 for the backtester. Last step of the history table.
- web: a History view on the scanner page (Matches | History switch under the run bar). Pick 10, 20 or 60 days and press Show history: a stock-by-day grid of the rules being edited, with the day counts on top, a mark where a stock matched, the symbol column kept in view on a phone and each cell readable by a screen reader; a symbol opens the stock drawer. Uses the selected series; the minimum market cap box is not applied (the page says so). Fourth step of the history table.
- web: `useHistory` posts the rules, day count and series to `/api/history` and keeps the last grid while a new one loads; the retry-on-busy logic of `useScan` moved into a shared `useRetryingPost` (behaviour and tests of `useScan` unchanged). Third step of the history table.
- api: `POST /api/history` (`condition`, `days`, `series`) answers the stock-by-day grid of the last days: day headers, true counts per day, up to `API_HISTORY_GRID_ROWS_MAX` stock rows with the day indexes they matched. It runs one at a time with scans (same lock, same time limit, 429 when busy), remembers answers like scans do, and writes nothing. Second step of the history table.
- history: `history_matches` (the scan pass without a run record, limited to given series) and `history_grid` (a stock-by-day grid as plain data with true per-day counts and a row cap); `compute_history` uses them and behaves as before. Settings `API_HISTORY_GRID_DAYS_DEFAULT` (20), `API_HISTORY_GRID_DAYS_MAX` (120), `API_HISTORY_GRID_ROWS_MAX` (500). The history scan now also keeps `series`. First step of the history table.
- docs: two plans, the P5 backtester (engine, command line, saved runs, results page) and the history table (a stock-by-day grid of what a scan matched, computed on demand by the API): `docs/superpowers/plans/2026-12-17-p5-backtester.md`, `docs/superpowers/plans/2026-12-17-history-table.md`.
- docs: decision 39 (P4), an acceptance-scan section in ENGINE_REFERENCE (it was referenced by decision 14 but missing), the `src/history/` row in ARCHITECTURE and the P4 status in ROADMAP.
- history: `python -m src.history.cli compare` lines a saved match history up with Chartink exports (per-day table, stocks only one side found, stocks we have no rows for, and a mark for differences near a split, bonus or consolidation) and can write a report. Built and tested on synthetic files; the real acceptance check waits for the owner's exports.
- history: `python -m src.history.cli run|show`: which stocks a condition matched on each of the last N trading days (one scan pass, saved as Parquet with a run record). `scan()` gained `since` and `keep` so a long scan keeps only the matches it needs.
- history: run records (`src/history/runs.py`): the rules, data date, code version, settings and numbers of a scan as one JSON file in `data/runs/`, with an id made from the inputs only. Written by the command line, never by the API.
- conditions: `rs_rating` (1 to 99), the stock's weighted 3/6/9/12-month return ranked against all EQ stocks each day, as a field in conditions. The cache build writes `data/processed/rs_rating.parquet`; the web rule builder does not list it yet.
- ingestion: five more NSE indices as benchmarks (NIFTY NEXT 50, 200, MIDCAP 100, SMALLCAP 100, TOTAL MARKET) and `--benchmarks --refetch` to fill their history. New days include them already; the backfill is not run yet.
- tests: `tests/test_no_lookahead.py` checks that every indicator, a mixed condition and past-day scans ignore later rows, and that the same scan twice (and with other batch sizes) gives the same rows. No look-ahead was found.
- deploy: `nginx/cloudflare-real-ip.conf` and an `include` in the nginx example, so the per-address rate limits count each visitor and not Cloudflare's shared addresses (decision 38). Not applied on the server yet.
- docs: Phase 0 and Phase 2 results of the deploy plan and the API's measured memory (decision 32); the API ran on the server for the first time, not enabled and not public.
- deploy: files to run the API and the web app on the server, not yet deployed: `nse-api.service` and its memory override (same limits as the dashboard, a test checks they match), an nginx example with one HTTP Basic login for everything except `/robots.txt`, the API and static routes, rate limits and Streamlit at `/classic/` (`nse-dashboard.service` gets `--server.baseUrlPath classic`, applied on the server later), `scripts/deploy_web.sh` (release folders, atomic switch, keeps 3, rollback line), `scripts/smoke_api.py` (every route, 401 without the login, credentials only from `NSE_BASIC_AUTH`), tests for all of them and the README steps in `deploy/README.md`. The CI `web` job uploads `web/dist` as the `web-dist` artifact (14 days; workflow change). Decision 35.
- web: the stock drawer and page and the watchlist page. A results row opens a drawer (↑/↓ to step through rows, Escape closes and gives focus back to the row) with a candlestick chart and a volume pane (Lightweight Charts, loaded on demand, follows light/dark), range buttons 1M/3M/6M/1Y/All (one request each, the old chart stays while the new range loads), key facts (52-week range in ₹), "why it matched" per rule for the selected series, and a star for the watchlist; `/stock/:symbol` is the same body as a full page. `/watchlist` lists starred stocks (200 at most) with the latest close and % change (63 days of data, loaded only when the row is seen), a 63-day hover chart, Remove, and Clear all with a confirm; a symbol with no data shows "no data". Stock requests that answer 4xx are not retried. A bundle budget check (`npm run check:bundle`, limits in `web/bundle-budget.json`: main chunk 250 kB gzipped, charts chunk must stay a separate lazy chunk) runs in the CI `web` job after Build (workflow change).
- web: the rule builder on the Screener page. Every rule is a sentence of clickable words (field, operator, numbers, indicator parameters, price/index switch) with menus built from the API catalog; the "+" picker adds rules, sub-groups (All, Any, Exactly one, At least two) and saved scans (library and mine) as groups; rules and groups can be copied and pasted (`{"nse":"rule","version":1,"node":…}` or a bare rule, 200 KB limit, only rules and groups); notes (200 characters), duplicate, delete and a Move up / Move down menu; undo and redo (100 steps, Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z, also across the first-edit copy); a live check of the rules (`POST /api/conditions/check`, 400 ms after the last edit, Run disabled while checking or on errors, a failed check never blocks Run); edit the scan as JSON (1 MB, strict, only a rule or group at the top); a leave warning only when edits could not be stored; another tab's change to the same My scan is shown with a notice instead of being overwritten. The import dialog refuses pasted text over 1 MB. New dev dependency: `axe-core` 4.14.1 (accessibility checks in tests). The app now uses `createBrowserRouter`.
- web: end-to-end test (`web/e2e`, Playwright 1.66.0, Chromium only) of run a scan, switch a Series chip without a second scan request, hover chart and the busy-server retry, against real API answers recorded by `scripts/record_e2e_fixtures.py` (`tests/test_e2e_fixtures.py` fails when they are out of date). The CI `web` job now installs Chromium, runs `npm run e2e` and has a 15 minute limit.
- web: the Screener page (`/scan/:id`): the rule group view with a switch per rule and group and an All/Any select, pass counts per rule for the selected series (dimmed after an edit) with a warning chip such as "SM 2 · ST 0", Series chips with `matches / scanned` and a minimum market cap that filter in the browser (no new scan), a virtualised sortable results table (value columns `v:<name>`, symbol search, column menu, Download CSV with formula-injection guard), a hover chart of the last 63 days (Lightweight Charts, loaded on demand), the scan state in the URL (`?series=`, `?minCap=`, `?search=`, `?sort=`, `?run=1`), library scans and `/scan/new` copied to a My scan on the first edit, and a retry when the series list fails. New packages: `@tanstack/react-table` 9.3.1, `@tanstack/react-virtual` 3.14.34, `lightweight-charts` 5.4.0.
- web: scan hook `useScan` (busy answers wait `Retry-After` clamped to 1 to 60 s and stop after 6 tries, Cancel, "Data updated. Run again." when the data date moves), the "why zero" explanation (`explainZero`) and the run bar.
- web: the React app scaffold in `web/` (Vite, strict TypeScript, Tailwind v4, shadcn/ui, TanStack Query, React Router, Vitest, ESLint with jsx-a11y, Prettier), types generated from the committed `web/openapi.json` (`scripts/dump_openapi.py`, with a test that fails when it is stale), a typed `/api` client with `ApiError`, and a `web` CI job (Node 22: lint, typecheck, test, build).
- web: the My Scans dashboard (`/`): library and My scan cards with rules in plain words, "N rules off", last match count, search, Show more after 20, Run/Edit/Copy/Delete (with confirm)/Download JSON, Import JSON (files up to 1 MB, a backup of up to 500 scans, all or nothing) and Download all (backup); a skipped unreadable library scan is counted, never silent.
- web: browser storage for My scans and the watchlist (`nse.myScans.v1`, `nse.watchlist.v1`, JSON with a `version`): never throws, corrupt or partly valid data is kept once in `<key>.broken` before the first save, a different version is never overwritten, a full or blocked store keeps the list in memory and says so once; two tabs agree through the `storage` event.
- web: the condition tree model (`web/src/model`): `parseTree` checks shape only (nine node types, 200-character notes and labels, 300 parts counted like the API, null optionals accepted, deep input safe), rule paths identical to the backend, pure edit functions and an undo history; three library samples (`npm run samples`) pin the contract.
- web: the app frame (header, data badge with fresh, stale and no-data states, light/dark/system theme without a flash, bottom bar on phones, messages, an error boundary per page) and number formats (`2,50,000`, `₹5,210 cr`, `3.1 L`, `+2.45%`, `Tue 8 Dec 2026`).
- docs: roadmap status after the API merge (N-3: API built, web app planned, not deployed).
- api: a posted condition is limited to `API_CONDITION_NODES_MAX` (300) parts, counted before validation (422 on scan and explain, `ok: false` on check); every error answer is `{"detail": text}` and declared in OpenAPI (`ErrorResponse`), a bad `/api/conditions/check` body is `ok: false`, an unexpected error is a JSON 500; cold stock loads queue behind `API_STOCK_LOADS_MAX` (2); `/api/explain` no longer reads the detail indicator columns; the days default, symbol length and busy retry seconds move to settings (`API_STOCK_DAYS_DEFAULT`, `API_SYMBOL_MAX_LENGTH`, `API_BUSY_RETRY_SECONDS`).
- api: the read-only JSON API as a whole (health, meta, scan, scans, catalog, conditions check, stock detail, explain) is documented in README and `docs/ARCHITECTURE.md` (endpoints, the read-only-cache rule, rule paths); run it with `uvicorn api.main:app --host 127.0.0.1 --port 8000`; a remembered stock is measured at about 1.5 MB (16 entries: about 24 MB).
- api: `GET /api/stocks/{symbol}` (bars, aligned SMA/EMA lines, facts; small per-stock LRU) and `POST /api/explain`; `/api/catalog` adds `index_fields`; the detail indicator specs move to `src/computation/stock_detail.py`; `finite_number` in `src/common/numbers.py`; `API_HISTORY_DAYS_MAX` and `API_STOCK_CACHE_ENTRIES` settings.
- api: `GET /api/scans`, `GET /api/catalog` (generated from the engine) and `POST /api/conditions/check` (errors with rule paths, readable lines); library reading moves to `src/strategies/library.py`; `API_CHECK_ERRORS_MAX` setting; a bad `/api/scan` body answers 422 with a text detail.
- api: `POST /api/scan` (rows of every series, rule counts, one scan at a time with 429/408/422/503, LRU result memory); `condition_key` moves to `src/conditions/key.py` and ignores labels and notes; `/api/health` stays 200 when the meta date is not a string.
- api: read-only FastAPI app (`api/`) with `/api/health` and `/api/meta`; `cache_reader.cache_token`, `src/common/scan_limit.py`, `SERIES_LABELS` and `API_STALE_DAYS` settings; the read-only test now checks `api/` too. New pins: fastapi, uvicorn, httpx (dev).
- scan: `explain_tree` explains a condition by path (on, passed, both sides), switch-aware; two library strategies get an entry group `label`.
- scan: `with_counts=True` gives, per series, the stocks passing each rule and group (`part_counts`) and the stocks trading on the day (`series_stocks`), in the same pass; `describe` shows group labels.
- conditions: optional `label`, `note` and `enabled` fields on groups and rules (`CONDITION_TEXT_MAX`).
- conditions: a switched-off rule or group (`enabled: false`) is skipped in every scan, "why it matched", strategy signal and backtest (`active_condition`); a scan reads only the rows the switched-on rules need.
- docs: frontend design (React + Vite over FastAPI) and backend plan; decision 26 now picks
  React + Vite instead of Next.js.
- docs: web app plan (plan 2 of 3): React app, rule builder, stock drawer and watchlist.
- Time limit per scan on the scanner page (decision 27): `SCAN_TIME_LIMIT_SECONDS` (120 s, never
  below `SCAN_TIME_LIMIT_MIN_SECONDS` = 60), checked between batches. A stopped scan shows why and
  is never remembered; the CLI and scans over every day have no limit
  (`scan(..., time_limit_seconds=)`, `ScanTimeLimitError`) (#193).
- `deploy/`: the server's systemd units and their memory and priority settings, the zram and swap
  settings, MySQL's configuration, an nginx template and step-by-step notes to rebuild the server
  and deploy a merged pull request (decision 32) (#192).
- README: developing on a laptop against a copy of the server's cache, within the server's
  limits (#192).
- Scanner page replaces the Dashboard: pick a saved condition (or paste one as JSON), tick its
  parts, choose All/Any and a universe (series, minimum market cap in ₹ crore), run it on the
  newest day, select a match for its latest values and why it matched. Opening the page reads no
  Parquet; a scan reads the cache one batch of whole stocks at a time (peak about 165 MB for the
  whole process instead of over 500 MB). Fixes #168 (#190).
- `src/conditions/scan.py` (`scan`, `explain`, `value_parts`) and `src/conditions/describe.py`;
  `cache_reader.iter_stock_batches`, `latest_day` and `saved_columns` (#190).
- `.streamlit/config.toml`: dark theme, no file watcher, no error details for visitors (#190).

### Changed
- docs: decision 27 no longer says the page stops during the nightly job (decision 32).
- Server (applied on 9 Dec 2026, decision 32): zram compressed swap with matching swap settings,
  MySQL buffer pool 128 MB to 64 MB, memory limits and a 10 s stop limit for the scanner page, lower
  CPU and disk priority for the nightly job, gzip in nginx. Database backed up first (#192).
- "Run scan" is about 2–4× faster (13–28 s down to about 6–7 s per saved scan on the server), with
  the same matches and values: a one-day scan reads only each stock's newest rows that its longest
  look-back needs (`src/conditions/history.py`, setting `SCAN_HISTORY_TOLERANCE`); a part repeated
  in a condition is computed once per batch; batches are sorted in Arrow and hold about 40,000
  rows (`CACHE_BATCH_ROWS`); the symbol column stays plain Python strings (#191).
- `cache_reader.load_with_indicators` and `python -m src.strategies.cli signals` stream the cache
  batch by batch instead of loading every stock at once (#190).
- Rolling windows, shifts and the WMA use one pass over the whole column when each stock's rows
  are together (they always are in the cache), instead of a pandas groupby per call, several
  times faster (#190). The rolling std is computed per window since #196 (see Fixed).
- Removed the old Dashboard table, KPI tiles, column presets and the terminal CSS theme (#190).
- Project documents split by purpose: `docs/ARCHITECTURE.md` (how it works), `docs/DECISIONS.md`
  (why), `docs/ROADMAP.md` (status and next) and this changelog replace
  `docs/PROJECT_BLUEPRINT.md`. CLAUDE.md keeps only the agent rules (#189).

### Fixed
- Bollinger bands depended on which other stocks were computed with them: the fast rolling std
  kept pandas' running sums down the whole column, so rounding error built up over one stock
  carried into the next (up to 1.5% of the band width on a cheap stock; a flat price showed a
  band). Each 20-day window is now computed from its own values, so the cache, the health check
  and a scan give the same number. `INDICATORS_SCHEMA_VERSION` 8 rebuilds the cache (#196).
- The adjustment continuity check (nightly step 7 and `--data-health`) read the whole 10-year
  price history of every stock with an event, about 2 million rows: 7 to 18 minutes and over 1 GB
  of swap on the 1 GB server, and the cause of the failed nightly run of 9 Dec 2026. It now reads
  only the rows around each event (`CONTINUITY_LOOKBACK_DAYS`, `CONTINUITY_EVENTS_PER_QUERY`), with
  the same answer: 20 s and 174 MB instead of 7 to 18 minutes (#194).
- Nightly health check lost its MySQL connection mid-query (9 Dec 2026): the job runs at low
  priority and can pause in swap for over a minute, and MySQL drops a client that stops reading
  for `net_write_timeout` (60 s). `deploy/mysql/zz-nse.cnf` now sets 600 s (#195).

## December 2026

### Added
- `scripts/nightly_update.sh`: `--update`, then `--data-health`, with a healthchecks.io ping on
  success and a `/fail` ping plus a Telegram message on failure (#188).
- Data health shows ex-day continuity per series (#179).

### Changed
- Migrations log in as a separate admin user (`MYSQL_ADMIN_USER`); the pipeline runs as a user
  that may only read and write rows; `alembic` is a runtime requirement (#188).
- Every rights issue is priced with NSE's formula, OLAELEC and TIL included (#186).
- Demergers and other special corporate actions get web-verified factors (#185).
- Adjustment events corrected: 73 redundant overrides removed, the JSLL split added, the 52-week
  cross-check joins renamed stocks (#184).
- Data health warns, instead of failing, on missing days from the last 3 days (#176).

### Removed
- The adjustment review list, review screen and override trial (#181).

### Fixed
- Renames NSE does not list are matched by ISIN, and events between two names are kept (#177).
- A gap is explained by an NSE action stored under any name of the stock (#178).
- The 52-week cross-check rejects a file for another day (#182); the review list skipped upward
  circuit gaps (#180) and had one item per event (#175).

## November 2026: cleanup programme (CL-00 to CL-43) and adjustment redesign

### Added
- Condition engine for user-built condition trees (#137); indicator resolver, `value_ago`,
  `value_on` and trading-date helpers (#134).
- Rights-issue adjustment like NSE's (#147); 20% gap flags with a per-symbol NSE lookup (#150).
- NSE's daily 52-week file stored (#155); `scripts/data_health.py` read-only checks (#160).
- `--load-mcap` defaults to today like `--update` (#142).

### Changed
- Adjusted prices are computed from raw prices and events and no longer stored (#151, #152).
- The cache holds only the approved indicators; the rest is computed when needed (#138); it is
  built in batches, gets same-run events, and failed builds or NSE block pages stop the update
  (#174).
- One plain function per indicator and one window helper (#133); one NSE client, one trading
  calendar, one parser per listing file (#132); one `use_session()` helper (#129); one date parser
  and symbol normaliser (#125).
- Daily update as plain step functions that commit after each step (#110, #141).
- Securities status follows the data, the SME listing is loaded, renamed stocks form one series,
  dead columns dropped (migration 013) (#161).
- Tests merged and renamed by module (#159); docs cut to a short README and two references (#162);
  CLAUDE.md slimmed and AGENTS.md added (#131).
- The dashboard only reads the Parquet cache and never runs the pipeline (#108, #109).

### Removed
- All prebuilt screeners; strategies use condition trees (#136).
- Unused ingestion, settings, data-service, model, upsert, screener, indicator, strategy and UI code
  with their tests (#119 to #124); Docker and publish files (#91).
- ETF and fund-unit prices (#146).

### Fixed
- Wilder ATR with full windows; costs read only from `config/costs.json` (#139).
- Benchmarks retry missed days, accept month-first dates and no longer cache recent 404s (#114,
  #115); calendar days without prices are reported (#116); safe database URL (#118).
- Import cycle between strategies and screeners (#128).

## November 2026: data rebuild from official NSE files (D-series)

### Added
- One polite download helper and file registry (#73); parsers for both Bhavcopy formats (#74);
  clean raw-first schema (#75).
- All raw Bhavcopy prices from 2016-11-21 (#76); market cap and an independent price check (#77);
  securities list and official renames (#78); official corporate actions and the 52-week
  cross-check (#56, #59, #79); the single daily `--update` (#80, #87).

### Changed
- One location per kind of file; a guard fails tests that write real files (#88).

### Removed
- The old ETL, screener scaffold and legacy scripts (#81, #87).

### Fixed
- Weekend and holiday special sessions loaded; fake holiday sessions rejected and purged (#30,
  #31).

## November 2026: first platform (Phases 0 to 2)

### Added
- Safety net and data foundation (#21); screener platform and strategy engine (#25, #27); agent
  rules, skills and MCP servers (#37, #42, #45).

## September and October 2026: prototype

### Added
- First Streamlit app, technical indicators, screeners and a 47-test QA suite (#2, #3, #9).

### Fixed
- Incremental updates no longer re-download everything (#12, #13, #14); restored candlestick
  charts (#16, #17).
