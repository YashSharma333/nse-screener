# Architecture

How the NSE screener works today: what the parts are, how data flows through them, and where each
part runs. Read it with [CLAUDE.md](../CLAUDE.md) (how to work), [ROADMAP.md](ROADMAP.md) (status
and what is next) and [DECISIONS.md](DECISIONS.md) (why it is built this way). Data, tables and
every command are detailed in [DATA_REFERENCE.md](DATA_REFERENCE.md); conditions and strategies in
[ENGINE_REFERENCE.md](ENGINE_REFERENCE.md). If this file disagrees with the code, the code wins.

**Last checked against the code and the live database:** 8 Dec 2026.

## 1. What it is

A private, end-of-day research platform for NSE (India) equities: long-only, delivery, no F&O. It

1. holds clean, split-adjusted daily data for every regular-series stock,
2. scans the stocks with conditions the user composes (every period, source, threshold and ratio is
   a parameter; there are no prebuilt screeners),
3. turns a condition into a complete trading strategy and backtests it honestly (costs, slippage,
   no look-ahead, dividends as cash).

One maintainer uses it; the code is also a learning and portfolio project, so readable code and
plain docs matter as much as features.

## 2. Glossary

| Word | Meaning |
|---|---|
| Condition | A saved tree of parts (prices, indicators with custom numbers, index prices, math, comparisons, groups) that is true or false per stock per day. |
| Strategy | A complete trading plan: entry (a condition), exit, stop, sizing, costs (`StrategySpec`). |
| Signal | The entry condition is true at the close of day `t`. |
| Trade | A signal that was taken, filled at the open of `t+1`. |
| Event | An applied corporate action in `adj_factors` (official, or an approved override). |
| Benchmark | An NSE index used for relative strength and index conditions. |
| Bhavcopy | NSE's daily price file for all traded securities. |

## 3. Data flow

```
NSE archives: Bhavcopy (two formats), PR bundles (market cap), EQUITY_L and SME_EQUITY_L,
              symbolchange, index closes, 52-week file, corporate actions (main board and SME)
        |
        v
  src/ingestion/      nse_files.py is the one polite download helper (retries, date check)
        |
        v
  MySQL               daily_prices, securities, symbol_changes, corporate_actions,
                      adj_factors, jump_flags, benchmark_prices
        |
        v
  src/etl/            adjust.py (applied events) + adjusted_prices.py (computed, never stored)
        |
        v
  src/db/data_service.py  ->  data/processed/indicators.parquet (+ indicators.meta.json)
                               data/processed/benchmarks.parquet
        |
        v
  src/conditions/ (condition trees)  ->  src/strategies/ (StrategySpec, signals, risk, costs)
        |                                  -> src/backtest/ (price file, candidates, portfolio, runs)
        v
```

Data flows one way. Readers (the UI, and later the API) read only the Parquet files and never open
MySQL; a test enforces it.

### The daily routine

`python run_pipeline.py --update` (`src/etl/daily_update.py`) runs 8 steps and stops at the first
failure with a message naming the step:

| # | Step | What it does |
|---|---|---|
| 1 | `load_prices` | Bhavcopy from the day after the last loaded date up to today; retries old gaps |
| 2 | `market_cap` | Market cap from the PR bundles (from 2024-02-01) |
| 3 | `refresh_reference_data` | Both listing files, renames, official corporate actions |
| 4 | `check_bogus_sessions` | Report-only check for copied sessions |
| 5 | `refresh_benchmarks` | Index closes |
| 6 | `check_jump_flags` | 20% overnight gaps, asked to NSE by symbol |
| 7 | `refresh_adjustment_events` | Applied events from official actions and overrides (committed before step 8) |
| 8 | `rebuild_indicator_cache` | Rebuilds the Parquet cache when its inputs changed |

On the server, `scripts/nightly_update.sh` runs `--update`, then `--data-health`, and sends an
alert when either fails (section 8).

## 4. Modules

