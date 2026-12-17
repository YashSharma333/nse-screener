# P4: tests, benchmarks, RS Rating, run records, match history, Chartink check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the P4 row of the roadmap: prove the engine never looks ahead and is repeatable, add more index benchmarks and an RS Rating (1 to 99), record every run's parameters, keep a per-day history of what a scan matched, and compare that history with the owner's Chartink exports.

**Architecture:** Plain modules and files, no new service. A new package `src/history/` holds run records, match history and the Chartink comparison; it is written by a CLI, never by the API (decision 19: readers never write real data). RS Rating is a cross-sectional rank computed once per cache build into its own Parquet file and joined into scans by date, the same way index prices are. Everything streams or stays small because the server has 951 MB of RAM (decision 32).

**Tech Stack:** Python 3.11 to 3.14, pandas 3.0.6, pyarrow 25.0.1 (already pinned; no new packages), pytest, ruff 0.17.3.

**Spec:** none exists. The binding text is the ROADMAP P4 row ("History backend, run-parameter recording, reconciliation with the maintainer's Chartink history, look-ahead and determinism tests, RS Rating (1 to 99) and more benchmarks; acceptance = the Chartink scan"), [decisions 14, 16, 18, 19, 21, 32](../../DECISIONS.md), and CLAUDE.md "Rules that must not change". The rulings below fill what those texts leave open; each goes into decision 39 in Task 7. Note: ENGINE_REFERENCE has no acceptance-scan section although decision 14 and the roadmap point to one; Task 7 adds it.

## Global Constraints

- No look-ahead: a value on day `t` uses data up to the close of `t` only; every shift and rolling window inside one stock; a test for each (CLAUDE.md).
- Seed every random process. Offline tests: `MYSQL_HOST=127.0.0.1 MYSQL_PORT=1 pytest -q` must pass; coverage stays at or above 70%.
- Readers stay read-only: `api/` and `ui`-style readers import nothing from `src.db`, `src.ingestion` or `src.etl` (`tests/test_import_cycle.py`). `src/history/` may read the cache and write only under the folders in `config/settings.py`.
- Tunables live in `config/settings.py` and are read as `settings.X` when a function runs. New CLI flags, tables and settings each get a test (`tests/test_tunables.py`); the README command list must match `--help` (`tests/test_docs_in_sync.py`).
- No `.csv`/`.xlsx` exports and no `data/` files committed. Chartink files are read from a path the user passes; tests use small synthetic files.
- Memory: read only the rows needed, measure on the server before claiming a number; do not start heavy commands between 17:55 and 19:00 UTC (nightly 18:29 UTC), and run them one at a time with `free -m` first.
- Pin nothing new; no change under `.github/workflows/` (call it out if one becomes necessary).
- Conventional Commits, one branch and PR per task (`feat/p4-<name>`), PR sections Summary / Changes / Commands / Verification / Not verified, a CHANGELOG `Unreleased` line per PR. Never merge.

## Rulings

