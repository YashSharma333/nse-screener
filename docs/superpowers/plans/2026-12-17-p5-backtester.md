# P5: backtester (engine, command line, saved results, results page)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a strategy file's entry condition into trades and an equity curve under the locked backtest rules (decision 16), credit dividends as cash (#183), record the exact costs used (#140), save every run as files, and show saved runs in the web app.

**Architecture:** A new package `src/backtest/`, written in two stages so it fits 1 GB of RAM. Stage A streams the stocks a batch at a time and, for each stock, finds the entry signals and walks every signal forward to its exit using only that stock's own bars (a stock's exit never depends on the portfolio). Stage B is a small loop over the resulting candidate trades in date order: sizing, position limits, heat, cash, costs, dividends, daily equity. Runs are folders of files under `data/backtests/`, written by the command line only; the API reads them (decision 19), and the web app lists and draws them. A backtest never runs from the web page.

**Tech Stack:** Python 3.11 to 3.14, pandas 3.0.6, numpy, pyarrow 25.0.1 (all already pinned; no new packages), FastAPI, React 19 + Vite + TanStack Query + Lightweight Charts (already used), pytest, vitest, ruff 0.17.3.

**Spec:** none exists. The binding texts are [decision 16](../../DECISIONS.md#16-backtest-rules-are-locked), CLAUDE.md "Rules that must not change", issues #183 (dividends) and #140 (record the cost rates), ROADMAP row P5, and the owner's answers of 17 Dec 2026: build the engine and a results page, and trade every series (EQ, BE, BZ, SM, ST), not only EQ.

## Global Constraints

- **Locked rules (decision 16):** signal at the close of `t`, fill at the open of `t+1`; stop and target in the same bar means the stop was hit first; a gap through a stop exits at the open; costs and slippage always on (Zerodha rates, 10 bps slippage; a missing `config/costs.json` is an error); every random process seeded (this engine has none); every shift and rolling window inside one stock, with a test; ATR is Wilder (the existing `atr` indicator).
- Every result carries `survivorship_biased` (true: there is no per-date tradable universe yet, ROADMAP risk 1).
- Readers stay read-only: `api/` imports nothing from `src.db`, `src.ingestion`, `src.etl` (`tests/test_import_cycle.py`, `tests/test_api_*`). Only the command line and `run_pipeline.py` write; the API and the web app only read `data/backtests/`.
- Memory (1 GB server): read the price file a batch of whole stocks at a time (CLAUDE.md: never load 10 years of all stocks into one DataFrame); never hold the whole price file. Measure on the server before claiming a number. Heavy commands one at a time, `free -m` first, none between 17:55 and 19:00 UTC (nightly 18:29 UTC), none started after 17:30 UTC. `npm install`, builds and full lint do not fit here: run `vitest` per file, `tsc -b`, and eslint on changed files only.
- Tunables live in `config/settings.py` and are read as `settings.X` when a function runs; each new setting, CLI flag and table gets a test (`tests/test_tunables.py`); the README command list matches `--help` (`tests/test_docs_in_sync.py`).
- No `data/` files, `.csv` or `.xlsx` committed. `data/backtests/*` is git-ignored.
- Pin nothing new. No change under `.github/workflows/` (call it out in the PR if one becomes necessary).
- Conventional Commits, one branch and one PR per task (`feat/p5-<name>`), PR sections Summary / Changes / Commands / Verification / Not verified (+ "Rulings I made"), a CHANGELOG `Unreleased` line per PR, decisions in `docs/DECISIONS.md`. Never merge a PR. When a PR depends on the previous task, base it on that branch and say so in the title (as P4 did).

## Rulings (made while planning; the owner may change them before the task that uses them starts)

1. **A separate ten-year price file.** The live indicator cache keeps 2 years (`INDICATOR_HISTORY_YEARS = 2`, 2024-12-16 to 2026-12-16 on 17 Dec 2026), and a 252-day indicator needs a year of warm-up, so a backtest on it would have about one usable year. Task 2 builds `data/processed/backtest_prices.parquet` (adjusted open, high, low, close, volume and series for every stock back to 2016-11-21, base columns only, written by `run_pipeline.py --backtest-prices`, never by the nightly job). The engine computes indicators from those prices with the same calculators the cache used. Cost if wrong: one more file (about 150 to 250 MB on disk, to be measured) and a manual refresh; the nightly job and the 2-year cache are untouched.
2. **Run from the command line, view on the web.** The web page lists and draws saved runs. A "Run backtest" button would need the API to write files (decision 19) and a ten-year pass is far beyond the 120 s scan limit on this server. Cost if wrong: the owner runs one command per backtest; a later P8 decision can add a queue.
3. **All series are tradable (the owner's answer).** The default is every series the entry condition matches. `--series EQ` (or `EQ,BE`) limits it and is recorded in the run. Slippage stays at 10 bps for all series, which is optimistic for SME (SM, ST) stocks; each trade stores its series and the results page can filter by it. A signal whose next day has no bar or no volume is not filled and is counted as `no_fill`.
4. **Fill and sizing detail.** The entry fills at the open of `t+1`; the initial stop, target and R use that raw open; slippage and fees are applied by the cost functions on the fill (a buy costs more, a sell yields less); shares are sized on the slipped fill price. The stop and target are checked from the entry bar itself. Exits made by a time limit or by an `exit_rules` condition are signals at a close and fill at the next open (same locked rule). A position still open when a stock's data ends exits at its last close with reason `end_of_data`.
5. **One position per stock; slots are filled by liquidity.** A signal for a stock that is already held is ignored. When more signals arrive on one day than there are free slots, they are taken in order of turnover on the signal day (`close * volume`, known at the close, no look-ahead), highest first, then symbol A to Z. Cost if wrong: a different, still deterministic, trade list.
6. **Dividends:** credited in cash to a position that is open at the close before the ex-date and still open on the ex-date (`entry_date < ex_date <= exit_date`), `shares * amount_per_share`, no tax. A dividend whose amount cannot be read from NSE's text is counted in the run record (`dividends_unparsed`), not guessed. The result reports price return and total return separately.
7. **Basic statistics only.** The run summary has trades, win rate, net and gross profit, costs, dividends, price return, total return, max drawdown, average R and average days held. CAGR, Sharpe, Sortino, expectancy and MAE/MFE are P7.
8. **Default period:** from the 253rd trading date of the price file (the first day a 252-day indicator exists) to the newest date. `--start` and `--end` override. Capital defaults to 500,000 (what `python -m src.strategies.cli signals` already uses).

## Review Focus

- A signal on the newest day of data has no `t+1`: no trade, counted as `no_fill`, never an index error.
- A bar where the low is at or below the stop and the high is at or above the target exits at the stop; an open at or below the stop exits at the open, not at the stop price.
- A condition that matches almost every stock-day must stop with a plain message (`BACKTEST_MAX_SIGNALS`), not run out of memory.
- Signals for the same stock on consecutive days must not open two positions; more signals than free slots must pick the same stocks on every run.
- A dividend text the parser cannot read is counted in the run record; a dividend with an ex-date on the entry day is not credited.
- Running the same backtest twice gives byte-identical `trades.parquet`, `equity.parquet` and `run.json`.
- A delisted stock (bars end while the position is open) exits at its last close with reason `end_of_data` and is flagged, not dropped.

---

### Task 1: Dividend amounts

**Files:**
- Create: `src/backtest/__init__.py` (one-line docstring), `src/backtest/dividends.py`
- Test: `tests/test_backtest_dividends.py`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Produces: `parse_dividend_per_share(subject: str) -> float | None`; `@dataclass(frozen=True) Dividends(rows: pd.DataFrame, unparsed: int)` where `rows` has `symbol`, `ex_date` (`datetime.date`), `amount` (float, rupees per share); `load_dividends(session: Session | None = None) -> Dividends` (reads `CorporateAction` rows with `action_type == "DIVIDEND"`; the only database read of the engine, used by the command line, never by `api/`).

- [ ] **Step 1: Collect the real wordings.** On the server, as `nse`, run a read-only query for `SELECT subject, COUNT(*) FROM corporate_actions WHERE action_type = 'DIVIDEND' GROUP BY subject ORDER BY 2 DESC LIMIT 80` (the app's own session, no write). Turn each distinct *pattern* (not each company) into one test row; commit no data, only the wordings with made-up numbers. Expected: at least "Dividend - Rs 5 Per Share", "Interim Dividend - Rs 2.50 Per Share" and "Special Dividend - Rs 10 Per Share" style rows; if a wording has no number, its row expects `None`.
- [ ] **Step 2: Write the failing tests** `test_parse_dividend_per_share[<wording>]` (one parametrized case per pattern from Step 1, plus "Re 1", "Rs. 0.5", two amounts in one subject (an interim and a special: the amounts add), and a text with no amount: `None`), `test_load_dividends_counts_the_unparsed` (an in-memory SQLite session with three DIVIDEND rows, one unreadable: `unparsed == 1`, two rows), and `test_load_dividends_ignores_other_action_types`.
- [ ] **Step 3: Run** `pytest tests/test_backtest_dividends.py --no-cov -q`. Expected: FAIL (module missing).
- [ ] **Step 4: Implement** `parse_dividend_per_share` with one compiled regex for the rupee amount after `Rs`/`Re`/`Rs.` and `load_dividends` with a `select` on `CorporateAction` (`symbol`, `ex_date`, `subject`), in `src/backtest/dividends.py`.
- [ ] **Step 5: Run** the same tests. Expected: PASS. Run `ruff check .` and `ruff format --check .`.
- [ ] **Step 6: Commit** `feat(backtest): read dividend amounts per share (P5, task 1)`, CHANGELOG line, open the PR.

### Task 2: A ten-year price file for backtests

**Files:**
- Modify: `config/settings.py` (`BACKTEST_PRICES_PATH = PROJECT_ROOT / "data" / "processed" / "backtest_prices.parquet"`), `src/db/data_service.py`, `src/computation/cache_reader.py`, `run_pipeline.py`, `README.md`, `docs/DATA_REFERENCE.md`, `.gitignore` (already ignores `data/processed/*`; check), `CHANGELOG.md`
- Create: `src/backtest/prices.py`
- Test: `tests/test_backtest_prices.py`, `tests/test_run_pipeline.py` (new flag)

**Interfaces:**
- Consumes: the existing per-stock-batch cache writer in `src/db/data_service.py` (read how `refresh_rs_rating_cache` and the indicator build write atomically), `iter_stock_batches` in `cache_reader.py`.
- Produces: `build_backtest_prices() -> Path | None` in `data_service.py` (adjusted `symbol, date, series, open, high, low, close, volume`, one row group per batch of whole stocks, atomic write, plus `backtest_prices.meta.json` with `db_max_date`, `adj_factors_count`, `built_at`); `iter_stock_batches(..., cache_path: Path | None = None)` (a new keyword, default unchanged); `src/backtest/prices.py`: `iter_price_batches(columns=None, symbols=None) -> Iterator[pd.DataFrame]` (reads `settings.BACKTEST_PRICES_PATH`, raises `BacktestPricesMissing` with the message "No backtest price file. Run: python run_pipeline.py --backtest-prices" when absent) and `prices_token() -> str` (mtime_ns plus the meta file's `db_max_date`); CLI flag `python run_pipeline.py --backtest-prices`.

- [ ] **Step 1: Write failing tests:** `test_build_backtest_prices_has_every_day_not_only_two_years` (a small database fixture with 3 years of rows for 3 stocks: the file spans all of it, columns exactly as above, no indicator columns); `test_iter_price_batches_yields_whole_stocks`; `test_iter_price_batches_without_a_file_says_what_to_run`; `test_the_flag_is_in_help_and_readme` (follow `tests/test_run_pipeline.py` and `tests/test_docs_in_sync.py`); `test_base_columns_table_gives_the_same_signals_as_the_cache_table` (on the cache test helpers in `tests/cache_helpers.py`: `evaluate(condition, table_with_stored_indicator_columns)` equals `evaluate(condition, table_with_only_base_columns)` for a tree using sma, ema, rsi, a 252-day window and `days_ago`).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the four items in the Interfaces block. `build_backtest_prices` reuses the adjusted-price reader the cache build uses, with no history limit and no indicator step; it must stream a batch of stocks at a time (no whole-table read).
- [ ] **Step 4: Run** the tests, then `ruff`. Expected: PASS.
- [ ] **Step 5: Measure on the server** (owner step, one command, outside 17:55 to 19:00 UTC, `free -m` first): `python run_pipeline.py --backtest-prices`; record time, file size and `MemoryPeak` in the PR under Verification. If the peak is above 450 MB, stop and report: batch size is the knob.
- [ ] **Step 6: Commit** `feat(backtest): ten-year price file for backtests (P5, task 2)`.

### Task 3: One trade walked forward (the locked rules)

**Files:**
- Create: `src/backtest/simulate.py`
- Test: `tests/test_backtest_simulate.py`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `initial_stop`, `target_price`, `trail_next`, `r_multiple`, `round_to_tick` (`src/strategies/risk.py`); `ExitSpec` (`src/strategies/spec.py`).
- Produces: `@dataclass(frozen=True) Bars(dates: np.ndarray, open: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray, volume: np.ndarray, atr: np.ndarray)` (one stock, oldest first; `atr` is the Wilder 14-day value at each close); `@dataclass(frozen=True) Walk(entry_index: int, entry_price: float, initial_stop: float, target: float | None, exit_index: int, exit_price: float, reason: str, r_multiple: float)` with `reason` one of `stop`, `gap_stop`, `target`, `gap_target`, `time`, `rule`, `end_of_data`; `walk_trade(bars: Bars, signal_index: int, exit: ExitSpec, exit_flags: np.ndarray | None = None) -> Walk | str` (a `str` is a skip reason: `no_fill` or `bad_stop`).

- [ ] **Step 1: Write the failing tests** with hand-built bars (each names the rule it proves, one assert per behaviour):
  - `test_fills_at_the_next_open_not_the_signal_close`; `test_signal_on_the_last_bar_has_no_fill` (returns `"no_fill"`); `test_next_bar_without_volume_has_no_fill`.
  - `test_stop_and_target_in_one_bar_exit_at_the_stop`; `test_gap_below_the_stop_exits_at_the_open`; `test_gap_above_the_target_exits_at_the_open`; `test_stop_is_checked_on_the_entry_bar`.
  - `test_atr_stop_and_rr_target_use_the_raw_open` (values from `initial_stop` and `target_price`); `test_a_stop_above_the_entry_is_a_bad_stop` (returns `"bad_stop"`).
  - `test_trailing_stop_only_moves_up_and_uses_highs_up_to_the_previous_close`; `test_breakeven_moves_the_stop_after_the_gain_in_r_and_never_looser`.
  - `test_time_exit_fills_at_the_open_after_the_last_allowed_session` (`max_holding_days`, the entry day counts as session 1); `test_exit_rule_true_at_a_close_exits_at_the_next_open`.
  - `test_data_ending_while_open_exits_at_the_last_close` (reason `end_of_data`).
  - `test_walk_uses_only_this_stocks_bars`: changing a different array of bars cannot change the result (the look-ahead test the rules require: also truncate the bars after the exit and expect the same `Walk`).
- [ ] **Step 2: Run** `pytest tests/test_backtest_simulate.py --no-cov -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `walk_trade` as one forward loop over the bars after the signal, checking in this order each bar: open at or below the stop (`gap_stop`), low at or below the stop (`stop`), open at or above the target (`gap_target`), high at or above the target (`target`); at each close update the trailing stop and breakeven for the next bar, then test the time limit and `exit_flags[i]` (both fill at the next open).
- [ ] **Step 4: Run** the tests, then `ruff`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(backtest): walk one trade forward under the locked rules (P5, task 3)`.

### Task 4: Candidate trades from the price file

**Files:**
- Create: `src/backtest/candidates.py`
- Modify: `src/conditions/scan.py` (extract the per-batch evaluation the scan already does, including the RS Rating attach, into a public `evaluate_batch(condition, batch, *, benchmarks=None, rs_rating=None, values=None)` that `scan` then calls; behaviour and tests of `scan` unchanged), `config/settings.py` (`BACKTEST_MAX_SIGNALS = 300_000`), `CHANGELOG.md`
- Test: `tests/test_backtest_candidates.py`

**Interfaces:**
- Consumes: `iter_price_batches` (task 2), `walk_trade`, `Bars` (task 3), `StrategySpec` (`src/strategies/spec.py`), `evaluate_batch` (this task).
- Produces: `@dataclass(frozen=True) Candidates(rows: pd.DataFrame, signals: int, skipped: dict[str, int])` with `rows` columns `symbol, series, signal_date, entry_date, entry_price, initial_stop, target, exit_date, exit_price, exit_reason, r_multiple, signal_turnover` (sorted by `entry_date`, then `signal_turnover` descending, then `symbol`); `find_candidates(spec: StrategySpec, *, start: date, end: date, series: tuple[str, ...] | None = None) -> Candidates` (raises `ValueError` with "this condition matches too often ... narrow it" when the signal count passes `settings.BACKTEST_MAX_SIGNALS`).

- [ ] **Step 1: Write the failing tests** on a small seeded price file written to a temporary `BACKTEST_PRICES_PATH` (the `tests/conftest.py` sandbox already redirects the other cache paths; add this one): `test_signals_become_candidates_with_the_walks_values`; `test_the_series_filter_limits_the_stocks`; `test_signals_outside_start_and_end_are_ignored` (a signal before `start` still lets indicators use the rows before it); `test_too_many_signals_stops_with_a_message`; `test_batch_size_does_not_change_the_candidates`; `test_an_rs_rating_entry_condition_works` (the deferred P4 minor: strategies never attached `rs_rating`); `test_scan_still_gives_the_same_rows` (regression for the extracted `evaluate_batch`, on the existing scan test tables).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `find_candidates`: per batch, `evaluate_batch` for the entry condition and each exit rule (OR-ed into one `exit_flags` array per stock) and the ATR column; for each signal date in `[start, end]` call `walk_trade`; count `no_fill` and `bad_stop` in `skipped`. Keep only the columns listed above.
- [ ] **Step 4: Run** the tests plus `tests/test_scan*.py`, then `ruff`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(backtest): candidate trades streamed from the price file (P5, task 4)`.

### Task 5: Portfolio, costs, dividends, equity

**Files:**
- Create: `src/backtest/portfolio.py`
- Test: `tests/test_backtest_portfolio.py`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `Candidates` (task 4), `Dividends` (task 1), `position_size`, `portfolio_heat` (`src/strategies/risk.py`), `calculate_round_trip_costs` (`src/strategies/costs.py`), `PositionSizingSpec`, `CostModelSpec.rates()` (`src/strategies/spec.py`), `iter_price_batches` (for the daily closes of the held stocks only).
- Produces: `@dataclass(frozen=True) Portfolio(trades: pd.DataFrame, equity: pd.DataFrame, skipped: dict[str, int], dividends_total: float)` with `trades` columns `symbol, series, entry_date, exit_date, shares, entry_price, exit_price, exit_reason, gross_pnl, costs, dividends, net_pnl, r_multiple, days_held` and `equity` columns `date, equity, cash, open_positions`; `allocate(candidates: pd.DataFrame, *, sizing: PositionSizingSpec, rates: dict, dividends: pd.DataFrame, capital: float, dates: list[date], include_stcg: bool = False) -> Portfolio` (`skipped` keys: `already_open`, `slots_full`, `heat_limit`, `no_cash`, `zero_shares`).

- [ ] **Step 1: Write the failing tests** (hand-built candidates and closes, one behaviour each): `test_one_position_per_symbol`; `test_slots_are_taken_in_turnover_order_then_symbol` (and the same rows on a second call); `test_max_positions_and_heat_limit_skip_with_a_reason`; `test_shares_are_sized_on_the_slipped_fill_price_and_capped_by_cash`; `test_costs_come_from_the_rates_passed_in` (change `slippage_bps` and see the net profit move); `test_dividend_credited_only_when_held_over_the_ex_date` (entry before, entry on, exit on, exit before the ex-date: four cases); `test_equity_is_cash_plus_marked_positions_each_day`; `test_price_return_and_total_return_differ_by_the_dividends`; `test_a_zero_trade_run_still_has_a_flat_equity_curve`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `allocate` as one loop over trading dates: close the trades whose `exit_date` is the day (cash in, dividends, costs), then open the day's candidates in order (sizing, limits, cash), then mark equity at the close. Read the closes of the accepted trades' stocks in one extra streaming pass (columns `symbol`, `date`, `close`, only those symbols).
- [ ] **Step 4: Run** the tests, then `ruff`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(backtest): portfolio, costs, dividends and the equity curve (P5, task 5)`.

### Task 6: Run records, files and the command line

**Files:**
- Create: `src/backtest/results.py`, `src/backtest/cli.py`
- Modify: `config/settings.py` (`BACKTESTS_DIR = PROJECT_ROOT / "data" / "backtests"`), `.gitignore` (`data/backtests/*`), `pyproject.toml` (T201 ignore for `src/backtest/cli.py`, as for `src/history/cli.py`), `README.md`, `docs/DATA_REFERENCE.md`, `CHANGELOG.md`
- Test: `tests/test_backtest_results.py`, `tests/test_backtest_cli.py`

**Interfaces:**
- Consumes: everything above; `StrategySpec.spec_hash`, `CostModelSpec.rates()`, `read_library` (`src/strategies/library.py`), `git_short_sha` (`src/history/runs.py`), `INDICATORS_SCHEMA_VERSION`.
- Produces: `@dataclass(frozen=True) BacktestRun` (the content of `run.json`: `run_id`, `strategy_name`, `strategy_id`, `spec_hash`, `spec` (the strategy as JSON), `cost_rates` (the resolved rates, issue #140), `params` (`start`, `end`, `capital`, `series`, `include_stcg`), `data_date`, `prices_token`, `code_version`, `indicators_schema_version`, `survivorship_biased: bool`, `signals`, `skipped`, `dividends_unparsed`, `summary`, `started_at`, `seconds`); `run_backtest(spec: StrategySpec, *, strategy_id: str, start=None, end=None, capital=500000.0, series=None, include_stcg=False) -> tuple[BacktestRun, Portfolio]`; `write_run(run, portfolio) -> Path` (folder `data/backtests/<run_id>/` with `run.json`, `trades.parquet`, `equity.parquet`; temp folder then rename); `read_run(run_id) -> BacktestRun`; `list_runs() -> list[BacktestRun]` (newest first, a broken folder skipped with a warning); `summarize(portfolio, capital) -> dict` (the keys of ruling 7). CLI: `python -m src.backtest.cli run <strategy.json | library id> [--start D] [--end D] [--capital N] [--series EQ,BE] [--stcg]`, `list`, `show <run_id>`.

- [ ] **Step 1: Write the failing tests:** `test_run_id_changes_with_the_strategy_the_rates_the_period_and_the_data` (change each input in turn: five different ids; the same inputs twice: the same id); `test_run_json_records_the_cost_rates_actually_used` (a strategy with a `slippage_bps` override: the record shows it; `spec_hash` is unchanged by `costs.json` but the run id is not); `test_running_twice_writes_identical_files` (byte-identical, the determinism rule); `test_survivorship_flag_is_always_true`; `test_summary_numbers_on_a_known_trade_list` (hand-checked: win rate, net, total and price return, max drawdown); `test_a_missing_costs_file_is_an_error`; CLI: `test_cli_run_list_show_round_trip`, `test_cli_accepts_a_library_id_and_a_file_path`, `test_cli_without_a_price_file_says_what_to_run`, `test_help_and_readme_agree`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the module and the CLI. The run id is the first 12 hex characters of a SHA-256 over `spec_hash`, the canonical JSON of `cost_rates`, `params`, `data_date`, `prices_token`, `code_version` and the schema version. Dates are ISO strings in `run.json`.
- [ ] **Step 4: Run** the tests and `ruff`. Expected: PASS.
- [ ] **Step 5: Real run (owner step, outside 17:55 to 19:00 UTC):** `python -m src.backtest.cli run swing_momentum_2r`; record time, `MemoryPeak`, number of signals and trades in the PR. If the peak is above 450 MB or the run takes over 30 minutes, stop and report: the first fix is the candidate pass, not the portfolio loop.
- [ ] **Step 6: Commit** `feat(backtest): run records, saved files and the command line (P5, task 6)`.

### Task 7: API routes that read saved runs

**Files:**
- Create: `api/backtests.py`, `api/routes/backtests.py`
- Modify: `api/main.py` (register the router), `api/schemas.py`, `config/settings.py` (`API_BACKTEST_TRADES_MAX = 500`), `web/openapi.json` (`python -m scripts.dump_openapi`), `docs/ARCHITECTURE.md`, `CHANGELOG.md`
- Test: `tests/test_api_backtests.py`; extend `tests/test_api_errors.py`

**Interfaces:**
- Consumes: the files written by task 6 (`BACKTESTS_DIR`); the API may not import `src.backtest.dividends`, `src.db`, `src.ingestion`, `src.etl`, so `api/backtests.py` reads `run.json` and the two Parquet files directly.
- Produces: `GET /api/backtests` (list of run summaries, newest first), `GET /api/backtests/{run_id}` (the whole `run.json`), `GET /api/backtests/{run_id}/trades?limit=&offset=&sort=&descending=&series=` (a page of trades and the total; `limit` 1 to `API_BACKTEST_TRADES_MAX`; `sort` one of the trade columns), `GET /api/backtests/{run_id}/equity` (all equity points). 404 for an unknown or malformed id (the id is checked against `^[0-9a-f]{12}$` before any path is built), 422 for a bad `limit`, `offset` or `sort`, 503 when `data/backtests/` does not exist yet (the list route returns `[]` instead).

- [ ] **Step 1: Write the failing tests** on a run written by `write_run` into the sandboxed `BACKTESTS_DIR`: list order and fields; the run route returns the recorded cost rates; trades paging, sort and `series` filter; equity length; `test_unknown_and_path_like_ids_are_404` (`../x`, uppercase, 13 characters); `test_bad_limit_offset_sort_are_422`; `test_no_backtest_folder_lists_nothing`; `test_the_api_never_writes` (the folder's mtime and file list unchanged after every route); the import-boundary test already in `tests/test_api_*` must still pass; declared error codes match (`tests/test_api_errors.py`).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the reader (small file reads; only the requested trade page is turned into JSON) and the routes with `response_model`s in `api/schemas.py`, then regenerate `web/openapi.json` and commit it with the schema change.
- [ ] **Step 4: Run** the new tests, `tests/test_api_errors.py`, and the openapi-in-sync test; `ruff`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): read saved backtest runs (P5, task 7)`.

### Task 8: Web: the list of backtests

**Files:**
- Modify: `web/src/api/schema.d.ts` (`npm run types` is too heavy here: generate it where Node and memory allow, or let CI's web job fail on a stale file and fix from its diff; say which in the PR), `web/src/api/types.ts`, `web/src/api/hooks.ts`, `web/src/routes.tsx`, the sidebar component under `web/src/components/layout/` (add "Backtests" after "Watchlist"), `docs/ARCHITECTURE.md`, `CHANGELOG.md`
- Create: `web/src/pages/Backtests.tsx`, `web/src/pages/Backtests.test.tsx`

**Interfaces:**
- Consumes: the task 7 routes and `schema.d.ts` types.
- Produces: `useBacktests()` and `useBacktest(id)` hooks (TanStack Query, same error handling as `useMeta`), route `/backtests` (lazy page), a card or row per run: strategy name, period, trades, win rate, total return, max drawdown, a "survivorship-biased" note, and a link to `/backtests/:id`; an empty state that says the command to run (`python -m src.backtest.cli run <strategy>`); loading and error states like the Scans page.

- [ ] **Step 1: Write the failing tests** (`Backtests.test.tsx`, with the existing fetch-mock helpers and `sampleCatalog`-style fixtures): `lists runs newest first with their numbers`; `shows the empty state with the command`; `shows an error message when the API fails`; `has no horizontal scroll classes on the card at phone width` (follow how `ScanCard.test.tsx` checks layout); an a11y check through `a11y.test.tsx`'s pattern.
- [ ] **Step 2: Run** `npx vitest run src/pages/Backtests.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement** the hooks, the page and the route; add the sidebar link and keep the existing nav tests green.
- [ ] **Step 4: Run** that test file, `src/App.test.tsx`, `src/a11y.test.tsx` one at a time, then `npx tsc -b` and eslint on the changed files. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): list saved backtests (P5, task 8)`.

### Task 9: Web: one backtest (summary, equity curve, trades)

**Files:**
- Create: `web/src/pages/Backtest.tsx`, `web/src/pages/Backtest.test.tsx`, `web/src/components/backtest/EquityChart.tsx`, `web/src/components/backtest/TradesTable.tsx`, plus a test file for each
- Modify: `web/src/routes.tsx`, `web/src/api/hooks.ts` (`useBacktestTrades`, `useBacktestEquity`), `web/src/api/types.ts`, `docs/ARCHITECTURE.md`, `CHANGELOG.md`

**Interfaces:**
- Consumes: task 7 routes, the Lightweight Charts wrapper pattern in `web/src/components/stock/PriceChart.tsx`, `StockDrawer`, `formatCrore`-style helpers in `web/src/format/`.
- Produces: route `/backtests/:id`: a header (strategy, period, capital, series, data date, a visible "survivorship-biased" notice), summary tiles (trades, win rate, net profit, costs, dividends, price return and total return shown as two numbers, max drawdown, average R), the equity line, and a paged trades table (sort by any column, series filter, 50 per page) where a symbol opens the existing stock drawer. On a phone the table becomes cards like `ResultsCards`. A collapsible "How this was run" panel lists the recorded cost rates, the strategy JSON and the skipped counts.

- [ ] **Step 1: Write the failing tests:** tiles show both returns and the dividends; the notice is always visible; the chart is given the equity points (mock the chart library as the `PriceChart` tests do); sorting and the series filter call the API with the right query; paging; clicking a symbol opens the drawer; an unknown id shows "Backtest not found"; the cost-rates panel lists every recorded rate; phone layout uses cards.
- [ ] **Step 2: Run** `npx vitest run src/pages/Backtest.test.tsx` and the component tests. Expected: FAIL.
- [ ] **Step 3: Implement** the page and the two components.
- [ ] **Step 4: Run** each test file alone, then `npx tsc -b`, eslint on changed files, and `node scripts/checkBundle.mjs` only if a build exists (CI runs it; note "not run here" otherwise). Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): one backtest with equity curve and trades (P5, task 9)`.

### Task 10: Documents and the owner's runbook

**Files:**
- Modify: `docs/DECISIONS.md` (decision 41: backtest design, the eight rulings above), `docs/ENGINE_REFERENCE.md` (new "Backtests" section: the fill, stop, gap, time-exit and dividend rules in plain words, the two-stage design, the files), `docs/ARCHITECTURE.md` (`src/backtest/` row, API rows, web pages), `docs/ROADMAP.md` (P5 built, P6 to P8 unchanged; refresh "Last updated" and the stale status table: P4 deployed, RS Rating in the picker, history table if its PR is merged), `docs/DATA_REFERENCE.md` (`backtest_prices.parquet` and `data/backtests/`), `deploy/README.md` (how to run a backtest on the server: command, time window, where results are), `CHANGELOG.md`
- Test: `tests/test_docs_in_sync.py` (existing)

- [ ] **Step 1:** Write each document change; link the real numbers from the Task 2 and Task 6 measurements, or write "not yet measured" where they are missing.
- [ ] **Step 2: Run** the docs-in-sync tests and `ruff`. Expected: PASS.
- [ ] **Step 3: Commit** `docs: P5 backtester design, runbook and roadmap (P5, task 10)`.

## After the tasks (owner steps; the engineer reports the results, does not run them without being asked)

1. After the Task 2 PR is merged and deployed: `python run_pipeline.py --backtest-prices` (once; repeat after big corporate-action fixes). Outside 17:55 to 19:00 UTC.
2. After Task 6 is deployed: `python -m src.backtest.cli run <strategy>` for each library strategy; read the run in the web app after Tasks 7 to 9 are deployed.
3. Decide whether the first real run's numbers look believable before anyone relies on them (see "Not verified" in each PR).
