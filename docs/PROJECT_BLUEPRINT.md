# NSE Screener: Project Blueprint

**Purpose of this file:** the single, complete picture of the project for any AI agent or human
who joins. Read it together with `CLAUDE.md` (the rules). `CLAUDE.md` says HOW to work; this file
says WHAT is being built, WHY, what exists today and in what order the rest gets built. Data and
commands are detailed in [DATA_REFERENCE.md](DATA_REFERENCE.md), conditions and strategies in
[ENGINE_REFERENCE.md](ENGINE_REFERENCE.md).

**Last updated:** 30 Nov 2026, after the cleanup programme (CL-00 to CL-43). Section 13 is the
current status, section 13b is history. If something here disagrees with the code, the code
wins: say so in your PR and fix this file.

---

## 0. Read this first (one-page summary)

- **What it is:** a private NSE (India) end-of-day stock scanner (conditions the user builds),
  strategy engine and (later) backtester. Long-only, delivery, no F&O. Python, MySQL, Parquet,
  Streamlit.
- **Who it is for:** one maintainer, a Python learner who also uses it as a Data Analyst
  portfolio project. Code and docs must be easy to read and learn from.
- **What it is building toward:** clean data for every regular-series NSE stock, user-built
  conditions with no hard-coded numbers, and an honest backtester that answers "does this strategy
  make money and how deep is the worst drawdown". The scanner is a Chartink-style builder; there are
  no prebuilt screeners.
- **Where it stands:** the data foundation and the cleanup programme are finished. Official raw
  prices from 2016-11-21, market cap, both NSE listing files, renames joined into one series,
  official corporate actions with computed adjusted prices, a read-only data-health proof, one
  daily `--update`. The next phase is the database decision (N-1) and the private server (N-2);
  the backtest engine follows.
- **How work is done:** the maintainer reviews and merges every pull request. AI agents
  implement on task branches and never merge. Database work follows the "Working on the real
  database" section of `CLAUDE.md` (backup first).

## 0a. The story so far

**Start (Phases 0 to 2):** a Streamlit app for about 500 NIFTY stocks with three years of
weekday data, 20 prebuilt screeners, a strategy specification, risk and cost modules and about 240
tests. No backtest engine, no rename handling, no special sessions.

**Data rebuild (Nov 2026, T64 to D14):** NSE's special weekend sessions were missing, NSE served
the previous day's file on holidays (197 fake sessions), renamed stocks split their history and
split factors were guessed from price jumps. An audit on 19 Nov showed the data was unsafe, so it
was rebuilt from official NSE files only (the D-series, section 13b): every calendar day probed,
the date inside each file checked, every regular series loaded, delisted stocks kept, official
corporate actions as the only source of adjustment factors.

**Cleanup programme (CL-00 to CL-43, 23 to 30 Nov):** 44 tasks that made the code small and
readable before new features. The prebuilt screeners were dropped in favour of user-built
condition trees (CL-24B, CL-24C); the indicator cache was cut to the price columns plus 15
approved indicators (CL-25); adjusted prices stopped being stored and are computed from raw
prices and the applied events (PRs 151, 152); 20% gap flags with a per-symbol NSE lookup and a
review screen for adjustment disagreements were added (PRs 150, 155 to 158; the review list and
screen were removed again in December 2026); the tests were
reorganised by module (CL-34 to CL-36); a re-runnable data-health report was added (CL-37);
securities now come from both NSE listing files with a status that follows the data, and renamed
stocks are one series in the cache (CL-38, CL-39); the docs were cut to three files (CL-40, CL-41)
and the agent skills finished (CL-42).

## 1. The goal in one paragraph

A private, end-of-day research platform for NSE equities, long-only delivery, no F&O. It must (1)
hold clean, split-adjusted daily data for every regular-series stock, (2) scan them with
conditions the user composes (every period, source, threshold and ratio is a parameter), (3) turn
a condition into a complete trading strategy and backtest it honestly (costs, slippage, no
look-ahead), answering "does this make money, and how bad does it get" (CAGR, max drawdown,
expectancy), and eventually (4) let the user build scanners in a Chartink-style no-code screen.
Streamlit now, possibly React much later. Private use only.

## 2. Who the code is written for

- A Python learner targeting Data Analyst roles; the repo is also a portfolio piece, so readable
  code and clear docs matter as much as features.
- Plain names, short functions, a "why" comment wherever logic is not obvious. No clever
  one-liners. PR texts explain new concepts in simple English.
- Development machine: a MacBook Air, 16 GB RAM, Python 3.14 locally; CI runs 3.11 and 3.12. Code
  must run on all three.