1. **Runs are JSON files, not MySQL rows.** The API may not write, and a new table needs grants for three database users (decision 21). Files under `settings.RUNS_DIR` (`data/runs/`) are enough to reproduce a run. Cost if wrong: moving to a table later needs a migration and a reader.
2. **History is computed by the CLI, not the API.** The API still scans only the newest day. An API endpoint that reads stored history is a later PR (P8's UI needs it).
3. **RS Rating formula (IBD style):** score = 0.4 x 63-day return + 0.2 x 126-day + 0.2 x 189-day + 0.2 x 252-day return on adjusted close; rating = rank of the score among all `EQ` stocks that have a score on that date, scaled to 1 to 99; NaN when fewer than `RS_RATING_MIN_STOCKS` (100) stocks have a score. A stock needs 253 closes to get a rating. Cost if wrong: a different formula changes every rating; the weights are settings.
4. **More benchmarks:** NIFTY NEXT 50, NIFTY 200, NIFTY MIDCAP 100, NIFTY SMALLCAP 100 and NIFTY TOTAL MARKET, spelled exactly as NSE's `ind_close_all` file spells them (Task 2 checks this against a real file). The owner may change this list before Task 2 starts.
5. **Chartink acceptance** needs two inputs only the owner has: the acceptance scan's condition JSON and Chartink exports per date. Task 6 is built and tested on synthetic files and then waits for the real ones.

## Review Focus

- A stock with fewer than 253 closes, or a ranking date with fewer than 100 rated stocks, must give no RS Rating (NaN), not 1 or 99.
- Two stocks with the same score must get the same rating, and ratings must stay between 1 and 99 with all stocks tied.
- A new index missing on some old days (its file column absent) must leave gaps, not zeros or a forward fill.
- Running the same history twice, or one day truncated, must give identical matches; a corporate action must not make an old day's match change between runs without a changed cache token.
- A Chartink export with another column name, a stock Chartink lists but we have no cache row for, or a date with no rows must be reported as such, not crash the comparison.

---

### Task 1: Look-ahead and determinism tests

**Files:**
- Create: `tests/test_no_lookahead.py`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `REGISTRY` (`src/computation/indicators/resolver.py`), `evaluate` (`src/conditions/evaluate.py`), `scan` (`src/conditions/scan.py`), the seeded price-table helpers in `tests/cache_helpers.py`.
- Produces: tests only.

- [ ] **Step 1: Write the tests** in `tests/test_no_lookahead.py`, each on a seeded random price table of at least 40 stocks and 400 days (`numpy.random.default_rng(7)`):
  - `test_every_indicator_ignores_the_future(name)` parametrized over `REGISTRY`: compute the indicator on the full table and on the table cut after day `d` (several `d`); the value on `d` is identical (`assert_series_equal` on the cut's last row per stock).
  - `test_condition_value_on_a_day_ignores_later_rows`: a tree mixing price, indicator, `days_ago`, math and an index part gives the same boolean for day `d` when later rows are dropped.
  - `test_scan_on_a_past_day_equals_the_all_days_scan_for_that_day`: `scan(c, on_day=d).rows` equals the rows of `scan(c, on_day=None).rows` with date `d`.
  - `test_the_same_scan_twice_gives_the_same_rows`, and `test_scan_batches_do_not_change_the_answer` (run with two different batch sizes via the existing batch setting).
- [ ] **Step 2: Run** `pytest tests/test_no_lookahead.py --no-cov -q`. Expected: pass. A failing indicator is a real bug: stop, report which one and why, and do not weaken the test; the fix is its own PR.
- [ ] **Step 3: Commit** `test: look-ahead and determinism tests for indicators and scans`, with a CHANGELOG line.

### Task 2: More index benchmarks

**Files:**
- Modify: `src/ingestion/benchmark.py`, `run_pipeline.py`, `tests/fixtures/ind_close_all_sample.csv`, `tests/test_benchmark*.py`, `docs/DATA_REFERENCE.md`
- Test: `tests/test_benchmark_indices.py`

**Interfaces:**
- Consumes: `INDEX_NAME_NORMALIZATION`, `canonical_index_code`, `load_benchmark_range`, `NSEIndexSource.fetch_prices`.
- Produces: five new canonical codes (constants `NIFTY_NEXT_50`, `NIFTY_200`, `NIFTY_MIDCAP_100`, `NIFTY_SMALLCAP_100`, `NIFTY_TOTAL_MARKET`) usable as `index` in `IndexNode` with no engine change; `load_benchmark_range(..., refetch: bool = False)`; CLI flag `--refetch` for `--benchmarks`.

- [ ] **Step 1: Confirm the names.** Fetch one real `ind_close_all_DDMMYYYY.csv` with the existing `NSEIndexSource` into the scratchpad (a read-only GET) and copy the exact "Index Name" spellings of the five indices. If NSE spells one differently, use NSE's spelling for the map key and report it. Add one row per new index to `tests/fixtures/ind_close_all_sample.csv` (values from the real file, no personal data).
- [ ] **Step 2: Write failing tests** in `tests/test_benchmark_indices.py`: each new name normalizes to its canonical code (`canonical_index_code("Nifty Next 50") == "NIFTY NEXT 50"` and the other four); `fetch_prices` on the fixture returns rows for all ten indices; an index absent from a day's file gives no row for that day (no zero, no fill); `load_benchmark_range(..., refetch=True)` ignores the per-day Parquet cache (a cached day filtered to five indices is fetched again and now has ten).
- [ ] **Step 3: Implement** the constants and map entries, and `refetch` (skip the per-day cache read when true; the cache write then stores the wider set). Add `--refetch` to the `--benchmarks` command and its help text.
- [ ] **Step 4: Run** `pytest tests/test_benchmark_indices.py tests/test_tunables.py tests/test_docs_in_sync.py --no-cov -q`; expected pass.
- [ ] **Step 5: Commit** `feat(ingestion): five more NSE index benchmarks and --refetch`. The backfill itself (`python run_pipeline.py --benchmarks --refetch`, about 10 years of days, many requests) is **the owner's call to run on the server**, outside 17:55 to 19:00 UTC; the PR's "Not verified" says it was not run.

### Task 3: RS Rating

**Files:**
- Create: `src/computation/rs_rating.py`, `tests/test_rs_rating.py`
- Modify: `config/settings.py`, `src/db/data_service.py`, `src/computation/cache_reader.py`, `src/conditions/nodes.py`, `src/conditions/evaluate.py`, `src/conditions/scan.py`, `src/conditions/describe.py`, `src/conditions/history.py`, `api/catalog.py`, `docs/ENGINE_REFERENCE.md`

**Interfaces:**
- Consumes: the adjusted close per stock from the cache build; `read_benchmarks` pattern for a date-joined table.
- Produces: `rs_score(close: pd.DataFrame) -> pd.DataFrame` (index date, columns symbol, float, NaN until 253 closes); `rs_rating(score: pd.DataFrame, min_stocks: int | None = None) -> pd.DataFrame` (same shape, values 1.0 to 99.0 or NaN); settings `RS_RATING_WEIGHTS = ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))`, `RS_RATING_MIN_STOCKS = 100`, `RS_RATING_CACHE_PATH = data/processed/rs_rating.parquet`; `cache_reader.read_rs_rating() -> pd.DataFrame` with columns `symbol`, `date`, `rs_rating` (float32); `RsRatingNode(days_ago: int = 0)` in `nodes.py` (JSON type `rs_rating`); `evaluate(..., rs=None)` and `scan` pass `rs` like `benchmarks`.

- [ ] **Step 1: Write failing tests** in `tests/test_rs_rating.py` on seeded panels: `rs_score` equals the hand-computed weighted return for one stock; NaN before 253 closes; `rs_rating` is 1 for the lowest and 99 for the highest score of 200 stocks and stays inside 1 to 99; equal scores give equal ratings; all-tied gives one value inside 1 to 99; fewer than 100 scored stocks gives NaN for that date; a stock's rating on day `t` does not change when later days are dropped (look-ahead); only `EQ` stocks are ranked; `read_rs_rating` returns the saved file; `RsRatingNode` round-trips JSON and `days_ago` shifts inside each stock.
- [ ] **Step 2: Run** them; expected FAIL (module missing).
- [ ] **Step 3: Implement** `rs_score` and `rs_rating` as pure functions (rank with `method="average"`, scale `1 + 98 * (rank - 1) / (n - 1)`, rounded to one decimal is NOT applied; keep float).
- [ ] **Step 4: Build the file.** In `src/db/data_service.py` add `build_rs_rating_cache()`: reads only `symbol`, `date`, `close` of `EQ` stocks for the last `INDICATOR_HISTORY_YEARS` years from the cache in batches into a date by symbol panel (about 3,400 stocks x 500 days of float32, well under 10 MB), calls the two functions, writes the long-format Parquet atomically (temp file then rename, like `save_benchmarks_parquet`). Call it at the end of the cache refresh. The cache token used by the API (`cache_token()`) must change when this file changes.
- [ ] **Step 5: Engine.** `RsRatingNode` evaluates by a `(symbol, date)` merge against `rs`, shifting by `days_ago` inside each stock; `rows_needed` for it is `days_ago + 1`; `describe.py` prints `RS Rating` (and `N day ago`); `api/catalog.py` lists it as a value with its range 1 to 99; scans without `rs` and a tree that uses the node raise `ConditionError("RS Rating is not built yet; run --refresh-cache")`.
- [ ] **Step 6: Run** the new tests, `tests/test_scan_speed.py`, `tests/test_conditions.py`, `tests/test_catalog*.py` and the API's OpenAPI test with `--no-cov`; expected pass. If the web job's OpenAPI check needs `web/openapi.json` regenerated, do it as `web/package.json` says and call it out. **The web rule builder does not get an RS Rating picker in this PR** (own PR).
- [ ] **Step 7: Measure on the server** (owner's go-ahead, one command, `free -m` first): the build time and peak memory of `build_rs_rating_cache()`; record them in the PR. Not before running it can anyone say the nightly stays under its limits.
- [ ] **Step 8: Commit** `feat(conditions): RS Rating (1 to 99) as a date-joined value`.

### Task 4: Run records

**Files:**
- Create: `src/history/__init__.py`, `src/history/runs.py`, `tests/test_history_runs.py`
- Modify: `config/settings.py`, `.gitignore` (only if `data/runs/` is not already ignored)

**Interfaces:**
- Produces: `@dataclass(frozen=True) class RunRecord` with `run_id: str`, `condition: dict`, `condition_key: str`, `data_date: str`, `indicators_schema_version: int`, `code_version: str`, `settings: dict[str, float | int | str]`, `stocks_scanned: int`, `matches: int`, `seconds: float`, `started_at: str`; `make_run(condition, result, *, now: datetime | None = None) -> RunRecord` (`run_id` = first 16 hex of the SHA-256 of `condition_key`, `data_date`, `code_version`, `indicators_schema_version`, so the same inputs give the same id); `write_run(record, runs_dir: Path | None = None) -> Path`; `read_run(run_id, runs_dir=None) -> RunRecord`; `list_runs(runs_dir=None) -> list[RunRecord]` newest first; setting `RUNS_DIR`. `code_version` is the output of `git rev-parse --short HEAD`, else `"unknown"`. `settings` records `SCAN_TIME_LIMIT_SECONDS`, `SCAN_HISTORY_TOLERANCE`, `RS_RATING_WEIGHTS` and `RS_RATING_MIN_STOCKS`.

- [ ] **Step 1: Write failing tests:** same inputs give the same `run_id`; changing the condition, data date or code version changes it; `write_run` then `read_run` round-trips every field; `list_runs` is newest first; a corrupt file is skipped with a warning, not fatal; writing goes through the redirected test folder and never to the real `data/` (the session guard in `tests/real_files_guard.py` must stay green); a run record holds no password or environment value (assert on the field list).
- [ ] **Step 2: Run** (FAIL), **Step 3: implement**, writing JSON atomically (temp then rename), **Step 4: run** (PASS).
- [ ] **Step 5: Commit** `feat(history): run records as JSON files`.

### Task 5: Match history and its CLI

**Files:**
- Create: `src/history/matches.py`, `src/history/cli.py`, `tests/test_history_matches.py`
- Modify: `config/settings.py` (`HISTORY_DIR`, `HISTORY_MAX_DAYS = 250`), `README.md`, `docs/DATA_REFERENCE.md`

**Interfaces:**
- Consumes: `scan` (Task 3's `rs` parameter included), `RunRecord`, `make_run`, `write_run`, `condition_key`.
- Produces: `compute_history(condition: dict, *, days: int, time_limit_seconds: float | None = None) -> HistoryResult` with `matches: pd.DataFrame` (`date`, `symbol`, sorted), `dates: list[date]` (the last `days` trading dates in the cache) and `run: RunRecord`; `save_history(result: HistoryResult) -> Path` (writes `HISTORY_DIR/<condition_key>.parquet` atomically and the run record); `read_history(condition_key: str) -> pd.DataFrame`. CLI `python -m src.history.cli run <condition.json> --days N` and `python -m src.history.cli show <condition_key>`. Errors: `days` above `HISTORY_MAX_DAYS` or below 1 raises `ValueError`.

- [ ] **Step 1: Write failing tests** on the seeded cache helpers: the matches for each date equal `scan(on_day=date)` run separately for three dates; `days=5` returns exactly the last 5 trading dates, including dates with no matches in `dates`; two runs give identical frames; a cache with fewer than `days` dates returns the dates it has and says so in the run's `matches`/dates (no padding); `days=0` and `days=251` raise; `read_history` of an unknown key raises `FileNotFoundError` with the key in the message; the CLI exits 0 with the path and 2 on a bad file.
- [ ] **Step 2: Run** (FAIL). **Step 3: Implement** with one `scan(condition, on_day=None)` pass, then keep rows whose date is in the last `days` trading dates (the pass already holds only matching rows).
- [ ] **Step 4: Run** the tests, `tests/test_docs_in_sync.py` and ruff (PASS).
- [ ] **Step 5: Measure on the server** (owner's go-ahead): one real library scan with `--days 60`: seconds and `MemoryPeak`; put the numbers in the PR. If peak memory is above about 350 MB, stop and report; the fix is scanning in date windows, a follow-up.
- [ ] **Step 6: Commit** `feat(history): per-day match history and a CLI`.

### Task 6: Compare with Chartink exports

**Files:**
- Create: `src/history/reconcile.py`, `tests/test_history_reconcile.py`
- Modify: `src/history/cli.py`, `README.md`, `docs/DATA_REFERENCE.md`

**Interfaces:**
- Consumes: `read_history`, the corporate-action events loader the adjustment code already uses (find it in `src/etl/adjust.py`), a path to the owner's Chartink files.
- Produces: `read_chartink(path: Path) -> pd.DataFrame` with `date`, `symbol`; it accepts a CSV whose symbol column is named `Symbol` or `symbol` and whose date comes from a `date` column or, when absent, from a file name `YYYY-MM-DD.csv`; a folder reads every `*.csv` in it. `compare(ours: pd.DataFrame, theirs: pd.DataFrame) -> Reconciliation` with `per_date` (date, ours, theirs, both, only_ours, only_theirs), `only_ours`, `only_theirs`, `unknown_symbols` (theirs, no cache row). CLI `python -m src.history.cli compare <condition_key> <chartink path> [--report]` prints the per-date table and writes `reports/chartink_<key>.csv` with `--report`; a column `recent_action` marks a differing stock that had a split, bonus or consolidation in the 60 days before.

- [ ] **Step 1: Write failing tests** with tiny synthetic files in `tmp_path`: identical sets give zero differences; one extra on each side lands in the right list; a Chartink stock with no cache row goes to `unknown_symbols`, not `only_theirs`; a date present on only one side is a row in `per_date` with zeros on the other; a wrong column name raises `ValueError` naming the columns found; a stock with a corporate action in the 60 days is flagged; the report path is under `reports/` (redirected in tests).
- [ ] **Step 2: Run** (FAIL), **Step 3: implement** (set operations per date), **Step 4: run** (PASS).
- [ ] **Step 5: Wait for the owner's inputs.** The task is built and merged on synthetic data. The acceptance check itself needs the acceptance scan's condition JSON (saved as a library or My Scans JSON, never committed with data) and the Chartink exports for at least 5 dates; the owner runs `compare` on the server, or hands the files over. Accepted when every difference is either flagged `recent_action` or a Chartink error listed in ROADMAP risk 6 (the 8 Dec 2026 scan matched 23 of 24, the 24th being a Chartink error). The owner judges; there is no CI gate.
- [ ] **Step 6: Commit** `feat(history): compare match history with Chartink exports`.

### Task 7: Docs, decision and roadmap

**Files:**
- Modify: `docs/DECISIONS.md`, `docs/ENGINE_REFERENCE.md`, `docs/ROADMAP.md`, `docs/DATA_REFERENCE.md`, `docs/ARCHITECTURE.md`, `CHANGELOG.md`

- [ ] **Step 1:** Decision 39 with the five rulings above and their costs; **Step 2:** an "Acceptance scan" section in ENGINE_REFERENCE (the owner's scan JSON, the definitions of decision 14, the compare command and the pass rule); **Step 3:** ROADMAP P4 status line and the architecture paragraph for `src/history/`; **Step 4:** run `pytest tests/test_docs_in_sync.py --no-cov -q`; **Step 5:** commit `docs: P4 decision, acceptance scan and status`. Written by the controller after the tasks, not by an implementer.

## Not planned here

An API endpoint or web screen for history or RS Rating, an RS Rating picker in the rule builder, a MySQL table for runs, backtests (P5), and any change to the nightly job's steps beyond the RS Rating file build in Task 3 (whose time and memory Task 3 Step 7 measures first).

## Open questions for the owner (answers change Tasks 2 and 6)

1. Is the Task 2 index list right (NEXT 50, 200, MIDCAP 100, SMALLCAP 100, TOTAL MARKET), or do you want sector indices such as BANK and IT?
2. What does your Chartink export look like (columns, one file per date or one file for all dates)? Please send one sample with the symbols only.
3. Which scan is the acceptance scan (name or JSON)?
4. Are the IBD weights in ruling 3 what you want for RS Rating?