| Path | Role |
|---|---|
| `run_pipeline.py` | The CLI. Every data operation is one flag; `--help` lists them. |
| `src/ingestion/` | `nse_files.py` (downloads), `bhavcopy_parser.py`, `price_loader.py`, `mcap_loader.py`, `securities.py`, `renames.py` (rename chains, `join_renamed_stocks`), `benchmark.py`, `week52.py`, `corporate_actions*.py`. |
| `src/db/` | `models.py`, `session.py` (`build_database_url`), `upsert.py` (dialect-agnostic upsert), `data_service.py` (the cache build, 50 stocks per batch). |
| `src/etl/` | `daily_update.py` (the 8 steps), `adjust.py` (applied events, report-only jump lists), `adjusted_prices.py`, `jump_flags.py`, `continuity.py`, `bogus_sessions.py`. |
| `src/computation/` | `indicators/` (one function per indicator, `resolver.py`, `pickers.py`, `price_helpers.py`, `grouped.py`) and `cache_reader.py` (the readers' only way into the cache). |
| `src/conditions/` | `nodes.py` (the tree, checked on load), `evaluate.py`, `groups.py`, `storage.py`. |
| `src/strategies/` | `spec.py`, `signals.py`, `risk.py`, `costs.py`, `cli.py`; strategy files in `strategies/library/`. |
| `src/backtest/` | `prices.py` (the ten-year price file reader and token), `dividends.py` (cash dividends from NSE's text), `simulate.py` (one trade walked forward), `candidates.py` (stage A), `portfolio.py` (stage B and the equity curve), `results.py` (run record, summary, run folders), `cli.py` (`run`, `list`, `show`). Written by the command line only; the price file is built by `run_pipeline.py --backtest-prices` ([decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web)). |
| `src/history/` | `runs.py` (run records in `data/runs/`), `matches.py` (matches per day in `data/history/`), `reconcile.py` (comparison with Chartink exports), `cli.py`. Written by the command line only, never by the API ([decision 39](DECISIONS.md#39-p4-records-and-history-in-files-rs-rating-as-a-field-chartink-waits-for-the-owner)). |
| `config/` | `settings.py` (every tunable number and path), `costs.json`, `adjustment_overrides.csv`. |
| `scripts/` | `data_health.py`, `verify_prices.py`, `crosscheck_52w.py`, `check_nse_reports.py`, `backup_db.sh`, `nightly_update.sh`, `mcp_*.sh`. |
| `migrations/versions/` | Alembic 001 to 013 (head `e1f2a3b4c5d6`). |
| `api/` | Read-only FastAPI app (`api/main.py`, `deps.py`, `schemas.py`, `routes/`): `/api/health`, `/api/meta`, `/api/scan`, `/api/history`, `/api/scans`, `/api/catalog`, `/api/conditions/check`, `/api/stocks/{symbol}` and `/api/explain`. See "API" below. |
| `tests/` | Offline tests only (SQLite and `tmp_path`), one file per module. |

## 5. Data rules

These rules came from real failures; never undo them.

1. **Every calendar day is probed**: NSE holds weekend and holiday special sessions.
2. **The date inside a file must equal the requested date**: on non-trading days NSE serves
   another day's file.
3. **A 404 within the last 3 calendar days is never cached as a holiday**; the next run retries.
4. **Raw prices are never modified and price history is never deleted.**
5. **Adjustment factors come only from NSE's official corporate actions** (main board and SME
   lists) and the reviewed overrides in `config/adjustment_overrides.csv`. Unexplained jumps and
   gaps are only reported.
6. **Adjusted prices are computed, never stored**, from raw prices and `adj_factors`; a new event
   takes effect at the next cache build.
7. **Every regular series is loaded** (EQ, BE, BZ, SM, ST), delisted stocks included; fund units
   (ISIN starting `INF`) are not loaded. Market cap is NULL before 2024-02-01 and never guessed.
8. **Two Bhavcopy formats**: the old one until 2023-12-29, UDiFF from 2024-01-01.
9. **Renamed stocks** keep their raw names in `daily_prices`; the cache build joins them into one
   series under the current name when the ISIN issuer code (first 7 characters) matches.

## 6. Database

MySQL 8 is the production database; SQLite is used in offline tests (SQL written for MySQL needs a
compile test or the MySQL CI job). Schema changes go through Alembic only.

| Table | Holds | Rows (live, 8 Dec 2026) |
|---|---|---|
| `daily_prices` | Raw OHLCV per symbol per date, `series`, `isin`, `prev_close`, `market_cap` | 4,949,992 (4,166 symbols, 2,491 dates, 2016-11-21 to 2026-12-07) |
| `securities` | Both listing files; status `active` / `inactive` from the prices | 3,241 |
| `symbol_changes` | Official renames plus ISIN-matched renames NSE's file lacks | 573 |
| `corporate_actions` | Official actions, one row per part, exact `price_factor` | 24,638 |
| `adj_factors` | The applied events | 1,297 |
| `jump_flags` | 20% gaps and what NSE said when asked by symbol | 1,271 |
| `benchmark_prices` | Index closes | 12,455 (5 indexes) |

### Database users

| User | Rights on `nse_screener` | Used by |
|---|---|---|
| `nse_admin` | All (tables, indexes) | Alembic migrations (`MYSQL_ADMIN_USER`) |
| `nse_app` | SELECT, INSERT, UPDATE, DELETE | The pipeline and the nightly job (`MYSQL_USER`) |
| `nse_readonly` | SELECT | Backups and the read-only MCP server |
| `nse_agent` | SELECT, INSERT, UPDATE, DELETE | The `mysql_write` MCP server (development only) |

The SQL to create them is in the README, "Database users". Settings come from `.env`; the names are
listed in `.env.example`, never the values.

## 7. Indicator cache

- `data/processed/indicators.parquet` holds the last `INDICATOR_HISTORY_YEARS` (2) years plus 300
  warm-up bars, so every kept row has complete long averages. `indicators.meta.json` records the
  schema version, the window, the newest price date, the event count and the newest benchmark date;
  when any of them changes, the cache is rebuilt.
- It is built 50 stocks at a time (peak memory about 360 MB) and swapped in atomically.
- Stored columns: the price columns plus 15 indicators (`PRECOMPUTED_INDICATORS`): SMA of close
  20, 50, 200; EMA of close 9, 10, 20, 50, 200; Bollinger Bands (20, 2) upper and lower; SMA of
  volume 20 and 50; RSI 14; the prior-day 252-day high and low. Everything else is computed on
  demand by `cache_reader.load_with_indicators`, which never writes the cache.
- `INDICATORS_SCHEMA_VERSION` (now 8, in `src/computation/indicators/calculator.py`) is bumped
  whenever cached columns or their formulas change.
- Every shift and rolling window runs inside one stock; a value on day `t` uses data up to the
  close of `t` only. Because each stock's rows are together, rolling, shift and WMA run as one pass
  over the whole column and blank each stock's first rows (`grouped.row_in_stock`). The rolling
  std (Bollinger bands) computes each window from its own values (`grouped._window_std`): pandas'
  running sums would carry rounding error from one stock into the next, so a stock's value would
  depend on the batch it was computed in.
- Each Parquet row group holds whole stocks (one build batch). Readers that need many stocks use
  `cache_reader.iter_stock_batches`, one batch at a time, so the whole cache is never one
  DataFrame; a scan of every stock peaks at about 225 MB for the whole process. A one-day scan
  reads only each stock's newest rows its condition needs (`src/conditions/history.py`,
  decision 31).

## 8. Conditions, strategies and backtests

- A **condition** is a JSON tree (number, field, index close, indicator with custom numbers,
  window max/min/sum/count, math, function, compare incl. crossed above/below, group all/any/any
  1/any 2), checked when loaded (no `eval`). Not enough history means false.
- A **strategy** (`StrategySpec`, `strategies/library/*.json`) has a condition tree as its entry,
  plus exit, stop, sizing and costs. Lifecycle: draft, candidate, approved, retired.
- **Backtest rules (locked):** signal at the close of `t`, fill at the open of `t+1`; stop and
  target in the same bar means the stop was hit first; gaps through a stop exit at the open; costs
  and slippage always on (Zerodha rates in `config/costs.json`, 10 bps slippage); every result
  carries a `survivorship_biased` flag; every random process is seeded.
- The **backtest engine** (`src/backtest/`, [decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web)) runs in two stages: stage A streams the ten-year price file and walks every entry signal to its exit stock by stock; stage B takes or skips the candidates (one position per stock, position and risk limits, cash, costs, dividends) and marks the equity. Runs are folders under `data/backtests/`, written only by `python -m src.backtest.cli`; the API reads them and the web app shows them (`/backtests`, `/backtests/<run id>`). The rules in plain words are in [ENGINE_REFERENCE.md](ENGINE_REFERENCE.md#backtests).

## 9. Where it runs

| Place | Role |
|---|---|
| **Server** (Oracle Cloud free VM: Ubuntu 26.04, 2 vCPU, 1 GB RAM, 4 GB swapfile + 475 MB zram) | Production. MySQL 8.4 (local connections only, no binary log, 64 MB buffer pool), the project under a dedicated `nse` user, the nightly job, the scanner page behind nginx (HTTPS). SSH with keys only. Every configuration file is in [`deploy/`](../deploy/README.md). |
| **Laptop** | Development: code, offline tests, pull requests, scans against a copy of the server's cache (README, "Developing on a laptop"). Its MySQL copy is retired once the server has proven itself. |
| **GitHub Actions** | ruff, pytest on Python 3.11 and 3.12 (coverage at least 70%), a MySQL job running Alembic upgrade, downgrade, upgrade and `pytest -m mysql`. |

### Serving the API and the web app (prepared, not deployed)

`deploy/` holds `nse-api.service` (uvicorn, one worker, `127.0.0.1:8000`, memory limits in decision 32), the nginx example (login, `/api/`, static `web/dist` from `/srv/nse-web/current`), `scripts/deploy_web.sh` (release folders, atomic switch, keeps 3, prints the rollback command) and `scripts/smoke_api.py` (checks every route, and that a call without the login gets 401). The `web` CI job uploads `web/dist` as the `web-dist` artifact (14 days). The steps and their order are in `docs/superpowers/plans/2026-12-16-deploy.md`.

### The nightly job

A systemd timer (`nse-nightly.timer`, once a day at 23:59 IST) starts `nse-nightly.service`, which
runs `scripts/nightly_update.sh` as `nse`: `--update`, then `--data-health`. Success pings a
dead-man check (healthchecks.io), which alerts by email when no ping arrives; a failed step pings
its `/fail` address and sends a Telegram message, and the job exits with that step's code. A late
NSE file is picked up the next night (data rule 3). The job's long reads can pause in swap, so
MySQL waits up to 10 minutes for a slow reader (`net_write_timeout`, `deploy/mysql/zz-nse.cnf`).
Server backups: `scripts/backup_db.sh` (DB
dump, newest 5 kept).

### Memory budget on the server

Measured on 9 Dec 2026 ([decision 32](DECISIONS.md#32-the-server-is-tuned-for-1-gb-of-ram)):

| Part | Memory |
|---|---|
| MySQL (64 MB buffer pool) | about 70 MB |
| Ubuntu, Oracle Cloud agent, kernel | about 200 MB |
| Scanner page: idle / during a scan | about 80 MB / about 230 MB |
| Nightly job (update + cache build, peak) | about 700 MB, partly in swap |
| Swap | 475 MB zram (lz4, about 4:1, used first) + 4 GB swapfile on the network volume |

The page and the nightly job may run together: the page is protected from reclaim up to 150 MB and
limited to 650 MB; the nightly job runs at lower CPU and disk priority and has no memory cap (a cap
would only push it into swap). Scans run one at a time and stop after `SCAN_TIME_LIMIT_SECONDS`
(120 s). Deploy a merged pull request as described in
[`deploy/README.md`](../deploy/README.md) (about 15 s of downtime).

### API

| Endpoint | What it does |
|---|---|
| `GET /api/health` | Always 200: `ok`, `data_date` (null without a cache), `stale`. |
| `GET /api/meta` | Data date, series list, default series, scan time limit and `value_columns_max`; 503 until the cache exists. |
| `POST /api/scan` | Scans the newest day with a condition tree; rows, `part_counts`, `series_stocks`. |
| `POST /api/history` | The stock-by-day grid of a condition over the last days (`days`, `series`); one at a time with scans; nothing stored ([decision 40](DECISIONS.md#40-the-history-table-the-api-computes-it-on-demand-and-stores-nothing)). |
| `GET /api/scans` | The saved strategy library, with each entry condition and readable lines. |
| `GET /api/backtests`, `/api/backtests/{run_id}`, `/trades`, `/equity` | Saved backtest runs written by `python -m src.backtest.cli` (read-only): the list, one run's record, a page of its trades, its daily equity. |
| `GET /api/catalog` | What the rule builder's picker offers, generated from the engine. |
| `POST /api/conditions/check` | Validates a tree: `ok` with readable lines, or `errors` with paths. |
| `GET /api/stocks/{symbol}` | One stock's bars, SMA/EMA lines and latest facts. |
| `POST /api/explain` | Which rules of a tree pass for one stock, by path. |

`api/` is a thin read-only HTTP layer over the same engine the scanner page uses (run: `uvicorn api.main:app --host 127.0.0.1 --port 8000`; it needs the cache under `data/processed/`, and without one every data route answers 503). It reads only the Parquet cache and its meta file, `benchmarks.parquet`, the strategy library JSON files and the saved backtest runs, never MySQL, and never writes: it may not import `src.db`, `src.ingestion` or `src.etl` (`tests/test_ui_read_only.py` checks `api/` as well as `ui/`). A **path** names a part of a condition tree: the root is `""`, children are `"0"`, `"1.0"` (list indexes after `children`); the format and `true_false_paths` are in [ENGINE_REFERENCE.md](ENGINE_REFERENCE.md). `seconds` in a scan answer is the duration of the original scan, also when the answer is served from the result memory. A symbol that is not in the cache (a 404) is never remembered, so probing odd symbols cannot fill the stock memory.

Limits: a posted condition may have at most `API_CONDITION_NODES_MAX` parts (objects in the JSON, counted before validation; the largest library strategy has 82, the cap is 300): `/api/scan` and `/api/explain` answer 422, `/api/conditions/check` answers `ok: false` with path `""`. Every error answer is `{"detail": text}` (`ErrorResponse`, declared per route in OpenAPI); a bad request is a 422 with one readable sentence, `/api/conditions/check` answers a malformed body with `ok: false`, and an unexpected error is a JSON 500 without details. Memory on the 1 GB server, measured: importing the API about 145 MB; one worst-case scan answer about 4 MB, so the result memory (`SCAN_CACHE_ENTRIES` = 16) about 64 MB at most; one remembered stock about 1.5 MB, so `API_STOCK_CACHE_ENTRIES` = 16 about 24 MB; cold stock loads are queued (`API_STOCK_LOADS_MAX` = 2, each holds 10 to 20 MB while it reads). Together about 235 MB before a scan's own batches.

Every route sits under `/api`; docs are at `/api/docs`. `/api/health` always answers 200 (`stale` after `API_STALE_DAYS` days); `/api/meta` answers 503 until the cache exists and is remembered until `cache_reader.cache_token()` changes. No CORS and no login: nginx serves the page and the API from one origin.

`POST /api/scan` (`api/scanning.py`, `api/routes/scan.py`) takes `{"condition": tree}` and scans the newest day with `with_counts=True`. The answer holds the rows of every series (the page filters), `series_stocks`, `part_counts` per rule path, and the value columns of the switched-on compares (at most `SCAN_VALUE_COLUMNS_MAX`). One scan runs at a time: a busy lock answers 429 with `Retry-After: 5` (the lock is taken without waiting); the time limit answers 408; a bad tree or one with every rule switched off answers 422 with a text detail; no cache answers 503. Finished answers (plain rows, never DataFrames) are kept in an LRU of `SCAN_CACHE_ENTRIES`, keyed by the condition (`src/conditions/key.py`: labels and notes ignored, switches kept) and the cache token, and are served without taking the lock. A stopped or failed scan is never stored.

`POST /api/history` (`api/routes/history.py`, `run_history` in `api/scanning.py`) takes `{condition, days, series}` and returns `days` (ISO dates, oldest first), `counts` (true count per day), up to `API_HISTORY_GRID_ROWS_MAX` (500) `rows` of `{symbol, series, days_hit}` (indexes into `days`), `total_stocks` and `truncated`. It takes the same lock as a scan (429 with `Retry-After` while a scan or history runs), the same time limit (408), the same size cap and 422 rules (`days` outside 1 to `API_HISTORY_GRID_DAYS_MAX` = 120, an unknown or empty `series`), keeps answers in the same LRU keyed by condition, days, series and cache token, and writes nothing. The web app calls it from the History view (`useHistory`, `HistoryPanel`, `HistoryGrid`).

`GET /api/backtests` (`api/backtests.py`, `api/routes/backtests.py`) reads the folders under `BACKTESTS_DIR` that `python -m src.backtest.cli run` writes, directly from `run.json` and the two Parquet files: the API imports nothing from `src.backtest` (the engine reads MySQL for dividends) and writes nothing (a test compares the folder before and after every route). The list gives each run's strategy, parameters, summary and `survivorship_biased`, newest first, `[]` when there is no folder; `/{run_id}` adds the strategy, the resolved cost rates, the skip counts and the dividend rows left out; `/trades` takes `limit` (1 to `API_BACKTEST_TRADES_MAX` = 500, default 100), `offset`, `sort` (a trade column, ties by entry date then symbol), `descending` and `series`, and answers the page and the `total` after the filter; `/equity` answers parallel lists. A run id must be 12 lowercase hex characters (checked before any path is built); anything else, an unknown run or a folder missing the file asked for answers 404; a bad `limit`, `offset`, `sort` or `series` answers 422.

`GET /api/scans` (`api/routes/conditions.py`) lists the strategy library (`STRATEGY_LIBRARY_DIR`, read by `src/strategies/library.py`; a broken file is skipped with a warning): `id` is the file stem, `condition` the entry condition as a tree, `lines` one readable line per true/false part with its path and effective `on` flag, `last_count` is always null until nightly results are stored. `GET /api/catalog` (`api/catalog.py`) is what the rule builder's "+" picker offers, generated from the engine (the `Literal` types of the parts, including `index_fields` for the index price names, `describe_indicators()`, and the index names from the small benchmarks file, `[]` without it); `test_every_catalog_entry_is_valid` parses a minimal compare for each entry so a hand-typed drift cannot happen. It reads no indicator Parquet. `POST /api/conditions/check` takes `{"condition": any JSON}` and always answers 200: `ok` true with `lines`, or `ok` false with `errors` of `{path, message}`. A path keeps only the list indexes after `children` ("1.0"; "" for the root or a whole-tree error such as every rule being off); errors are distinct per (path, message), at most `API_CHECK_ERRORS_MAX`. The "effective on" rule is shared with `explain_tree` (`paths.active_parts`). A body of `/api/scan` that is not an object with a `condition` object answers 422 with one text sentence.

`GET /api/stocks/{symbol}?days=250` (`api/stocks.py`, `api/routes/stocks.py`) returns one stock's newest `days` bars (oldest first, 1 to `API_HISTORY_DAYS_MAX`, else 422), the SMA 50, SMA 200 and EMA 20 lines aligned one value per bar (null where not defined), the stock's `series`, and the facts of the old detail page (`high_52w`, `low_52w`, `market_cap_crore`, `avg_volume_20`, `rsi_14`, `change_1d`). The specs and the number building live in `src/computation/stock_detail.py`. The symbol is stripped and upper-cased and must be 1 to 20 letters, digits, `&`, `-` or `_` (else 422, so odd input never reaches the cache reader); a symbol not in the cache answers 404 `Unknown symbol`; no cache answers 503. Memory: a load reads only that one symbol, and the LRU (`API_STOCK_CACHE_ENTRIES`, keyed by symbol and cache token) keeps plain lists of at most `API_HISTORY_DAYS_MAX` bars per stock (measured at about 1.5 MB per stock for 2600 bars, so the 16 default entries are about 24 MB at most), never a DataFrame; each request slices the remembered lists, so a different `days` does not reload. `POST /api/explain` takes `{"symbol", "condition"}` and returns `{"lines": explain_tree(...)}` (path, text, on, passed, left, right; numbers are null when not finite), run on that stock's whole history (an EMA or RSI starts at the first row, so it is not trimmed); the 404/422/503 rules are the same, and a bad tree or a tree with every rule off answers 422 with a text detail. A bad `/api/stocks` or `/api/explain` request answers 422 with one text detail like `/api/scan`.

### Web app (`web/`)

A static React + TypeScript app (Vite build, Tailwind, shadcn/ui, TanStack Query, React Router). The
server never runs Node: the app is built elsewhere and only `web/dist` is served (plan 3; nothing is
deployed yet). It calls the API with relative `/api` URLs (same origin, no CORS); in development Vite
proxies `/api` to `127.0.0.1:8000`.

| Folder | What it holds |
|---|---|
| `src/api` | `client.ts` (`apiGet`/`apiPost`, every failure becomes an `ApiError {status, detail, retryAfter?}`), `hooks.ts` (health every 60 s, meta, scans, catalog, rule lines), `queryClient.ts` (no retry on 404, 408, 422, 429 or 503), `schema.d.ts` (generated). |
| `src/model` | The condition tree as pure functions: `parseTree`, `countParts`, paths, edits, undo history, library samples. No React. |
| `src/store` | `localStorage` stores for My scans and the watchlist behind `useSyncExternalStore`. |
| `src/format` | Money, percent and date formats. |
| `src/components`, `src/pages` | Layout (header, data badge, theme, error boundary), scan cards and the import dialog, the Scans page, the Screener page (group view, filters, results table, hover chart, run bar); later PRs add the rule builder, stock drawer and watchlist. |

Types: `web/openapi.json` is written by `scripts/dump_openapi.py` from the live app and committed;
`tests/test_dump_openapi.py` fails when it is out of date; `npm run types` turns it into
`src/api/schema.d.ts`. The OpenAPI schema types a condition as a plain object, so the tree types in
`src/model/tree.ts` are written by hand and the three library files pin them.

The Screener keeps the tree in React state and posts it unchanged to `POST /api/scan` through `useScan`
(a hook, not TanStack Query: busy answers retry with `Retry-After` up to 6 times and can be cancelled).
Series and market-cap filters, sorting, symbol search and CSV run in the browser on the rows of the one
answer; `model/universe.ts`, `csv.ts` and `urlState.ts` are pure. Filters and sort live in the URL, never
the tree. A scan with no matches shows `explainZero` (the rule with the fewest passing stocks per series)
instead of an empty table.

Rule builder: `model/catalog.ts` turns the API catalog into labels, defaults and the picker entries (no
indicator, field or operator name is typed in the app; a test greps for them). `RuleLine` shows a rule
as clickable words; every change (words, "+" picker, paste, notes, move, duplicate, delete, JSON
editor, undo and redo) is one pure tree edit that goes through the Screener's single edit path, which
also makes the first-edit copy of a library scan. The part cap (300, params counted) is checked on
every write path. `useCheck` sends the tree to `POST /api/conditions/check` 400 ms after the last edit
and keys answers by tree and path, so an answer for an older tree never shows. The router is a data
router (`createBrowserRouter`) because the leave guard uses `useBlocker`; `LeaveGuard` uses
`UNSAFE_DataRouterContext` only to skip the blocker under a plain router (tests). Clipboard, JSON and
import text are untrusted: parsed with `parseTree` (strict, unknown keys refused) and never shown.

How a rule reads and the phone layout: each operand is "day, then subject": `daysAgoText` gives `Daily` for 0 or a missing `days_ago` and `N day ago` otherwise (`DayEditor` keeps the accessible name `<Side> days ago`); an indicator is written `NAME(source, params)` with the brackets and commas as plain text; text-only parts (window, math, func) and the grey sentence still use `describeOperand` ("N days ago"). The first part of an operand (day word, name and `(`, or day word, field and the price/index switch) is one unbreakable unit, a long call wraps only between its parts, and below 640 px (Tailwind `max-sm`) every word button, the switch and the row actions are 40 px tall. `useIsPhone` (`(max-width: 639px)` through `useSyncExternalStore`; the table is used when `matchMedia` is missing) makes `ResultsTable` draw `ResultsCards` from the table's own sorted, searched rows: 100 cards at a time with Show more (reset when the rows change; the card of the open drawer symbol is always drawn, so up/down stepping and focus return work), a Sort by select (Symbol ascending; Close, % Change, Market cap descending; Default order; a value-column URL sort shows as a disabled "Another column") and `Columns` hidden. Layout at 375 px was checked only by class tests (jsdom has no layout, Playwright cannot run on the server); nobody has seen it on a phone yet.

Backtest pages: `/backtests` (`pages/Backtests.tsx`) lists the saved runs from `GET /api/backtests` (`useBacktests`) as cards, newest first, each with a survivorship note; `/backtests/:id` (`pages/Backtest.tsx`) shows one run: the facts, an always-visible survivorship notice, summary tiles with price and total return separately, the equity curve (`components/backtest/EquityChart.tsx`, Lightweight Charts loaded on demand), the trades (`TradesTable.tsx`: 50 a page, `useBacktestTrades` with the sort, direction and series in the query, cards on a phone, a symbol opens the stock drawer without "why it matched") and a collapsed "How this was run" panel with the recorded cost rates, the skips and the strategy JSON. Nothing starts a backtest from the web.

Stock drawer and watchlist: a results row opens `StockDrawer` (shadcn Sheet; the open symbol is Screener state, not in the URL);
`/stock/:symbol` renders the same `StockBody` as a page (no "why it matched", which needs a scan). `useStock`
asks `GET /api/stocks/{symbol}?days=N` (symbol sent as the API expects it, 4xx not retried, the chart of the
previous range stays while another range loads); "All" is 2,600 bars, the API maximum. `useExplain` posts the
tree and symbol to `POST /api/explain`. Chart data shapers (`chartData`) drop out-of-order and duplicate
dates; `lightweight-charts` is a separate lazy chunk and re-themes with `applyOptions`. The Watchlist page
creates a `useStock(symbol, 63)` per row only once the row is in view (`useInView`; without
IntersectionObserver every row counts as in view).

The drawer follows its title after 150 ms when stepping between symbols (held arrow keys do not step), so fast stepping does not send a request per row; a failed chart import shows a short alert.

Bundle budget: `web/bundle-budget.json` holds the limit (main chunk 250 kB gzipped, about 154 kB now) and the
name of the lazy charts chunk; `scripts/checkBundle.mjs` reads the real `web/dist` and fails when the main
chunk is over the limit or the charts code has moved into it. CI runs it after Build.

End-to-end test: `web/e2e/scan.spec.ts` (Playwright) answers every `/api` call from `web/e2e/fixtures/`,
which `scripts/record_e2e_fixtures.py` writes from the real FastAPI app over the API tests' fake cache
(deterministic: sorted keys, rounded floats, fixed `seconds` and "today"). `tests/test_e2e_fixtures.py`
regenerates them and fails when they differ, so the frontend tests cannot drift from the API. An
unanswered `/api` call fails the test.

Rules the browser mirrors from the engine: a rule's path is `""` for the whole condition and `"1.0"`
for the first child of the second part, counted in the original tree with switched-off parts included;
the part limit (300) counts every JSON object including `params`, like the API. The browser never
evaluates a condition: it edits the tree and posts it unchanged. Storage failure never blanks the app
(corrupt text is kept once in `<key>.broken`; a different `version` is never overwritten and the list
stays in memory only; a full store reports once).

## 10. Security model

- The web app and the API sit behind one HTTP Basic login in nginx (HTTPS only; the password file lives only on the server; `/robots.txt` is open). The API listens on `127.0.0.1` only, so nginx is the only way in ([decision 35](DECISIONS.md#35-the-api-and-the-web-app-run-next-to-streamlit-behind-one-nginx-login)). `/api/scan` and `/api/explain` are rate-limited in nginx.
- The repository is public: no secrets, `.env`, data exports or personal data are committed.
- Each job has its own database user with only the rights it needs; readers never write data.
- The server accepts SSH keys only; MySQL listens on the server itself only.
- Pull requests are opened by agents and merged only by the maintainer.