- All development is done with Claude Code. Broker for costs: Zerodha. No paid market-data feed.

## 3. Words with exact meanings

| Word | Meaning |
|---|---|
| Condition | A saved tree of parts (prices, indicators with custom numbers, index prices, math, comparisons, groups) that is true or false per stock per day. Replaces the old word Screener. |
| Strategy | A complete trading plan: entry (a condition), exit, stop, sizing, costs. |
| Signal | The entry condition is true at the close of day `t`. |
| Trade | A signal that was actually taken (filled at the `t+1` open). |
| Event | An applied corporate action in `adj_factors` (official, or an approved override). |
| Benchmark | An NSE index used for relative strength (NIFTY 50, 100, 500, Midcap 150, Smallcap 250). |

## 4. Tech stack and environment

- Python, pandas, numpy, SQLAlchemy 2, Alembic, PyMySQL, pyarrow (Parquet), pydantic v2, plotly,
  Streamlit, requests; all pinned in `requirements.txt`. Add a library only when really needed,
  pinned and justified in the PR.
- MySQL 8 is the production database; SQLite is used in offline tests. **SQLite is not MySQL**:
  SQL written for MySQL needs a compile test or the MySQL CI job (this caused a real bug, PR #41).
- CI (GitHub Actions, `.github/workflows/python-app.yml`): ruff lint and format, pytest on 3.11
  and 3.12 (coverage at least 70%), and a MySQL 8 job running Alembic upgrade, downgrade, upgrade
  plus `pytest -m mysql`.
- The repo is **public**: never commit `.env`, `.xlsx`, `.csv` exports, data or tokens.

### MCP servers (configured in `.mcp.json`)

| Server | Use | Rule |
|---|---|---|
| `mysql` | Read-only SQL through a `SELECT`-only user | Check data and verify claims. Never try to write. |
| `mysql_write` | Data fixes (INSERT, UPDATE, DELETE only, no schema changes) | Backup first (`scripts/backup_db.sh`), preview with SELECT; the maintainer approves price-history deletes, DROP/TRUNCATE and changes over 10,000 rows. |
| `github` | Issues and pull requests | Open PRs and issues. **Never merge.** |

## 5. Architecture at a glance

```
NSE archives: Bhavcopy (2 formats), PR bundles (market cap), EQUITY_L and SME_EQUITY_L,
              symbolchange, index files, 52-week file, corporate-actions API
        |
        v
  src/ingestion/  (nse_files.py: the one polite download helper with retries and a date check)
        |
        v
  MySQL: daily_prices, securities, symbol_changes, corporate_actions, adj_factors,
         jump_flags, benchmark_prices
        |
        v
  src/etl/adjust.py (applied events) + src/etl/adjusted_prices.py (computed, never stored)
        |
        v
  src/db/data_service.py  ->  data/processed/indicators.parquet (+ indicators.meta.json)
  (renamed stocks joined into one series; 15 approved indicators, the rest computed on demand)
        |
        v
  src/conditions/ (condition trees)  ->  src/strategies/ (StrategySpec, signals, risk, costs)
        |                                  -> [backtest engine: NOT BUILT YET]
        v
  ui/ (Streamlit, read-only: Dashboard)
```

`src/etl/daily_update.py` runs the chain: `python run_pipeline.py --update`, 8 steps (load prices,
market cap, securities and renames and corporate actions, bogus-session check, benchmarks, gap
flags, applied events, indicator cache), stopping at the first failure. `scripts/run_app.sh` runs the
update and then the dashboard.

### Key files

| Path | Role |
|---|---|
| `run_pipeline.py` | The CLI. Every data operation is a flag; no flag prints help. |
| `scripts/run_app.sh` | `--update`, then the dashboard (on the last good data if the update fails). |
| `scripts/data_health.py` | Read-only data proof (`--data-health`); exit 1 on any FAIL. |
| `src/etl/daily_update.py` | The 8-step daily routine. |
| `src/etl/adjust.py` | Applied events from the official corporate actions and the overrides; report-only lists of unexplained jumps and gaps. No price-based guessing. |
| `src/etl/adjusted_prices.py` | Raw prices times the factors of later events. |
| `src/etl/jump_flags.py` | Gap flags. |
| `src/ingestion/` | `nse_files.py`, `bhavcopy_parser.py`, `price_loader.py`, `mcap_loader.py`, `securities.py`, `renames.py` (rename chains, `join_renamed_stocks`), `benchmark.py`, `week52.py`, `corporate_actions*.py`. |
| `src/db/` | `models.py`, `session.py`, `upsert.py` (MySQL-safe upsert), `data_service.py` (the cache build). |
| `src/computation/` | `indicators/` (one function per indicator, `resolver.py`, `pickers.py`, `price_helpers.py`) and `cache_reader.py` (the UI's only way into the cache). |
| `src/conditions/` | `nodes.py`, `evaluate.py`, `groups.py`, `storage.py`. |
| `src/strategies/` | `spec.py`, `signals.py`, `risk.py`, `costs.py`, `cli.py`. |
| `config/` | `settings.py` (every tunable number and path), `costs.json`, `adjustment_overrides.csv`. |
| `migrations/versions/` | Alembic 001 to 013 (head `e1f2a3b4c5d6`). |
| `ui/` | `Dashboard.py`, `data.py`, `components/`. |
| `tests/` | Offline tests only (SQLite and `tmp_path`); one test file per module. |

## 6. The data layer (hard-won rules, never undo)

1. **Every calendar day is probed**, because NSE holds weekend and holiday special sessions.
2. **NSE serves another day's file on non-trading days.** The date inside each file must equal
   the requested date, otherwise the file is rejected.
3. **A 404 within the last 3 calendar days is never cached as a holiday.**
4. **Adjusted prices are computed, never stored**, from raw prices and `adj_factors`; a new event
   takes effect with `--refresh-cache` (or the next `--update`).
5. **Adjustment factors come only from NSE's official corporate actions** (both NSE lists, main
   board and SME) and the reviewed overrides in `config/adjustment_overrides.csv`. Unexplained
   jumps and gaps are only reported.
6. **Raw prices are immutable and price history is never deleted.** Fund units (ISIN `INF...`)
   are not loaded at all.
7. **Two Bhavcopy formats:** old until 2023-12-29, UDiFF from 2024-01-01. Stored series: EQ, BE,
   BZ, SM, ST.

### Tables (live database, 30 Nov 2026)

| Table | What it holds |
|---|---|
| `daily_prices` | Raw OHLCV per symbol per date (`series`, `isin`, `prev_close`, `market_cap` from 2024-02-01). 4,931,435 rows, 4,160 symbols including delisted, 2,485 dates from 2016-11-21. |
| `securities` | NSE's two listing files: symbol, ISIN, name, series, listing date, status (`active` / `inactive` from the prices). 3,236 rows. |
| `symbol_changes` | Official renames (562) plus renames matched by ISIN that NSE's file does not list (10 in 2022). Raw rows are never relabelled; the cache build joins them. |
| `corporate_actions` | Official corporate actions, one row per action part, exact `price_factor` (24,627 rows). |
| `adj_factors` | The applied events (1,191). |
| `jump_flags` | 20% overnight gaps and what NSE said when asked by symbol. |
| `benchmark_prices` | The five NIFTY index closes. |

### Which stocks are screened

Every regular-series stock is loaded, delisted ones included, so the prices have no survivorship
gap. The dashboard filters by series and minimum market cap (NULL market cap before 2024-02-01 is
never guessed). There is no stored universe. **Every backtest result must carry a
`survivorship_biased` flag** until a per-date tradable universe exists.

### Symbol renames

Raw `daily_prices.symbol` is never changed. When the indicator cache is built,
`join_renamed_stocks` (`src/ingestion/renames.py`) gives every former name its current name when
the ISIN issuer code (first 7 characters) matches, so SMA-200 and the 52-week window do not
restart on a rename. Mergers and demergers (for example TATAMOTORS to TMPV, DTIL into DVL) are not
renames and are decided case by case.

### CLI

One flag at a time, `--from` / `--to` for ranges: `--update`, `--load-prices`, `--load-mcap`,
`--download-corporate-actions`, `--benchmarks`, `--refresh-cache`, `--adjustment-reports`,
`--check-jump-flags`, `--data-health`, `--verify-prices`,
`--crosscheck-52w`. `python run_pipeline.py --help` is the truth.

## 7. Indicators and cache design

- Cache: `data/processed/indicators.parquet` plus `indicators.meta.json` (schema version, history
  years, DB max date, event count and newest event, benchmark max date). When any of these change,
  the cache rebuilds. **Bump `INDICATORS_SCHEMA_VERSION` (`src/computation/indicators/calculator.py`,
  now 7) whenever cached columns or their content change.**
- Window: 2 years of rows plus 300 warm-up bars, so every cached row is complete.
- Memory rule (16 GB): never load 10 years of all stocks into one DataFrame; backtests will read
  per-year pieces.
- **Pre-compute list (`PRECOMPUTED_INDICATORS` in `config/settings.py`):** the price columns plus
  15 indicators named by the resolver: SMA of close 20, 50, 200; EMA of close 9, 10, 20, 50, 200;
  Bollinger Bands (20, 2) upper and lower; SMA of volume 20 and 50; RSI 14; the prior-day 252-day
  high and low (`window_high_252_max_ago1`, `window_low_252_min_ago1`).
- Everything else is computed on demand by `cache_reader.load_with_indicators`, which never
  writes the cache. `data/processed/benchmarks.parquet` holds the index closes for the UI.
- Offsets such as "1 day ago" shift **per symbol**; every shift has a test.

## 8. Conditions (no prebuilt screeners)

The prebuilt screeners were deleted (CL-24B): they removed flexibility. A **condition** is a JSON
tree of parts (number, field, index close, indicator with custom numbers, window max/min/sum/count,
math, function, compare incl. crossed above/below, group all/any/any 1/any 2), true or false per
stock per day, checked when loaded (no `eval`). Unknown (not enough history) means false. A
strategy's entry is a condition tree. Details: [ENGINE_REFERENCE.md](ENGINE_REFERENCE.md).

### Acceptance scan (the user's own Chartink scan)

1. 12-month return of the stock beats NIFTY 500's 12-month return.
2. EMA20 > SMA50 > SMA200.
3. Close > SMA200 and close > SMA50.
4. Close >= 0.85 x the highest high of the last 252 days ending yesterday.
5. Volume > 1.5 x its 20-day average **as of yesterday** (definition decided 23 Nov, CL-24; the
   numbers 1.5 and 250,000 are unchanged).
6. 20-day average volume > 250,000.

Reconciliation against the user's Chartink history (T54) comes with the history backend.

## 9. RS and benchmarks

- Benchmarks: NIFTY 50, 100, 500, Midcap 150, Smallcap 250. Candidates to add (sectoral indices)
  must be picked from a live NSE index file first.
- `rs_252d = (stock return ratio / benchmark return ratio) - 1`, named by benchmark.
- **RS Rating (1 to 99):** weighted 12-month performance, percentile-ranked across the stocks each
  day; periods and weights configurable. Not built yet.

## 10. Strategy and backtest rules (LOCKED)

- Signal on day `t` close, fill at day `t+1` open.
- Stop and target in the same bar: the stop was hit first. Gaps through a stop exit at the open.
- Costs and slippage always on: Zerodha rates in `config/costs.json`, slippage 10 bps unless
  configured.
- Risk primitives (`risk.py`): initial stop (ATR, percent, support), position size from a risk
  budget and capital cap, trailing stop that never loosens, portfolio heat limit.
- `StrategySpec` lifecycle: draft, candidate, approved, retired.
- Determinism: every random process is seeded.
- No look-ahead: a value on day `t` uses data up to the close of `t` only; every shifting or
  rolling calculation has a test.
- Not built yet: the backtest engine, the experiment lab, performance analytics, run history.

## 11. UI

Streamlit, kept minimal: the Dashboard (read-only). `ui/data.py` reads the cache through `src/computation/cache_reader.py` and never opens
MySQL (a test enforces it). The stock inspector component (`ui/components/stock_inspector.py`)
stays for the future condition-builder page.

## 12. Deployment plan (task N-2)

A free Oracle Cloud server, always on, reachable only from the maintainer's own devices
(private network), MySQL never exposed; a nightly update. NSE sometimes blocks data-centre IPs,
so downloads are tested from the server first. No static IP, no order placement. IndianAPI
(about 500 calls a month) only for fundamentals of stocks that pass scans, cached.

## 13. Status as of 30 Nov 2026

- **Done:** the data foundation (section 13b) and the whole cleanup programme CL-00 to CL-43.
- **Data proof:** `python run_pipeline.py --data-health` passes on the live database (WARN only
  for gaps inside illiquid stocks, one market cap NSE never published, and old delisted names
  that the listing files no longer hold).
- **Known open data items (listed, not changed):** GISOLUTION and NARMADA rights issues use
  NSE's official factor although the market did not move to the theoretical price. Demergers
  (and a few special cases) are owner-approved overrides with record dates checked on the web:
  the factor is NSE's special pre-open price over the last close, or, where that price discovery
  failed, the first close after a circuit-locked repricing (26 stocks) or the ex-day close (SINTEX).
  The locked ones still show one large adjusted move on the ex-day in `reports/adj_continuity.csv`.
  Not adjusted on purpose: MANINDS 2020 (the court stayed the demerger), YAARI 2022 (record date
  and NSE ex-date disagree) and COX&KINGS 2018 (record date cancelled; the price did not fall).
  363 gap flags where NSE lists no action. Fixed: DVL 2021-08-05 (DTIL's bonus, now `ignore`),
  JSLL 2025-06-12 and GICL 2025-10-15 (splits and bonus missing from NSE's list), MAJESCO
  2020-12-23 (Rs 974 special dividend); HEG 2024-10-18 is covered under its new name HEGAM.

## 13b. History: the D-series data rebuild (19 to 23 Nov 2026)

| Task | What | PR |
|---|---|---|
| D2, D3 | One polite download helper; parsers for both Bhavcopy formats | #73, #74 |
| D4, D5 | Clean raw-first schema (migration 009); all raw prices from 2016-11-21 | #75, #76 |
| D6, D7 | Market cap from PR bundles; independent price verification | #77 |
| D8 | Securities list and official renames | #78 |
| D10, D11 | Corporate actions on the shared fetch, 52-week cross-check; the single `--update` | #79, #80 |
| D12, D13 | Removed the screener scaffold and the old ETL (migration 010) | #81, #87 |
| D14 | One location per kind of file; a guard that fails a test run if real files change | #88 |
| CA1, CA2 | Official corporate actions downloaded (migration 008) and used as the only factor source | — |

Earlier history (T64 special sessions, T64b fake-session purge, T65 universe and aliases, the
price-jump guessing that CA2 replaced) is in git history and in the closed issues.

## 14. Roadmap (in order)

| # | Work | Depends on | Notes |
|---|---|---|---|
| N-1 | Database decision: MySQL vs DuckDB vs Postgres, measured on five real queries | cleanup done | spike, report only |
| N-2 | Private Oracle server, nightly update | N-1 | deploy files, runbook |
| N-3 | API layer (FastAPI) and a first React page | N-2 | later |
| N-4 | VWAP indicators | CL-25 | when the user asks |
| P4 | History backend, run parameter recording, Chartink reconciliation (T54), look-ahead and determinism tests | N-1 | acceptance = the Chartink scan |
| P5 | Backtest engine (signals to trades to equity curve), locked rules above | P4 | the big one |
| P6 | Experiment lab (parameter sweeps, walk-forward, run registry) | P5 | every run stores its parameters |
| P7 | Quant analytics (CAGR, max drawdown, Sharpe, Sortino, expectancy, MAE/MFE, survivorship flag) | P5 | |
| P8 | UI for backtests and the strategy lifecycle | P5, P7 | |
| P10 | Fundamentals via IndianAPI | N-2 | quota-aware, cached |
| P11 | Chartink-style condition builder UI | P5 for backtests of saved conditions | |

RS Rating and more benchmarks (section 9) fit into P4.

## 15. Decisions already made (do not reopen without a reason)

- No prebuilt screeners; conditions are user-built trees (CL-24B, CL-24C).
- No stored universe: every regular series is loaded and filtered in the dashboard; price history
  is never deleted; fund units are not loaded.
- Adjusted prices are computed, never stored; factors only from NSE's official lists and reviewed
  overrides; the UI never writes real data.
- Renamed stocks are one series in the cache (ISIN issuer check); raw rows keep their names.
- The cache holds the price columns plus 15 approved indicators; everything else on demand.
- UI stays minimal Streamlit; the database switch and the Oracle server come next (N-1, N-2).
- Pull requests are merged by a person, never by an agent.

## 16. Open items and known risks

1. The open data items in section 13 need a decision per case (edit `config/adjustment_overrides.csv` by hand).
2. Survivorship bias: no per-date tradable universe yet; keep the `survivorship_biased` flag.
3. NSE's corporate-actions API is undocumented and `robots.txt` disallows `/api/` (#54); server
   IPs may be blocked at deployment.
4. NSE's date-window download misses record-date-only actions; the gap flags and the per-symbol
   lookup catch most, not all.
5. A rename whose names traded years apart (INDOSOLAR to WAAREEINDO) joins into one series with a
   long gap, like any long suspension.
6. Tests must never touch the network or real files; a session guard enforces the files part.

## 17. How an agent should work here (short)

1. Read `CLAUDE.md`, this file and the task prompt. Check the branch first (skill `branch-guard`).
2. Verify claims with the read-only `mysql` MCP and by running code. Say what you did not verify.
3. One PR per task, Conventional Commits, task ID in the branch name.
4. Offline, deterministic tests with real column types; a regression test for every bug fix.
5. File a GitHub issue for every problem outside scope (skill `github-issue`).
6. End with `/pr-ready`. Never merge. Work on the database only by the "Working on the real
   database" section of `CLAUDE.md` (backup first). Never print secrets.
