# History table: which stocks a scan matched on each of the last days

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On the scanner page, a "History" view shows a stock-by-day grid for the rule set being edited: a row per stock, a column per trading day, a mark where the stock matched, with the match count per day on top.

**Architecture:** The API computes it on demand, never stores it: a new `POST /api/history` takes a condition and a number of days, runs the existing match-history pass (`src/history/matches.py`, one `scan()` with `since` and `keep`, 11 to 13 s on a synthetic table of real size) behind the same one-at-a-time lock, time limit and small result memory as `POST /api/scan`, and returns the grid as plain data. The web app posts the current rules, so an edited or unsaved scan works (saved scans live in the browser; the server cannot precompute them). Nothing is written to disk and the nightly job is unchanged (decision 19).

**Tech Stack:** Python 3.11 to 3.14, pandas 3.0.6, pyarrow 25.0.1 (pinned, nothing new), FastAPI, React 19 + Vite + TanStack Query, pytest, vitest, ruff 0.17.3.

**Spec:** none exists. The binding texts are ROADMAP P4 ("history backend") and [decision 39](../../DECISIONS.md#39-p4-records-and-history-in-files-rs-rating-as-a-field-chartink-waits-for-the-owner) (match history is computed by one scan pass; the API may read but not write), and the owner's answers of 17 Dec 2026: the data comes on demand from the API, and the layout is a stock-by-day grid.

## Global Constraints

- No look-ahead: the history reuses `scan()`, which evaluates each stock from its own rows only; this plan adds no new shifting or rolling calculation. Seed every random process (none here).
- Readers stay read-only: `api/` imports nothing from `src.db`, `src.ingestion`, `src.etl` and writes no file (`tests/test_import_cycle.py`, `tests/test_api_*`). `api/` may import `src.history.matches` only if that module stays free of those imports and of `subprocess` (run records call `git`; the API must not).
- Memory (1 GB server, `nse-api` MemoryHigh 400M / MemoryMax 650M, about 200 MB at rest): one history at a time, shared with the scan lock; only `symbol` and `date` of a match are kept; the answer is capped (below). Measure on the server before calling it safe. Heavy commands one at a time, `free -m` first, none between 17:55 and 19:00 UTC (nightly 18:29 UTC), none started after 17:30 UTC. `npm install`, builds and full lint do not fit here: `vitest` per file, `tsc -b`, eslint on changed files.
- Tunables live in `config/settings.py` and are read as `settings.X` when a function runs; each new setting needs a test (`tests/test_tunables.py`).
- No `.github/workflows/` change (call it out if one becomes necessary). Pin nothing new.
- Conventional Commits, one branch and PR per task (`feat/history-<name>`), PR sections Summary / Changes / Commands / Verification / Not verified (+ "Rulings I made"), a CHANGELOG `Unreleased` line per PR. Never merge a PR.

## Rulings (made while planning)

1. **On demand, not stored (the owner's answer).** Cost if wrong: every open of the grid costs 10 to 20 s of server time instead of a file read; a result memory (same cache token, same rules, same number of days) makes a repeat instant.
2. **Grid layout (the owner's answer):** rows are stocks, columns are days, oldest on the left, newest on the right; a stock row appears if it matched on at least one of the days; rows are ordered by days matched (most first), then symbol; the header shows each day's date and match count. A row for a stock that is no longer in the cache is not possible (the scan only sees cached stocks).
3. **Defaults and caps:** `API_HISTORY_GRID_DAYS_DEFAULT = 20`, `API_HISTORY_GRID_DAYS_MAX = 120` (the CLI allows 250; 250 columns do not read on a screen and cost more memory), `API_HISTORY_GRID_ROWS_MAX = 500` rows. When more stocks matched, the response says `total_stocks` and `truncated: true` and the page says so. The web app offers 10, 20 and 60 days. Cost if wrong: a loose rule shows only its 500 most persistent stocks.
4. **Series follow the page's series buttons, sent with the request.** `POST /api/scan` returns every series and the page filters its rows in the browser (`filterRows` in `web/src/model/universe.ts`). For the grid that would distort the 500-row cap and the day counts, so the request carries `series` (a list of codes, or `null` for all) and the server filters before it counts and cuts. The minimum market cap box is **not** applied to the grid (it would need a market cap per match); the page says so. Cost if wrong: a grid that shows small caps the table hides.
5. **The grid is for the rules being edited**, so it needs no saved id and no server state; a switched-off rule behaves as in a scan (`active_condition`).

## Review Focus

- A condition with every rule switched off must be refused like a scan (422), not return an empty grid.
- A rule that matches nothing on any day gives an empty grid with the day headers and zero counts, not an error.
- A rule that matches thousands of stocks must return at most `API_HISTORY_GRID_ROWS_MAX` rows and say it was cut; the count per day stays the true count, not the count of the kept rows.
- A second history or scan arriving while one runs gets 429 with `Retry-After`; two never run at once.
- `days` of 0, negative, above the cap, or not a number is 422; a history longer than the cache holds is shortened (the response's `days` list is the truth) and the page shows the days it got.
- A rule using `rs_rating` works (the scan path attaches it) and says "RS Rating is not built yet" when the file is missing.
- The grid must be usable on a phone: the symbol column stays visible while the days scroll sideways, and every cell has a text label for a screen reader (the mark alone is not enough).

---

### Task 1: The grid as plain data (Python, no API yet)

**Files:**
- Modify: `src/history/matches.py`, `config/settings.py` (`API_HISTORY_GRID_DAYS_DEFAULT = 20`, `API_HISTORY_GRID_DAYS_MAX = 120`, `API_HISTORY_GRID_ROWS_MAX = 500`), `CHANGELOG.md`
- Test: `tests/test_history_matches.py` (extend), `tests/test_tunables.py`

**Interfaces:**
- Consumes: `scan()` (`src/conditions/scan.py`), `trading_dates()` and `compute_history()` as they are today.
- Produces: `history_matches(condition: Node, *, days: int, series: Sequence[str] | None = None, time_limit_seconds: float | None = None, maximum: int | None = None) -> tuple[pd.DataFrame, list[date], ScanResult]` (the scan pass without a run record: `matches` with `date`, `symbol`, `series`, already limited to `series` when given; the trading dates covered; the raw `ScanResult` for its counts); `compute_history` is rewritten on top of it and behaves exactly as before (all 17 tests in `tests/test_history_matches.py` stay green, unchanged); `history_grid(matches: pd.DataFrame, dates: list[date], *, max_rows: int) -> dict` returning `{"days": [iso date, ...], "counts": [int per day], "rows": [{"symbol": str, "series": str, "days_hit": [index into days, ...]}], "total_stocks": int, "truncated": bool}`.

- [ ] **Step 1: Read first.** `history_matches` must keep `series` next to `symbol` and `date` in `scan(..., keep=[...])`; check that `keep` accepts it and that the match rows carry it. Series codes are checked by the caller against `settings` (the API's `/api/meta` already lists them; reuse that list, do not hardcode).
- [ ] **Step 2: Write the failing tests:** `test_history_matches_has_no_run_record_and_no_git_call` (patch `subprocess.run` to raise; the call still works); `test_compute_history_is_unchanged` (an existing test already covers the values; add one that the result's `run` is still a `RunRecord`); `test_history_grid_orders_rows_by_days_hit_then_symbol`; `test_history_grid_counts_are_true_counts_when_rows_are_cut` (3 stocks, `max_rows=2`: `counts` count all three, `rows` has two, `truncated` is true, `total_stocks` is 3); `test_history_matches_limits_to_the_given_series` (two series in the table: only the asked one comes back, and `None` keeps both); `test_history_grid_without_matches_keeps_the_day_headers`; `test_history_grid_days_hit_indexes_point_into_days`; `test_the_last_column_equals_a_one_day_scan` (on the seeded cache helpers: the symbols hit on the last day equal `scan(c, on_day=last).rows["symbol"]`).
- [ ] **Step 3: Run** `pytest tests/test_history_matches.py --no-cov -q`. Expected: the new tests FAIL (names not defined), the old ones pass.
- [ ] **Step 4: Implement** `history_matches` (move the body of `compute_history` that scans and filters, keep `series` in `keep`) and `history_grid` (a groupby on symbol, vectorised); add the three settings.
- [ ] **Step 5: Run** the whole file and `tests/test_tunables.py`, then `ruff check .` and `ruff format --check .`. Expected: PASS.
- [ ] **Step 6: Commit** `feat(history): the match history as a grid, without a run record (history table, task 1)`.

### Task 2: `POST /api/history`

**Files:**
- Modify: `api/scanning.py` (a `run_history` beside `run_scan`, sharing the lock, the time limit and the result memory), `api/schemas.py`, `api/main.py`, `web/openapi.json` (`python -m scripts.dump_openapi`), `docs/ARCHITECTURE.md`, `CHANGELOG.md`
- Create: `api/routes/history.py`
- Test: `tests/test_api_history.py`; extend `tests/test_api_errors.py`

**Interfaces:**
- Consumes: `history_matches`, `history_grid` (Task 1), `ScanBusyError`, `ScanTimeLimitError`, `condition_size_message`, `parse_condition`, `active_condition`, `settings.SCAN_TIME_LIMIT_SECONDS`.
- Produces: `HistoryRequest(condition: dict, days: int | None = None, series: list[str] | None = None)` and `HistoryResponse(data_date: str, days: list[str], counts: list[int], rows: list[HistoryRow], total_stocks: int, truncated: bool, stocks_scanned: int, seconds: float)` with `HistoryRow(symbol: str, series: str, days_hit: list[int])`; `api.scanning.run_history(condition: Node, days: int) -> dict`; `POST /api/history`: 200 the response; 408 time limit; 422 bad tree, all rules off, too many parts, an unknown series code, an empty `series` list, or `days` outside `1..API_HISTORY_GRID_DAYS_MAX` (`days` missing means `API_HISTORY_GRID_DAYS_DEFAULT`); 429 busy (with `Retry-After` = `API_BUSY_RETRY_SECONDS`); 503 no cache.

- [ ] **Step 1: Write the failing tests** (the `client` fixture and cache helpers of `tests/test_api_conditions.py`): `test_history_returns_the_grid_for_the_last_days`; `test_history_default_days_and_the_cap` (missing `days`, `0`, `-1`, `121`, `"x"`: 200 / 422 / 422 / 422 / 422); `test_history_with_every_rule_off_is_422`; `test_history_without_a_cache_is_503`; `test_history_busy_while_a_scan_runs_is_429_with_retry_after` (hold the lock as `tests/test_api_scan*.py` does); `test_history_over_the_time_limit_is_408`; `test_a_repeat_is_answered_from_memory` (patch `history_matches` to count calls: one call for two identical requests, and a changed cache token forces a second); `test_history_rows_are_capped_and_counts_stay_true` (set `API_HISTORY_GRID_ROWS_MAX` low through `monkeypatch`); `test_history_condition_size_cap_is_422`; `test_history_series_filter_changes_counts_and_rows` and `test_unknown_or_empty_series_is_422`; `test_the_api_still_imports_nothing_forbidden` (the existing boundary test must pass with `api/routes/history.py` added); `test_openapi_error_codes_match` (`tests/test_api_errors.py`).
- [ ] **Step 2: Run** `pytest tests/test_api_history.py --no-cov -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the route and `run_history`: take the existing scan lock without waiting (busy is an error, as for a scan), wrap the pass in `scan_time_limit`, remember the answer under `("history", condition_key(condition), days, tuple(sorted(series or [])), cache_token)` in the same bounded `OrderedDict` (the memory limit `SCAN_CACHE_ENTRIES` still applies), drop every DataFrame before returning plain data. Regenerate `web/openapi.json`.
- [ ] **Step 4: Run** the new tests, `tests/test_api_errors.py`, the openapi-in-sync test and `ruff`. Expected: PASS.
- [ ] **Step 5: Measure on the server** (one command at a time, `free -m` first, outside 17:55 to 19:00 UTC): through the loopback address `127.0.0.1:8000` send the history of a tight rule (RS Rating at least 99) and of a loose one (Close greater than 0) with 20 and with 120 days; for each note seconds and `systemctl show nse-api -p MemoryPeak` before and after. Put the table in the PR. If any peak is above 450 MB or any run above 60 s, stop and report: lower `API_HISTORY_GRID_DAYS_MAX` first, then the row cap.
- [ ] **Step 6: Commit** `feat(api): POST /api/history, the match grid on demand (history table, task 2)`.

### Task 3: The data hook for the web app

**Files:**
- Create: `web/src/api/useHistory.ts`, `web/src/api/useHistory.test.tsx`
- Modify: `web/src/api/schema.d.ts` (generate from `web/openapi.json`; `npm run types` may not fit here: generate it where memory allows, or take CI's diff and say which in the PR), `web/src/api/types.ts` (`HistoryResponse`, `HistoryRow`), `CHANGELOG.md`

**Interfaces:**
- Consumes: `POST /api/history` (Task 2), `apiPost` (`web/src/api/client.ts`), the retry rules and messages of `web/src/api/useScan.ts` (429 waits `Retry-After`, at most `MAX_ATTEMPTS` posts, cancel, elapsed seconds).
- Produces: `useHistory(): { run(condition: Node, days: number): void; cancel(): void; state: HistoryState }` with `HistoryState = { phase: 'idle' | 'running' | 'waiting' | 'done' | 'error'; elapsedSeconds: number; attempt: number; result?: HistoryResponse; error?: ApiError }`; the last good `result` is kept while a new run goes on, as `useScan` does. If copying the retry loop would duplicate more than a few lines, extract the shared part of `useScan` into one helper in a first commit and keep the `useScan` tests unchanged.

- [ ] **Step 1: Write the failing tests** (same style as `useScan.test.tsx`): `posts the condition and the day count`; `keeps the last result while a new run is going`; `429 waits Retry-After and retries, then stops after the last attempt`; `cancel aborts the request`; `a 408 shows the time-limit message`; `a network failure shows the network message`.
- [ ] **Step 2: Run** `npx vitest run src/api/useHistory.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement** the hook.
- [ ] **Step 4: Run** that file and `src/api/useScan.test.tsx` (still green), `npx tsc -b`, eslint on the changed files. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): the history data hook (history table, task 3)`.

### Task 4: The grid and the History view

**Files:**
- Create: `web/src/components/results/HistoryGrid.tsx`, `web/src/components/results/HistoryGrid.test.tsx`
- Modify: `web/src/pages/Screener.tsx` (a "Matches | History" switch under the run bar; the History view has the days choice 10, 20, 60 and a "Show history" button that posts the same rules, the selected series and the chosen days; it does not run on its own; a short note says the minimum market cap box is not applied), `web/src/pages/Screener.test.tsx`, `docs/ARCHITECTURE.md`, `CHANGELOG.md`

**Interfaces:**
- Consumes: `useHistory` (Task 3), `StockDrawer` (a symbol opens it, as in `ResultsTable`), the series buttons' state and the `active_condition` rules already held by `Screener.tsx`.
- Produces: `HistoryGrid({ data: HistoryResponse; onOpen(symbol: string): void })`: a table with a sticky first column (symbol, series), one narrow column per day (header: short date and the day's count), a filled cell with the text "matched" visible to screen readers where `days_hit` has the day (an empty cell is empty), a note "Showing 500 of 1,204 stocks" when `truncated`, an empty state "No stock matched on these days" with the day headers kept, and sideways scrolling inside the table only (the page does not scroll sideways).

- [ ] **Step 1: Write the failing tests:** `HistoryGrid.test.tsx`: renders a row per stock and a header per day with its count; a hit cell is labelled for a screen reader as `SYMBOL matched on <date>` and a miss is not; the truncated note shows the real totals; the empty state keeps the headers; clicking a symbol calls `onOpen`; the table has its own scroll container and the symbol column is sticky (class check, as `ResultsTable.test.tsx` does); `Screener.test.tsx`: switching to History does not post anything until "Show history" is pressed; pressing it posts the current rules, the selected series and the chosen days; the market-cap note is shown; the days choice offers 10, 20 and 60; a 429 shows the waiting message; an error shows the API's message; going back to Matches keeps the earlier scan result.
- [ ] **Step 2: Run** `npx vitest run src/components/results/HistoryGrid.test.tsx` then `src/pages/Screener.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement** the component and the switch. Reuse the existing table and chip styles; add no dependency.
- [ ] **Step 4: Run** both test files, `src/a11y.test.tsx`, `npx tsc -b`, eslint on the changed files, one at a time. Expected: PASS. Playwright cannot run here: note "e2e not run here" and let CI run it.
- [ ] **Step 5: Commit** `feat(web): the history grid on the scanner page (history table, task 4)`.

### Task 5: Documents

**Files:**
- Modify: `docs/DECISIONS.md` (decision 40: the history is computed on demand by the API, never stored; the caps; why the CLI keeps its 250-day limit), `docs/ENGINE_REFERENCE.md` (the History view in plain words), `docs/ARCHITECTURE.md`, `docs/ROADMAP.md` (the history table done; P4's "history backend" now has its view), `README.md` (nothing to add unless a command changed), `CHANGELOG.md`

- [ ] **Step 1:** Write the changes; use the Task 2 server measurements, or write "not yet measured" where they are missing.
- [ ] **Step 2: Run** `tests/test_docs_in_sync.py` and `ruff`. Expected: PASS.
- [ ] **Step 3: Commit** `docs: the history table, decision 40 (history table, task 5)`.

## After the tasks (owner steps)

1. Deploy as for any API change: pull the code on the server, restart `nse-api` (about 3 s of downtime), install the web build from the merge commit's CI run.
2. Open a scan, press **History**, and compare the last column with the Matches table: they must agree.
3. Watch `MemoryPeak` of `nse-api` the first day (`systemctl show nse-api -p MemoryPeak`).
