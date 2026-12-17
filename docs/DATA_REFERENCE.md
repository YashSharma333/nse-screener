# Data reference

Everything about the data: where it comes from, the tables, every `run_pipeline.py` command, the
rules that keep NSE data honest, the indicator cache, NSE's file formats and the official corporate
actions. The engine (conditions and strategies) is in [ENGINE_REFERENCE.md](ENGINE_REFERENCE.md);
how the parts fit together is in [ARCHITECTURE.md](ARCHITECTURE.md), and status and next steps in
[ROADMAP.md](ROADMAP.md).

## 1. Data flow

`src/ingestion/` (Bhavcopy prices, PR-bundle market cap, the two listing files, renames, benchmark
indices, corporate actions, NSE's 52-week file; `nse_files.py` is the one polite download helper)
-> MySQL (`src/db/models.py`) -> `src/etl/adjusted_prices.py` (adjusted prices are computed from raw
prices and the applied events in `adj_factors`, never stored) -> `src/db/data_service.py` and
`src/computation/indicators/` (the indicator cache `data/processed/indicators.parquet`; renamed
stocks are joined into one series there) -> `src/conditions/` -> `src/strategies/` -> `api/`
(the read-only API: it reads only the Parquet cache). `src/etl/daily_update.py` runs the daily
chain (`python run_pipeline.py --update`).

## 2. Tables and migrations

The tables used today are `daily_prices`, `securities`, `symbol_changes`, `corporate_actions`,
`adj_factors`, `jump_flags` and `benchmark_prices`. Apply migrations with `alembic upgrade head`
(back up first with `bash scripts/backup_db.sh`); undo one with `alembic downgrade -1`.

### Migration history

| Revision | Migration File | Target / Table | Purpose & Description |
| :--- | :--- | :--- | :--- |
| `001` | `b52c36bcb5f3` | `daily_prices` | Baseline schema: raw daily OHLCV prices, trade dates, delivery quantities, and series. |
| `002` | `16c821387900` | `daily_prices.prev_close` | Adds official exchange previous close column to detect split and bonus corporate actions. |
| `003` | `da54eaf58152` | `adj_factors`, adjusted columns | Stores detected split/bonus factor history and adds `adj_open`, `adj_high`, `adj_low`, `adj_close`. |
| `004` | `b6162e8d027a` | `benchmark_prices` | Stores daily historical index prices for market benchmarks (`NIFTY 50`, `NIFTY 500`). |
| `005` | `d4cfae65f184` | `index_membership` | Stores historical index constituent membership snapshots. |
| `006` | `78422e33ba2d` | `stock_master` | (removed by 010) Master stock directory: defines the active ~1,800 universe stocks with market cap, sector, industry, cap bucket, and hysteresis status. |
| `007` | `f7c18050340f` | `symbol_alias`, `stock_master.renamed_to` | (removed by 010) Symbol alias registry and renamed tracking: stores mappings between old and new equity ticker symbols, effective dates, verification classifications, and implied ratios; adds nullable `renamed_to` column on `stock_master`. |
| `008` | `a3c5e1b7d902` | `corporate_actions`, `symbol_changes` | Official NSE corporate actions (one row per action part, with exact `price_factor` for splits, bonuses and consolidations) and official symbol changes. See section 8. |
| `009` | `094ee0ad95bf` | `daily_prices`, `securities` | Clean raw-first schema: recreates `daily_prices` with `series`, `isin`, `market_cap` and unique `(symbol, date)` key (no `index_name`); creates `securities` master table; drops legacy `index_membership`, `stock_master`, and `symbol_alias`; empties `adj_factors`. |
| `010` | `5e2b8c4d7a10` | legacy tables, `daily_prices.index_name` | Drops `stock_master`, `symbol_alias`, `index_membership`, `technical_indicators` and `index_name` (re-created empty by the old `init_db()`); downgrade restores `technical_indicators`. |
| `011` | `37ede384599a` | `jump_flags` | Stocks whose open gapped 20% or more from the previous close and what NSE said when asked by symbol (command 12 in section 3). Nothing existing is changed. |
| `012` | `cb677f447f7b` | `daily_prices` | Drops the stored `adj_open`, `adj_high`, `adj_low`, `adj_close`, `adj_volume` columns: adjusted prices are computed from raw prices and `adj_factors` (`src/etl/adjusted_prices.py`). The downgrade adds the columns back empty. |
| `013` | `e1f2a3b4c5d6` | `securities`, `adj_factors`, indexes | Drops the never-written `securities.first_seen` / `last_seen`, the constant `adj_factors.ratio_kind` and the indexes `ix_daily_prices_symbol` / `ix_adj_factors_symbol` (the `(symbol, date)` unique keys already serve lookups by symbol). No row changes; the downgrade restores all of it. |

The tables used today are `daily_prices`, `securities`, `symbol_changes`, `corporate_actions`, `adj_factors`, `jump_flags` and `benchmark_prices`. Migration 010 removed `stock_master`, `symbol_alias`, `index_membership`, `technical_indicators` and `daily_prices.index_name`, which only the old ETL used.

## 3. Commands

`run_pipeline.py` has one flag per operation; `python run_pipeline.py --help` lists them all and
running it without a flag only prints that help. Every command below is read-only unless it says
what it changes.

### 1. Daily Routine (`--update`)
```bash
# Run the entire daily routine in order with fail-fast error handling
python run_pipeline.py --update
```
* **Why it exists:** One command for the whole daily routine. It runs 8 steps in sequence and stops at the first failure with a clear message naming the step:
  1. `load_prices`: day after the last loaded date up to **today** (all regular series; if NSE has not published today's file yet, the 404 is not remembered as a holiday and the next run tries again). First it retries every calendar day between the first and last stored date that has no prices and is not a confirmed non-trading day (a day that failed once, for example an HTML block page); days still missing are listed in `reports/price_gaps.csv` and counted in the summary. If NSE answers a **new** day with an unusable file (an HTML block page or a broken zip), the step fails and names the days, so an unattended run never goes stale quietly; nothing is cached and the next run tries again. A file whose inside date is another day is NSE's holiday answer and counts as no file.
  2. `market_cap`: market cap for the new dates (from 2024-02-01; older dates stay NULL)
  3. `refresh_reference_data`: `EQUITY_L.csv` and `SME_EQUITY_L.csv` (the securities list, then each security's `active` / `inactive` status from its prices), `symbolchange.csv` and NSE's official corporate actions (splits, bonuses, dividends); warns only when new events need your review
  4. `check_bogus_sessions`: checks only the dates loaded in this run and appends dates that look like copies of the previous day to `reports/bogus_sessions.csv`; **report only, nothing is ever deleted**
  5. `refresh_benchmarks`: NIFTY index closes for the new days (needed by the relative-strength indicators)
  6. `check_jump_flags`: flags stocks whose open gapped 20% or more from the previous close and asks NSE about them by symbol (see command 12); a failed lookup is retried next run and never stops the update
  7. `refresh_adjustment_events`: refreshes the applied events (`adj_factors`: official corporate actions plus your overrides) and writes the continuity report; it is its own step so the events are committed before the cache is built
  8. `rebuild_indicator_cache`: rebuilds `data/processed/indicators.parquet` when the data changed

  The summary (new dates, rows added, symbols, warnings) is printed at the end.
* **What it changes:** the database tables and the Parquet indicator cache. Safe to run twice: when nothing is new it does nothing.
* **Unattended (server):** `bash scripts/nightly_update.sh` runs `--update`, then `--data-health`, exits with the failed step's code and sends the alerts set in `.env` (healthchecks.io ping, Telegram message); see README, "Daily use".

### 2. Ingest Raw Bhavcopy Prices (`--load-prices`)
```bash
# Ingest official raw Bhavcopy prices from NSE archives (default: 2016-11-21 to today)
python run_pipeline.py --load-prices

# Or across a specific historical window
python run_pipeline.py --load-prices --from 2024-01-01 --to 2024-12-31
```
* **Why it exists:** Ingests official raw Bhavcopy prices for all regular series (`EQ`, `BE`, `BZ`, `SM`, `ST`) into `daily_prices`. Resumable, skips existing dates, and respects confirmed non-trading days.
* **What it changes:** Upserts into `daily_prices`. Raw OHLCV columns remain strictly as published by NSE.

### 3. Ingest Market Cap from PR Bundles (`--load-mcap`)
```bash
# Ingest official market cap from NSE PR bundles (PRDDMMYY.zip), 2024-02-01 to today
python run_pipeline.py --load-mcap

# Or for a specific date range
python run_pipeline.py --load-mcap --from 2024-02-01 --to 2024-06-30
```
* **Why it exists:** NSE began publishing total market capitalization in Bhavcopy/PR bundles on 2024-02-01. Fills `daily_prices.market_cap` with exact published Decimal values; dates before 2024-02-01 remain strictly NULL (never guessed).
* **What it changes:** Updates `market_cap` column in `daily_prices`.

### 4. Securities Master and Symbol Changes (part of `--update`)
There is no separate flag: step 3 of `python run_pipeline.py --update` imports NSE's two listing masters (`EQUITY_L.csv` for the main board, `SME_EQUITY_L.csv` for SME stocks) into `securities`, sets `status` from the data (`active` when the stock has a price in the last `SECURITY_ACTIVE_TRADING_DAYS` trading dates, else `inactive`; any other value set by hand is kept) and the official ticker rename history (`symbolchange.csv`) into `symbol_changes`.
* **Why it exists:** Tracks all listed equities, ISINs, listing dates and active trading status, and resolves ticker rename chains across NSE's historical changes.
* **What it changes:** Upserts into the `securities` and `symbol_changes` tables. A rename is stored only if its old or new symbol is a stock we hold (in `daily_prices` or `securities`): `symbolchange.csv` has no ISIN, so this is how ETF and bond renames stay out. `symbolchange.csv` also misses some renames, so the same step stores one more rename for every ISIN (shares only, not `INF` fund units) that continues under a new symbol: the old symbol's last price row is before the new symbol's first row, at most `ISIN_RENAME_MAX_GAP_DAYS` (30) days apart, and no rename already links them. Its `company` ends with "(matched by ISIN)" and its effective date is the new symbol's first row. Found this way: INTEGRA to ESSENTIA, PHILIPCARB to PCBL, WABCOINDIA to ZFCVINDIA and seven more (all 2022).

### 5. Download Official Corporate Actions (`--download-corporate-actions`)
```bash
# Back up first, then create the tables (migration 008) and download everything
bash scripts/backup_db.sh
alembic upgrade head
python run_pipeline.py --download-corporate-actions

# Or a specific ex-date window (default: 10 years back to 90 days ahead)
python run_pipeline.py --download-corporate-actions --from 2024-01-01 --to 2026-12-31

# Health check of NSE's report formats (read-only, talks to the real NSE site)
python scripts/check_nse_reports.py
```
* **Why it exists:** Guessing split and bonus ratios from price jumps is sometimes wrong (a 2:1 split got factor 0.6 instead of 0.5). NSE publishes the exact ratios, so we download them and the adjustment (computed when the indicator cache is built) uses them.
* **What it downloads:** the corporate-actions API for **both NSE lists, main board (`equities`) and SME (`sme`)** (SME stocks, series SM/ST, are about a fifth of our universe and were missing before; splits, bonuses, rights, mergers, dividends ...; rights issues are adjusted with NSE's formula, see the doc), `symbolchange.csv` and `EQUITY_L.csv`. Details, the factor maths and the format-change protections are in section 8.
* **What it changes:** Upserts into `corporate_actions` and `symbol_changes` (safe to repeat) and writes raw files to `data/corporate_actions/` (git-ignored). It does not change any price by itself; the next `--update` (or `--refresh-cache`) turns the new actions into adjusted prices.
* **Expected output:** `Corporate actions: 22545 API rows -> 22537 stored (724 exact-factor events, 413 to review).` then `Symbol changes stored: 1080 (361 touch our securities list). Listing master rows: 2632.`

### 6. Ingest Benchmark Indices (`--benchmarks`)
```bash
# Ingest benchmark prices for NIFTY 50, NIFTY 500, etc.
python run_pipeline.py --benchmarks   # default: 2016-11-21 to today

# Ingest benchmarks for a specific date range
python run_pipeline.py --benchmarks --from 2020-01-01 --to 2024-12-31
```
* **Which indices:** NIFTY 50, NEXT 50, 100, 200, 500, MIDCAP 100, MIDCAP 150, SMALLCAP 100, SMALLCAP 250 and TOTAL MARKET. The five added in Dec 2026 (NEXT 50, 200, MIDCAP 100, SMALLCAP 100, TOTAL MARKET) have no history until you run `python run_pipeline.py --benchmarks --refetch` once (about ten years of days, one request each; run it outside 17:55 to 19:00 UTC): days downloaded earlier are cached with the old five indices only. Index conditions can then use the new names. An index missing from a day's file has no value that day.
* **Daily use:** you normally do not run this: the daily `--update` refreshes the benchmarks for new days. Run it by hand only to fill an old range.
* **Why it exists:** Key quantitative strategies (such as Relative Strength / RS Ratings) compare stock performance against the broader market index (NIFTY 500).
* **What it changes:** Inserts daily index levels into `benchmark_prices` and refreshes the indicator cache.

### 6b. Match history (`python -m src.history.cli`)
```bash
python -m src.history.cli run strategies/library/<scan>.json --days 60   # scan once, save the last 60 days
python -m src.history.cli show <condition id>                            # stocks matched per day
```
* **Why it exists:** to see when a scan matched in the past, to reproduce a result (each run saves its rules, data date, code version and settings in `data/runs/`), and to compare with Chartink.
* **Compare with Chartink:** `python -m src.history.cli compare <condition id> <export folder or csv> [--report]`. Only the days Chartink gave are compared. A Chartink stock with no row in our cache is listed as unknown, not as a miss. A difference is marked when the stock had a corporate action (an `adj_factors` row) in the 60 days before; without database access the mark is empty. `--report` writes `reports/chartink_<id>.csv` (`date`, `symbol`, `side`, `recent_action`). The owner judges the result: there is no pass/fail rule.
* **What it changes:** writes only `data/history/<id>.parquet` and `data/runs/<run id>.json`. It reads the cache and never opens MySQL; it needs `--refresh-cache` to have run once.

### The backtest price file (`--backtest-prices`)

```bash
python run_pipeline.py --backtest-prices
```

* **What it builds:** `data/processed/backtest_prices.parquet` (and `backtest_prices.meta.json`): the adjusted prices of every stock for every day in the database (from 2016-11-21), with the price columns only (`symbol`, `date`, `series`, `open`, `high`, `low`, `close`, `volume`, `market_cap`). The indicator cache keeps two years (`INDICATOR_HISTORY_YEARS`), too little for a backtest with 252-day indicators; the engine computes indicators from these prices with the same calculators the cache used (a test checks the two give the same signals).
* **How:** the same batch-of-stocks build as the indicator cache (renames joined, adjusted, one row group per batch), written to a temporary name and swapped in. The applied events are refreshed first, as for `--refresh-cache`.
* **When it runs:** only when asked; the nightly job does not. Run it again after a big corporate-action fix. The meta file says `"kind": "backtest_prices"`, the newest database date and the row count; a backtest run record keeps a token of the build.
* **Memory:** one batch of stocks at a time. The time, file size and peak memory on the server are measured by the owner's first run (see the PR that introduced it).

### Saved backtests (`python -m src.backtest.cli`)

* **What it writes:** one folder per run, `data/backtests/<run id>/`, git-ignored: `run.json` (the record: strategy as JSON and its `spec_hash`, the RESOLVED cost rates, the period, capital, series and tax switch, the price file token, code version, `survivorship_biased`, signal and skip counts, how many dividend rows were unreadable or ignored, and the summary), `trades.parquet` and `equity.parquet`.
* **The run id** is 12 hex characters naming the strategy, the rates, the parameters, the data and the code, so the same inputs give the same id and byte-identical Parquet files (only `started_at` and `seconds` in `run.json` differ). `config/costs.json` is not part of `spec_hash`, which is why the rates are recorded and hashed separately (issue #140).
* **What it reads:** the ten-year price file, `data/processed/rs_rating.parquet` and `benchmarks.parquet` when a rule uses them, and (the only database read) the dividend rows of `corporate_actions`. Only the command line writes; the API only reads (decision 19).

### 7. How prices are adjusted (`--refresh-cache`, `--adjustment-reports`)
```bash
# Apply new corporate actions / overrides: refresh the events, rebuild the indicator cache
python run_pipeline.py --refresh-cache

# Write the review reports (applied events, unexplained jumps, big gaps); reads every price
python run_pipeline.py --adjustment-reports
```
* **Why it exists:** Stock splits and bonus issues create artificial price drops on unadjusted charts (RELIANCE's 1:1 bonus in 2017 looks like a 50% crash). Adjusted prices fix that.
* **Adjusted prices are never stored.** `daily_prices` holds only the raw prices NSE published. `src/etl/adjusted_prices.py` computes the adjusted price when the indicator cache is built: raw price x the factor of every event AFTER that day (volume divided by it). Today's price is the same raw and adjusted. Dividends are not adjusted (like NSE's own 52-week file). The small `adj_factors` table keeps the applied events (about 1,200 rows) for audit. An event counts when its ex-date lies inside the price history of the whole renamed stock, not only of one name: NSE can file a split under the new name while the stock still traded under the old one, or on a date between the old name's last row and the new name's first row (such an event was dropped before, INTEGRA's 1:3 split among them). Such an event is stored once, under the stock's current name.
* **Where the events come from:** only NSE's **official** corporate actions (the `corporate_actions` table, both main-board and SME lists, filled by `--download-corporate-actions`), plus rights issues priced with NSE's formula. Prices are never used to guess a ratio. If the table is empty the command stops and tells you to download first. Same-day actions are multiplied (split 5:1 and bonus 1:1 on one day = 0.1). Events with an ex-date in the future, or before a stock's first stored price, are skipped.
* **Your corrections: `config/adjustment_overrides.csv`.** Columns `symbol,date,action,factor,reason`. Use `apply` with an exact `factor` (0.5 for a 1:1 bonus, 0.2 for a 5:1 split) to add an event NSE's list lacks or to replace an official factor you know is wrong; use `ignore` to cancel an official event. The override always wins. A row whose date has no stored price is skipped with a warning. An `apply` row with exactly NSE's official factor is logged as redundant: delete it, because it would adjust the stock twice if NSE later moved the ex-date.
* **When it runs:** the daily `--update` refreshes the events in its last step, so a new split, bonus or override takes effect on the next update. `--refresh-cache` does the same without downloading anything.
* **What it changes:** only `adj_factors` (rows are written only when an event changed) and the Parquet indicator cache. No price in `daily_prices` is ever changed.
* **Continuity check (every update, report only):** after the events are refreshed, each applied event is checked: the adjusted price must be about flat across its ex-day (a 2:1 split with factor 0.5 leaves no jump). Events whose adjusted ex-day move is still above `CONTINUITY_MAX_MOVE` (22%, just above a 20% circuit) are written to `reports/adj_continuity.csv` and counted in the update log. It needs no NSE data, so it covers all ten years; today it lists a handful of events worth a look (for example a rights issue that never moved the price). It reads only the stored rows from `CONTINUITY_LOOKBACK_DAYS` (30) calendar days before each event to 5 days after it, plus the one previous row of an ex-day that has none in that window (a long suspension), so the answer equals reading the whole history at a fraction of the memory. The same read serves the `adj_continuity` line of `--data-health`.
* **Reports (`--adjustment-reports`, nothing is changed by it):** `reports/adj_events_review.csv` (applied events), `reports/adj_events_uncertain.csv` (a big overnight move, a drop of 20% or more or the matching rise, that no applied event explains, with a `reason` and an `implied_factor` hint), `reports/adj_gaps.csv` (all large overnight gaps) and `reports/adj_demerger_proposals.csv` (each demerger NSE lists, with a `suggested_factor` = ex-day open / last close before it: NSE gives no demerger ratio, and its special pre-open session on the ex-day prices the remaining company; copy a factor you agree with into the overrides file as an `apply` row). A day where many symbols move at once is treated as bad data and left out.

### 8. Refresh Indicator Cache (`--refresh-cache`)
```bash
# Rebuild the pre-computed indicator Parquet cache directly from MySQL
python run_pipeline.py --refresh-cache
```
* **Why it exists:** Rebuilds the Parquet cache from MySQL without downloading anything. The cache holds the price columns plus the 15 approved indicators (`PRECOMPUTED_INDICATORS` in `config/settings.py`); every other indicator is computed when it is asked for.
* **What it changes:** Regenerates `data/processed/indicators.parquet`, its metadata sidecar `indicators.meta.json` and the small index file `data/processed/benchmarks.parquet` (index closes, so the read-only UI needs no MySQL).

### 9. Verify Price Accuracy (`--verify-prices`)
```bash
# Run independent price verification across ~48 random historical trading dates
python run_pipeline.py --verify-prices
```
* **Why it exists:** Independent audit comparing database prices against freshly downloaded raw NSE Bhavcopies.
* **What it changes:** Read-only operation. Writes audit discrepancies (if any) to `reports/verify_prices.csv`.

### 10. Cross-Check 52-Week High/Low (`--crosscheck-52w`)
```bash
# Cross-check adjusted prices against official NSE 52-week High/Low files for ~10 dates
python run_pipeline.py --crosscheck-52w
```
* **Why it exists:** Audits split and bonus adjusted rolling 52-week High and Low against NSE's official `CM_52_wk_High_low_DDMMYYYY.csv`.
* **What it changes:** Read-only operation. Writes discrepancies to `reports/adj_crosscheck.csv`. Differences are listed and never auto-fixed.
* **File date:** the date on the file's second line (`Effective for 27-Nov-2026`) must equal the checked date. A file for another day, or one without a date, is logged and that date is skipped (the summary then counts fewer dates), because NSE can answer with another day's file.
* **52-week definition:** NSE's own: highest high and lowest low from 366 calendar days before the checked date (`CROSSCHECK_WINDOW_DAYS`) up to the day **before** it (NSE's file for day D leaves D out; measured on 14 real files, this matches 98.5% of equity highs and lows), adjusted **as of the checked date** (only the splits and bonuses up to that date, like NSE's file, so a later split does not count), not the indicator cache's 252-bar column. The printed summary says PASS or FAIL: a comparison fails above `CROSSCHECK_TOLERANCE_PCT` (1%) and nothing compared is not a pass. The reader accepts both header spellings NSE has used (`Adjusted 52_Week_High` and, since about Sep 2025, `Adjusted_52_Week_High`).

### 11. Data health report (`--data-health`)
```bash
# Prove the stored data is sound: read-only checks, PASS / WARN / FAIL per check
python run_pipeline.py --data-health
```
* **Why it exists:** one re-runnable proof that the data is correct: no duplicate `(symbol, date)`, sane OHLC (positive, high >= low, open and close inside the range), no negative volume, no half-loaded dates (`DATA_HEALTH_MIN_DAY_SHARE` of the previous `DATA_HEALTH_DAY_WINDOW` dates), every price date has a close for all 5 indices, no unexplained calendar gaps (a day from the last 3 days is only a WARN: a missing NSE file that recent is never saved as a holiday, so the next `--update` rechecks it), gaps inside one stock's history (WARN: suspensions happen), the indicator cache built from the database as it is now, cached prices equal raw prices times the later events' factors and cached indicators equal a fresh compute (`DATA_HEALTH_SAMPLE_SYMBOLS` seeded stocks), NULL market cap (WARN; FAIL only when NSE's cached PR bundle has the value), `active` securities without a price in the last `SECURITY_ACTIVE_TRADING_DAYS` trading dates, prices without a security row, and ISINs stored as the text `nan`, and ex-day continuity per series (`adj_continuity`: share of applied events whose adjusted ex-day move is within `CONTINUITY_MAX_MOVE`, shown for EQ, BE, SM, ST, BZ; WARN when a series with at least `DATA_HEALTH_CONTINUITY_MIN_EVENTS` events is below `DATA_HEALTH_CONTINUITY_MIN_PASS_PCT`). The ex-day continuity report listing each odd event, the gap flags and the 52-week cross-check are not repeated; their counts are shown as context.
* **What it changes:** Read-only (SELECT only). Prints the result with sample rows and writes `reports/data_health.csv`. Exit code 1 if any check FAILs.

### 12. Gap flags and the symbol lookup (`--check-jump-flags`, also step 6 of `--update`)
```bash
# Flag big overnight gaps and ask NSE about the flagged stocks by symbol
python run_pipeline.py --check-jump-flags
```
* **Why it exists:** NSE's date-window corporate-actions download filters on ex-date, so an action that has only a **record date** (a consolidation such as CCAVENUE's, a capital reduction) never reaches us and the stock's adjusted history is wrong. Asking NSE by symbol returns it. The gap rule finds which stocks to ask about: a stock is flagged when its **open** is `JUMP_FLAG_GAP_PCT` (20%) or more away from its previous **close** (prices below `JUMP_FLAG_MIN_PRICE`, rights-entitlement tickers such as `OLIL-RE` and funds are skipped).
* **What it changes:** adds rows to `jump_flags` (symbol, date, gap, status, times checked) and upserts any action NSE lists into `corporate_actions`; a missing ex-date is replaced by the record date. It changes no price. The first run scans the whole history (about 190 stocks to look up, a few minutes); later runs rescan the last 30 days. A flag is explained by a price-moving NSE action dated up to 45 days before the gap (stocks are often halted for weeks around a consolidation) or 10 days after it, stored under ANY name the stock has had (a gap on MOTHERSUMI is explained by the bonus stored under MOTHERSON). A flag where NSE lists nothing near the gap is `no_action` (news, a thin stock, or an action NSE does not list) and is asked again every 7 days for 60 days; each run also re-judges old flags against the actions stored by then. A failed NSE lookup is retried up to 5 times. The next `--update` (or `--refresh-cache`) applies what it found.
* **Status:** `new` (not asked yet, or the ask failed), `found_action` (a price-moving action was stored), `no_action`.

### 13. Remove ETFs / fund units (one-time, `scripts/drop_funds.py`; already run, 0 fund rows left)
```bash
# Dry run: counts what would go (changes nothing)
PYTHONPATH=. python scripts/drop_funds.py
# Delete (back up first: bash scripts/backup_db.sh)
PYTHONPATH=. python scripts/drop_funds.py --apply
```
* **Why it exists:** ETFs and fund units (ISIN starts with `INF`, setting `EXCLUDED_ISIN_PREFIXES`) are not screened. New loads skip them already (Bhavcopy parser, Parquet cache read, corporate actions). This script removes the ones loaded earlier.
* **What it changes:** deletes the fund rows from `daily_prices`, `adj_factors`, `corporate_actions`, `symbol_changes`, `securities` and rewrites the per-day Parquet caches without them. Run `python run_pipeline.py --update` afterwards so the indicator cache is rebuilt. The script finds funds by ISIN, so renames of funds that no longer have price rows are not found by it; the rename import now skips them (see command 4), and rows left from before can be deleted with a `DELETE FROM symbol_changes` where neither symbol is in `daily_prices` or `securities`.

---

### Recommended order for a fresh 10-year build

When setting up a fresh database from scratch, run the commands in this exact sequence:

```bash
# Step 1: (Optional) back up an existing database
bash scripts/backup_db.sh

# Step 2: create all tables
alembic upgrade head

# Step 3: load every official Bhavcopy price from 2016-11-21 (resumable, takes a long time)
python run_pipeline.py --load-prices

# Step 4: market cap
python run_pipeline.py --load-mcap

# Step 5: official corporate actions, then benchmark indices
python run_pipeline.py --download-corporate-actions
python run_pipeline.py --benchmarks

# Step 6: one --update also imports the securities list and the symbol changes
python run_pipeline.py --update

# Step 7: apply the official actions (refreshes the events and builds the indicator cache)
python run_pipeline.py --refresh-cache
```

After that, the daily `python run_pipeline.py --update` keeps everything current.

**Why this exact order matters:**
1. **Migrations first:** create the tables with all indexes.
2. **Prices before everything else:** market cap, adjustments and indicators all hang off the raw `daily_prices` rows, which are never relabelled or changed.
3. **Corporate actions, then `--update` (securities and renames):** they are the official facts the adjustment needs.
4. **Benchmarks before the rebuild:** the relative-strength indicators read them when the cache is built.
5. **Refresh the cache last:** it refreshes the applied events from the full history once and rebuilds the indicator cache.

## 4. Which stocks are screened

Every stock NSE publishes in a regular series (`EQ`, `BE`, `BZ`, `SM`, `ST`) is loaded into `daily_prices`, including stocks that were later delisted or renamed. **Price history is never deleted**, so backtests see the stocks that existed at the time (no survivorship gap).

What you see is decided in the dashboard, not in the database:
* **Series tabs / selector:** pick which NSE series to show (default `EQ`).
* **Min market cap (default ₹500 Cr, EQ only):** a quality bar for normal equities; SME and other series are never filtered. Market cap comes from NSE's official PR bundles and exists from 2024-02-01; older dates and brand-new listings show blank (never guessed).
* **Renamed stocks:** official renames are stored in `symbol_changes`. When the indicator cache is built, every former name of a renamed stock is given its current name (`join_renamed_stocks` in `src/ingestion/renames.py`, only when the ISIN issuer code matches), so the stock is one continuous series and SMA-200 or the 52-week window do not restart on the rename. Raw rows in `daily_prices` keep their own names.

## 5. Special trading sessions and data safety

Indian financial markets have unique trading schedules and quirks that standard scrapers often mishandle. **NSE Screener** incorporates dedicated defensive safety mechanisms:

### 1. Why Every Calendar Day is Probed

Unlike Western markets that strictly trade Monday through Friday, the NSE occasionally schedules real live trading sessions on weekends and public holidays:
* **Diwali Muhurat Trading:** An auspicious 1-hour evening trading session held every year on Diwali (frequently falling on a Saturday or Sunday).
* **Disaster Recovery Live Sessions:** Exchange-mandated weekend sessions to test live failover to disaster recovery data centers (e.g. Saturday sessions on March 2, 2024 and May 18, 2024).

Skipping weekends by default would miss these genuine, exchange-recorded trading days. Therefore, the pipeline probes every calendar day without assuming a static weekend schedule.

### 2. NSE Non-Trading Day Serving Behavior & TradeDate Validation

When requesting a report for a non-trading Saturday, Sunday, or market holiday, the NSE web portal frequently serves the *previous* or *next* trading day's Bhavcopy rather than returning an HTTP 404 error!

If an ingestion tool simply checks for a successful HTTP 200 response, it will repeatedly save duplicate market data under the wrong date, corrupting charts and creating false candlestick patterns.

**How NSE Screener prevents this:**
* Every downloaded file is inspected for its internal `TradeDate` header.
* If the file's internal `TradeDate` does not match the requested date, the pipeline recognizes it as a non-trading session.
* The date is cached as non-trading locally so subsequent runs never download it again.

### 3. Checking for Bogus Duplicate Sessions

The loaders reject such files, but the daily `--update` also double-checks the stored data (step 4, only for the dates just loaded). A date is flagged when at least 90% of the symbols it shares with the previous stored date have identical close **and** volume (at least 100 common symbols). Genuine special sessions have different prices and are not flagged.

The check **only reports**: it appends to `reports/bogus_sessions.csv` (`date`, `weekday`, `%identical`; earlier findings stay) and adds a warning to the update summary. No code path in the project deletes price rows; if a date is truly bogus, ask the maintainer what to do.

### 4. The 3-Day Recent Date Rule

NSE servers occasionally publish the current day's Bhavcopy late in the evening or the next morning.
* A missing file (HTTP 404) for a date within **3 days** of today is **not** cached as a holiday.
* The next `--update` re-attempts the date automatically.

## 6. Indicator window and cache

### 1. Rolling Indicator History Window (`INDICATOR_HISTORY_YEARS = 2`)

Ten years of trading data across all loaded stocks amounts to more than **5 million daily price rows**. Computing every indicator across 10 years into memory for every screen would consume over 8 GB of RAM and result in slow UI page loads.

To solve this, `config/settings.py` defines:
```python
INDICATOR_HISTORY_YEARS = 2
INDICATOR_WARMUP_BARS = 300
```

* **Target Window:** Indicator calculation maintains a rolling 2-year window of indicator snapshots, keeping the cache small: only the price columns and the 15 approved indicators are saved (see the before/after numbers in the CL-25 pull request).
* **Warm-up Calculation Guarantee:** Moving averages like `sma_200` or `ema_200` require at least 200 previous trading sessions to produce valid numbers. To prevent empty (`NaN`) values on day 1 of the 2-year window, the calculator loads at least **300 warm-up bars** of historical data prior to the cutoff date, computes the saved indicators, and then filters to the 2-year window. Every single row in the cached window is 100% mathematically valid and complete!
* **Built in batches:** the cache is built `CACHE_BUILD_BATCH_SYMBOLS` (50) stocks at a time: each batch is read, joined for renames, adjusted and computed on its own (every cached indicator looks at one stock only), saved as a temporary part, and the parts are streamed into one file that replaces the old one in a single step. All names of a renamed stock are in the same batch. Measured on the real data (1 Dec 2026): peak memory 347 MB instead of 3.3 GB in one go, about 46 s, and a cache identical to the one-go build. A failed build stops the command (exit code 1) and leaves the old cache as it was.

### 2. Sidecar Metadata & Automatic Invalidation

The Parquet cache at `data/processed/indicators.parquet` is paired with a metadata sidecar `indicators.meta.json`:
* Stores `indicators_schema_version` (`INDICATORS_SCHEMA_VERSION` in `src/computation/indicators/calculator.py`, now 8) and `indicator_history_years = 2`.
* Tracks database states: `db_max_date`, `adj_factors_count`, `adj_factors_max_detected_at`, and `benchmark_max_date`.
* Whenever new daily prices are ingested, corporate actions are added, or settings change, the system automatically detects cache staleness and recomputes the indicator snapshot seamlessly.

## 7. NSE file formats

### Bhavcopy columns

This document details the exact structure and column names of raw NSE Bhavcopy files discovered from live NSE archive feeds.

#### 1. New Format (2023 – Present)
- **URL Pattern**: `https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv`
- **Format**: Plain CSV, comma-separated
- **Observed Date**: 25-Oct-2024

##### Columns
| Column Name | Description | Stored in DB | Renamed To |
|-------------|-------------|--------------|------------|
| `SYMBOL` | NSE stock ticker symbol | Yes | `Symbol` / `symbol` |
| `SERIES` | Market series (`EQ` for equity) | Filter (`EQ`) | Dropped |
| `DATE1` | Trading date | Filter/Timestamp | Dropped |
| `PREV_CLOSE` | Previous trading session close | Yes | `PrevClose` / `prev_close` |
| `OPEN_PRICE` | Open price | Yes | `Open` / `open` |
| `HIGH_PRICE` | Day high price | Yes | `High` / `high` |
| `LOW_PRICE` | Day low price | Yes | `Low` / `low` |
| `LAST_PRICE` | Last traded price | No | Dropped |
| `CLOSE_PRICE` | Official closing price | Yes | `Close` / `close` |
| `AVG_PRICE` | Volume-weighted average price | No | Dropped |
| `TTL_TRD_QNTY` | Total traded quantity (shares) | Yes | `Volume` / `volume` |
| `TURNOVER_LACS` | Turnover in Lakhs (INR) | No | Dropped |
| `NO_OF_TRADES` | Number of trades executed | No | Dropped |
| `DELIV_QTY` | Delivery quantity | No | Dropped |
| `DELIV_PER` | Delivery percentage | No | Dropped |

##### Example Row
```csv
1018GS2026, GS, 25-Oct-2024, 109.00, 109.00, 109.00, 107.00, 108.94, 108.94, 107.90, 3030, 3.27, 28, 3020, 99.67
RELIANCE, EQ, 25-Oct-2024, 2680.00, 2682.00, 2715.00, 2670.00, 2695.00, 2697.50, 2692.10, 5214000, 140365.12, 192000, 2854000, 54.74
```

---

#### 2. Historical Zip Format (Archives prior to 2023)
- **URL Pattern**: `https://nsearchives.nseindia.com/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip`
- **Format**: ZIP archive containing `cmDDMONYYYYbhav.csv`
- **Observed Date**: 25-Oct-2018

##### Columns
| Column Name | Description | Stored in DB | Renamed To |
|-------------|-------------|--------------|------------|
| `SYMBOL` | NSE stock ticker symbol | Yes | `Symbol` / `symbol` |
| `SERIES` | Market series (`EQ` for equity) | Filter (`EQ`) | Dropped |
| `OPEN` | Day open price | Yes | `Open` / `open` |
| `HIGH` | Day high price | Yes | `High` / `high` |
| `LOW` | Day low price | Yes | `Low` / `low` |
| `CLOSE` | Official closing price | Yes | `Close` / `close` |
| `LAST` | Last traded price | No | Dropped |
| `PREVCLOSE` | Previous trading session close | Yes | `PrevClose` / `prev_close` |
| `TOTTRDQTY` | Total traded quantity | Yes | `Volume` / `volume` |
| `TOTTRDVAL` | Total traded value | No | Dropped |
| `TIMESTAMP` | Trading date string | No | Dropped |
| `TOTALTRADES` | Number of trades | No | Dropped |
| `ISIN` | International Securities ID | No | Dropped |

##### Example Row
```csv
20MICRONS,EQ,39,39.95,38.65,39.1,39.15,39.8,23830,930979.3,25-OCT-2018,271,INE144J01027,
```

---

#### 3. Historical Verification & URL Availability Empirics

Live HTTP archive probes across distinct epochs (tested against NSE official archives):

| Year Tested | Sample Date | New Format (`sec_bhavdata_full_...`) | Historical Zip Format (`cm...bhav.csv.zip`) | Parsed Columns Normalization |
|---|---|---|---|---|
| **2022** | 2022-06-10 | **200 OK** | **200 OK** | Both formats parsed into standard OHLCV |
| **2019** | 2019-06-10 | **404 Not Found** | **200 OK** | Zip format parsed into standard OHLCV |
| **2016** | 2016-06-10 | **404 Not Found** | **200 OK** | Zip format parsed into standard OHLCV |

##### Backfill & `--days-back` Recommendations
- For historical runs going back up to **10+ years (~3650 days)**, the pipeline automatically falls back from the new CSV format to the historical ZIP format.
- `downloader._parse()` seamlessly normalizes `OPEN_PRICE` / `OPEN`, `PREV_CLOSE` / `PREVCLOSE`, and `TTL_TRD_QNTY` / `TOTTRDQTY`.
- When requesting older years (e.g. `--days-back 3650`), the system processes missing dates in 100-day chunks, records holidays in `non_trading_days.json`, and safely persists chunks incrementally.

### Index files

#### Overview
NSE publishes daily closing values of all benchmark and sectoral indices in the archive file:
`https://nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv`

#### Verified Index Spellings
The following canonical index names are present in the `Index Name` column of official files:

| Raw Index Name (in CSV) | Canonical Stored Code | Description |
| :--- | :--- | :--- |
| `Nifty 50` | `NIFTY 50` | Flagship 50 large-cap bluechip equities |
| `Nifty 100` | `NIFTY 100` | Top 100 large-cap equities |
| `Nifty Midcap 150` | `NIFTY MIDCAP 150` | Midcap market segment |
| `Nifty Smallcap 250` | `NIFTY SMALLCAP 250` | Smallcap market segment |
| `Nifty 500` | `NIFTY 500` | Broad market index tracking top 500 listed equities |

#### CSV Columns
The daily index file provides the following schema:
- `Index Name`
- `Index Date`
- `Open Index Value`
- `High Index Value`
- `Low Index Value`
- `Closing Index Value`
- `Points Change`
- `Change(%)`
- `Volume`
- `Turnover (Rs. Cr.)`
- `P/E`
- `P/B`
- `Div Yield`

## 8. Official corporate actions

A beginner's guide to what we download from NSE, where it is stored, and how to use it.

### What is a corporate action, and why do we care?

When a company splits its shares (one Rs 10 share becomes two Rs 5 shares) or gives bonus
shares, the price drops overnight even though nobody lost money. On a chart this looks like a
crash. To compare prices across time we **adjust** the old prices: multiply every price before
that date by a number called the **price factor**.

Until now we *guessed* these factors from the size of the price drop. That works for clean
cases but is wrong when two actions happen on one day or the market also moved. A check of our
applied events against the official data (18 Nov 2026) found 321 correct, **19 with the wrong
factor** and 23 with no official event at all. NSE publishes the exact numbers, so we now
download them.

### The three reports

| Report | Where it comes from | What we use it for |
|---|---|---|
| **Corporate actions** | NSE website API `/api/corporates-corporateActions` (the same call the "Corporate Filings > Corporate Actions" page makes; there is no ready-made CSV file, the page builds its CSV in your browser) | Exact split / bonus / consolidation factors, plus rights, mergers, demergers, dividends |
| **Symbol changes** | `nsearchives.nseindia.com/content/equities/symbolchange.csv` (a static file, like our Bhavcopy files) | Official evidence for renames such as ICICIPRULI to ICICILIFE. The API cannot give this |
| **Listing master** | `nsearchives.nseindia.com/content/equities/EQUITY_L.csv` | ISIN, face value, listing date for every listed symbol |

All three use one HTTP session and one retry method (`NSEReportsDownloader` in
`src/ingestion/corporate_actions.py`), built the same way as the Bhavcopy downloader.

NSE's website shows a "1 year" limit in its date dropdown, but the API itself returned the
full 10 years in one call (checked 18 Nov 2026). We still ask one calendar year at a time so a
failed call only repeats a small piece.

### How to run it

```bash
source .venv/bin/activate
bash scripts/backup_db.sh                       # backup first (it writes to the database)
alembic upgrade head                            # creates the two new tables (migration 008)
python run_pipeline.py --download-corporate-actions
```

Optional window (default is 10 years back to 90 days ahead, so announced future actions are
included):

```bash
python run_pipeline.py --download-corporate-actions --from 2024-01-01 --to 2026-12-31
```

It is safe to run again and again: rows are updated in place, never duplicated.
`--dry-run` is refused for this command because it writes.

Expected last lines (numbers from the real run on 18 Nov 2026):

```text
Corporate actions: 22545 API rows -> 22537 stored (724 exact-factor events, 413 to review).
Symbol changes stored: 1080 (361 touch our stock_master). Listing master rows: 2632.
```

### What is stored

Files in `data/corporate_actions/` (git-ignored, never committed):

| File | Content |
|---|---|
| `corporate_actions_raw.json` | The untouched API response. Kept so a format change never loses data and the text can be re-read later |
| `symbol_changes_raw.csv` | The untouched `symbolchange.csv` |
| `equity_listing.parquet` | Parsed `EQUITY_L.csv` (listing date is a real date) |

MySQL tables (created by migration 008):

* **`corporate_actions`**: one row per action. A line like
  `Bonus 1:1/Face Value Split ... From Rs 10 To Re 1` holds two actions, so it becomes two rows
  (`part_no` 0 and 1). Important columns: `symbol`, `ex_date`, `action_type`
  (`SPLIT`, `BONUS`, `CONSOLIDATION`, `RIGHTS`, `DEMERGER`, `MERGER`, `ARRANGEMENT`,
  `CAPITAL_REDUCTION`, `BUYBACK`, `DIVIDEND`, `MEETING`, `OTHER`), `subject` (NSE's original
  text), `price_factor` and `parse_status`.
* **`symbol_changes`**: `old_symbol`, `new_symbol`, `effective_date`, `company`. This is
  evidence only; it does not merge any price history (renames still go through
  `--apply-symbol-aliases` and its price-continuity check).

#### `parse_status`: how much to trust a row

| Status | Meaning | Used for adjustment? |
|---|---|---|
| `exact` | A split, bonus or consolidation whose ratio was read exactly | Yes (`price_factor` is set) |
| `needs_review` | May move the price but needs a person: mergers, demergers, unreadable text. **Rights issues** are stored as `needs_review` too, but `get_price_adjustment_events` prices them when their terms are clear (see below) | Rights: yes, when priced at read time. The rest: **never automatically** |
| `info` | Dividends, meetings, buybacks: no price adjustment | No |

#### How the price factor is worked out

The factor is what you multiply every price **before** the ex-date by.

| NSE text | Calculation | Factor |
|---|---|---|
| Split, face value Rs 10 to Rs 5 | 5 / 10 | 0.5 |
| Bonus 1:1 (1 new share per 1 held) | 1 / (1 + 1) | 0.5 |
| Bonus 1:2 (1 new share per 2 held) | 2 / (1 + 2) | 0.6667 |
| Consolidation, face value Re 1 to Rs 10 | 10 / 1 | 10 |

#### Rights issues (priced when the events are read)

NSE adjusts its prices for rights issues (its page "Adjustments in case of Corporate Actions").
The factor needs a market price, so it is worked out from the stored **raw** close, not at
download time. With `P` = raw close on the last trading day before the ex-date, `S` = issue
price (face value + the premium printed in the subject; `Premium Rs 0` means face value),
`A` new shares for every `B` held:

```
E = (P - S) * A / (A + B)        factor = (P - E) / P
```

Example: `Rights 1:4 @ Premium Rs 50/-`, face value 10, P = 100: S = 60, E = 8, factor 0.92.
A rights issue stays in the review list (no factor) when: the subject has no premium, two offers
(fully and partly paid), warrants or debentures; the face value is missing; there is no price
before the ex-date; or the issue price is not below the market price. Checked against NSE's
52-week files on 28 clean cases (one rights issue, no other event): 27 matched within 1%.
NSE's own file ignores a few rights issues (for example PRAXIS 2021, WOCKPHARMA 2022), so a
handful of crosscheck differences remain; they are NSE-side, not ours.

Two actions on one day are multiplied: split 10 to 2 (0.2) and bonus 1:1 (0.5) on the same
day give **0.1**. (AHCL, 24 Apr 2026.)

### Reading it from code

```python
from src.db.session import get_db
from src.ingestion.corporate_actions_store import get_price_adjustment_events

with get_db() as session:
    events, review = get_price_adjustment_events(session)

## events: symbol, date, factor, kinds, n_parts   (one row per symbol and ex-date)
## review: symbol, date, action_type, subject     (needs a person, never applied automatically)
print(events[events.symbol == "HARDWYN"])
```

Expected: HARDWYN on 2023-06-05 has `factor` 0.075 (split 10 to 1 = 0.1, bonus 1:3 = 0.75) and
`kinds` `BONUS+SPLIT`.

### How the adjustment uses it

`refresh_adjustment_events` (`src/etl/adjust.py`, run by `--update` and `--refresh-cache`) works in four steps:

1. `read_official_events` reads the exact events above. An empty table stops the command
   ("run --download-corporate-actions").
2. `build_events` keeps an event only if the stock has prices **before** it and a price **on or
   after** it. This drops future ex-dates (the table runs about 3 months ahead) and actions
   from before the stock's first stored price.
3. The owner's `config/adjustment_overrides.csv` is applied last and always wins
   (`apply` an exact factor, `ignore` an official event).
4. The events are stored in `adj_factors` (only rows that changed). When the indicator cache is
   built, `adjusted_prices` (`src/etl/adjusted_prices.py`) multiplies every older price by the
   factors after it. Adjusted prices are never stored in `daily_prices`.

Prices are never used to guess a ratio. `find_unexplained_jumps` only writes a review list
(`reports/adj_events_uncertain.csv`): big overnight moves that no applied event explains, with
a `reason` and an `implied_factor` hint. If a real split is on that list, NSE's data lacks it:
add an `apply` row to the overrides file and run `--refresh-cache`.

A new event takes effect on the next `--update` (or `--refresh-cache`).

### NSE changes formats: how we stay safe

Run the live health check when something looks wrong, or about once a month. It writes nothing:

```bash
python scripts/check_nse_reports.py
```

It prints PASS or FAIL lines (shape, fields, readable wording, three known factors, known
rename and ISIN) and exits with code 1 on any failure. It talks to the real NSE site, so
pytest and CI never run it.

The download itself also protects the data. It stops **before writing to the database**, with a
clear message, when:

* the API answers with something that is not a list of rows (NSE answers "no data" with HTTP
  200 and a small dictionary, not an error);
* a row lacks a required field, or a CSV lacks a required column (CSV columns are matched by
  name, never by position);
* a date is not in `18-Nov-2026` form;
* a long past window comes back empty;
* more than 5 percent of splits, bonuses and consolidations cannot be read (it is 0.13 percent
  today). The limit is `CORP_ACTIONS_MAX_UNPARSED_SHARE` in `config/settings.py`.

The raw response is saved before it is interpreted, so nothing is lost. Stored rows that NSE
stops listing (for example a moved ex-date) are counted in the log and kept, not deleted.

If NSE moves the site to another host, set the environment variable `NSE_API_BASE`
(NSE also mirrors the site on `nseindia.in`).

### Two NSE lists: main board and SME

NSE keeps SME stocks (series SM, ST) in a separate list: `index=sme` instead of
`index=equities`. The download asks both (`CORP_ACTIONS_INDEXES`), one year at a time, and a
symbol lookup asks both too. Until 30 Nov 2026 only `equities` was asked, so every SME split and
bonus (ENSER, CHAVDA, REMUS, ORIANA ...) was missing: 1,522 SME rows were added, among them 154
bonuses and 19 splits with exact factors and 38 rights issues. An empty old SME window is accepted
(the SME list started late); an empty main-board window is still an error.

### Actions with no ex-date (record date only)

NSE lists some actions, mostly consolidations (CCAVENUE 2026: Re 1 to Rs 10) and capital
reductions, with `EX-DATE -` and only a record date. The date-window download
(`from_date`/`to_date`) filters on ex-date, so it never returns them; a lookup by symbol
(`fetch_symbol_actions`) does. `build_action_rows` uses the record date as the ex-date when the
ex-date is blank. Which stocks to ask is decided by the gap flags (`src/etl/jump_flags.py`,
`--check-jump-flags`, section 3, command 12). Found by comparing against the NSE page (issue #148).

### Old abbreviated wording

In late 2016 and early 2017 NSE wrote splits as `Fv Splt Frm Rs 10 To Re 1`. The parser reads
`splt` and `frm` as well, so those splits (JSWSTEEL 2017-01-04 and six others) get their exact
factor. Found because the gap flags listed JSWSTEEL as a 90% gap with only an `OTHER` row nearby.

### Known limits

* The `/api/` path is listed in NSE's robots.txt, so keep the polite pace (one session, one
  call per year, a short pause) and do not run it in a tight loop.
* It has not been tested from a data-centre IP address (NSE sometimes blocks those); test it
  first when the nightly server is set up.
* Mergers and demergers need share prices to compute a factor, so they are listed for review
  only. Rights issues are priced (see above) unless their terms are unclear.
* At least one official bonus shows no price jump in our data (DVL, 2021-08-05, bonus 1:2);
  such cases need a look before adjusting.
