# Backend for the new frontend (engine switches + FastAPI): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the condition engine group names, on/off switches, notes and per-rule pass counts.
Expose the scanner through a read-only FastAPI JSON API that the new React frontend will call.

**Architecture:**
- **Engine:** the condition tree gets optional fields. `active_condition()` removes switched-off parts before any evaluation, so scans, explain and backtests agree. `scan()` can also count, per series, how many stocks pass each rule and group on the scanned day.
- **API:** a new top-level `api/` package (FastAPI) wraps the existing engine. It keeps one scan at a time, the 120 s limit and a result cache keyed by the cache file. It never imports `src.db`, `src.ingestion` or `src.etl`.

**Tech Stack:**
- Python 3.11–3.14, pydantic 2.14.3 (existing), pandas and pyarrow (existing).
- New: `fastapi==0.166.0`, `uvicorn==0.56.0`, and `httpx==0.29.0` (dev, for `TestClient`).

**Spec:** [docs/superpowers/specs/2026-12-09-frontend-design.md](../specs/2026-12-09-frontend-design.md)

**This is plan 1 of 3.** Plan 2 covers the web app: scaffold, dashboard, screener, rule builder,
drawer and watchlist (spec §9 steps 4–6). Plan 3 covers deploy and removing Streamlit (§9 steps 7–8).
Both are written once this plan's API shapes have shipped. Plan 3 also deletes the Streamlit tests (`tests/test_ui_pages.py`, `tests/test_ui_data.py`, `tests/test_ui_memory_perf.py`) and converts `tests/test_ui_read_only.py`.

**PRs (CLAUDE.md: one task = one branch = one PR):**

| PR | Branch | Tasks |
|---|---|---|
| A | `docs/frontend-design` | 1 |
| B | `feat/condition-switches` | 2–5 |
| C | `feat/api` | 6–10 |

Each PR starts from an up-to-date `main` after the previous one is merged by the maintainer.
Agents never merge.

## Global Constraints

- **Read-only:** code in `api/` may not import `src.db`, `src.ingestion` or `src.etl` (decision 19). The test in `tests/test_ui_read_only.py` is extended to cover `api/`.
- **One scan at a time:** a second scan while one runs gets HTTP 429 at once. It is never queued (decision 27, 1 GB RAM).
- **Time limit:** a scan stops after `settings.SCAN_TIME_LIMIT_SECONDS` (120 s, never below `SCAN_TIME_LIMIT_MIN_SECONDS` = 60). A stopped scan is never cached.
- **Memory:** never load the whole cache. Scans stream through `cache_reader.iter_stock_batches`. The API runs under the server's 1 GB limits (decision 32): a scan peaks near 230 MB for the whole process, and systemd slows the service above 400 MB.
- **Opening the page reads no Parquet from the indicator cache** (decision 30). `/api/health`, `/api/meta`, `/api/scans`, `/api/conditions/check` and `/api/catalog` never open it. `read_snapshot()` is not used: its date filter reads every row group, because each group holds whole stocks over all dates. `/api/catalog` may read only the small benchmarks file.
- **The nightly job runs alongside the API** (decision 32) and swaps the cache file atomically (`tmp_file.replace(cache_path)` in `src/db/data_service.py`). The result cache key is `(mtime of the cache file, sha256 of its meta file)`, the same token as `ui.data.get_cache_invalidation_token`.
- **Tunables:** every new number lives in `config/settings.py` and is read as `settings.X` when the code runs.
- **Old files keep working:** a tree with no new fields must give the same `condition_to_dict()` output and the same scan results as before. New fields default to `None`, so `exclude_none` dumps stay byte-identical.
- **Switched off** means `enabled: false`. `None` or a missing field means on.
- **Dependencies:** pinned exactly in `requirements.txt` (runtime) and `requirements-dev.txt` (httpx), with the reason given in the PR.
- **Every PR:**
  - `MYSQL_HOST=127.0.0.1 MYSQL_PORT=1 pytest -q` passes with coverage ≥ 70%.
  - `ruff check . && ruff format --check .` passes.
  - A line is added under `Unreleased` in `CHANGELOG.md`.
  - The PR description has the sections Summary, Changes, Commands, Verification and Not verified.
- **Paths:** a "path" names a true/false part by the child indexes from the root group in the **original** tree, switched-off parts included, joined by `.`. The root is `""`, its second child is `"1"`, and that child's first child is `"1.0"`. The frontend relies on this exact format.

## Review Focus

1. **Every rule switched off** must give a plain 422 message ("Every rule is switched off"). It must never mean "all stocks match", and never cause a 500. Tests: Task 3 (engine) and Task 7 (API).
2. **A second scan while one runs** must get 429 with a retry hint and must not wait in line. Test: Task 7.
3. **Old library strategy files** must load, dump and scan exactly as before. Test: Task 2 round-trips every file in `strategies/library/`.
4. **Missing cache** (a fresh server) must make `/api/scan` and `/api/stocks` return 503 "No data yet", not crash, while `/api/health` and `/api/meta` still answer from the meta file. Opening the page must read no Parquet at all. Tests: Tasks 6, 7 and 9.
5. **A lowercase or unknown symbol** in `/api/stocks/{symbol}`: lowercase is upper-cased, and an unknown symbol gets 404 "Unknown symbol". Test: Task 9.

---

### Task 1: Docs PR: record the decision and commit the design (PR A)

**Files:**
- Modify: `docs/DECISIONS.md` (decision 26 and the index row on line 36)
- Modify: `docs/ROADMAP.md` (row N-3, row P11 marked as folded into N-3, and the "Last updated" date)
- Modify: `CHANGELOG.md`
- Add: `docs/superpowers/specs/2026-12-09-frontend-design.md` and this plan (both already written)

- [ ] **Step 1:** `git switch main && git pull && git switch -c docs/frontend-design`
- [ ] **Step 2:** Rename decision 26 to "React + Vite static build over a FastAPI JSON API", with date 2026-12-09.
  - Decision: the same as before, with "Next.js (TypeScript)" replaced by "React + Vite (TypeScript)".
  - Consequences: add "Considered: Next.js static export (its server features are off in static export; chosen first for marketability, dropped 2026-12-09)".
  - Link the spec.
- [ ] **Step 2b:** Fix one sentence in decision 27: its Consequences still say "the web app stops during the nightly job". Decision 32 (9 Dec 2026) removed that rule: the page and the nightly job run together under memory limits. Make it say so, with a link to decision 32. This is a tiny fix in a file the PR already touches, so it goes in as its own commit.
- [ ] **Step 3:** In ROADMAP, change N-3 to "FastAPI JSON API, React + Vite frontend with rule builder (P11 folded in), public tunnel; then remove Streamlit", linking the spec. Mark the P11 row "folded into N-3".
- [ ] **Step 4:** Add a CHANGELOG line: `docs: frontend design (React + Vite over FastAPI) and backend plan`.
- [ ] **Step 5:** Commit (`docs: record React + Vite decision and frontend design`), push and open the PR. Stop there: never merge.

---

### Task 2: Optional fields on groups and rules (PR B)

**Files:**
- Modify: `src/conditions/nodes.py` (`CompareNode`, `GroupNode`)
- Test: `tests/test_condition_switches.py` (new)

**Interfaces:**
- Produces:
  - `CompareNode.enabled: bool | None = None` and `CompareNode.note: str | None = None`
  - `GroupNode.enabled: bool | None = None`, `GroupNode.note: str | None = None` and `GroupNode.label: str | None = None`
  - `note` and `label` limits: `max_length=settings.CONDITION_TEXT_MAX` (new setting, `200`)

- [ ] **Step 1:** `git switch main && git pull && git switch -c feat/condition-switches`
- [ ] **Step 2: Write the failing tests**

```python
def test_new_fields_parse_and_round_trip():
    tree = {
        "type": "group",
        "mode": "all",
        "label": "Trend",
        "note": "core",
        "children": [
            {
                "type": "compare",
                "op": ">",
                "enabled": False,
                "note": "x",
                "left": {"type": "field", "name": "close"},
                "right": {"type": "number", "value": 1},
            }
        ],
    }
    assert condition_to_dict(parse_condition(tree)) == tree


def test_library_files_dump_unchanged():
    for path in Path("strategies/library").glob("*.json"):
        raw = json.loads(path.read_text())["entry"]["condition"]
        assert condition_to_dict(parse_condition(raw)) == raw  # new None fields never appear


def test_label_too_long_is_rejected():
    with pytest.raises(ConditionError):
        parse_condition({"type": "group", "mode": "all", "label": "x" * 201, "children": [...]})
```

(`...` is any one valid compare. Number parts still reject `enabled`, because `extra="forbid"` is unchanged.)
- [ ] **Step 3:** Run `pytest tests/test_condition_switches.py --no-cov -v`. Expected: FAIL (extra fields are forbidden).
- [ ] **Step 4:** Add the fields and the `CONDITION_TEXT_MAX = 200` setting, with a comment, in `config/settings.py`. Add a test for the setting in `tests/test_tunables.py`, following the file's existing pattern.
- [ ] **Step 5:** Run the tests. Expected: PASS. Run the full suite. Expected: PASS.
- [ ] **Step 6:** Commit: `feat(conditions): optional label, note and on/off fields on rules and groups`

---

### Task 3: Switched-off parts are skipped everywhere

**Files:**
- Create: `src/conditions/active.py`
- Modify: `src/conditions/evaluate.py:96-110` (`evaluate`)
- Modify: `src/conditions/scan.py` (`rows_needed_for` callers in `scan()`)
- Modify: `src/conditions/__init__.py` (export)
- Test: `tests/test_condition_switches.py`

**Interfaces:**
- Produces:
  - `active_condition(node: Node) -> Node`: returns a tree without switched-off group children, and without groups left empty by that.
    - Raises `ConditionError("Every rule is switched off")` when nothing is left.
    - Raises `ConditionError("Only a rule inside a group can be switched off")` for `enabled=False` outside a group child position (for example the root of a window's source). A root with `enabled=False` counts as "Every rule is switched off".
    - A pruned `any_2` group with fewer than 2 children left raises the `GroupNode` validator's message, wrapped in `ConditionError` with the group's path in front: `"Group 1: …"`.
  - `is_on(node: Node) -> bool`: returns `getattr(node, "enabled", None) is not False`.

- [ ] **Step 1: Write the failing tests**
  - `test_disabled_child_is_ignored_by_evaluate`: a group of `close > 0` (on) and `close < 0` (off) is true on every row of a small fake table. Without the switch it is false everywhere.
  - `test_disabled_group_is_ignored`: a nested group that is off and would be false does not change the answer.
  - `test_every_rule_off_raises`: `pytest.raises(ConditionError, match="Every rule is switched off")`.
  - `test_any_2_with_one_left_raises`: the message contains "at least 2".
  - `test_strategy_signals_skip_disabled`: `src.strategies.signals` on a spec whose disabled rule would block every signal still gives signals. Use the existing fixtures in `tests/test_strategy_signals.py`.
  - `test_rows_needed_ignores_disabled`: a disabled `sma(200)` rule next to an enabled `close > 0` gives `rows_needed_for([active_condition(tree)]) == 1`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `active.py`.
  - Rebuild each group with `GroupNode.model_validate({...})` from the kept children, carrying over `mode`, `label` and `note`.
  - Catch `ValidationError` and re-raise it as `ConditionError` with the path.
  - At the top of `evaluate()`, call `node = active_condition(node)` after the kind check.
  - In `scan()`, compute `active = active_condition(condition)` once. Pass it to `rows_needed_for` and use it for evaluation.
- [ ] **Step 4:** Run the tests and the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(conditions): skip switched-off rules and groups in every evaluation`

---

### Task 4: Pass counts per rule, group and series, and stocks per series

**Files:**
- Modify: `src/conditions/scan.py` (`ScanResult`, `scan`)
- Create: `src/conditions/paths.py`
- Modify: `src/conditions/describe.py` (labels and switched-off parts)
- Test: `tests/test_scan.py`, `tests/test_condition_switches.py`

**Interfaces:**
- Produces:
  - `true_false_paths(node: Node) -> list[tuple[str, Node]]`, in `paths.py`: the root and every group child at any depth, as `(path, part)`, depth first, switched-off parts **included**. Compares inside windows are not group children, so they are not listed.
  - `scan(..., with_counts: bool = False)`: when true and `on_day` is set it fills two fields. `ScanResult.part_counts: dict[str, dict[str, int]]` maps each path of an **on** part to `{series: stocks passing on on_day}`; switched-off parts are absent. `ScanResult.series_stocks: dict[str, int]` is the number of stocks of each series that have a row on `on_day`. Both default to `{}`.
    - Counts come from `evaluate(active_condition(part), batch, benchmarks, memo)` restricted to `batch["date"] == on_day`, then `groupby("series")`, summed over batches.
    - A part counts only on its own. Its parent groups are not applied, matching the reference page's debug count.
  - `describe(GroupNode)`: returns `f"{label}: {words}"` when the group has a label.
  - `describe_line(part: Node) -> str`: `describe(part)` with ` (off)` added when `not is_on(part)`.

- [ ] **Step 1: Write the failing tests** (fake cache via `tests/cache_helpers.write_cache`)
  - `test_true_false_paths_order`: for root `group[compare A, group[compare B (off), compare C]]`, the paths are `["", "0", "1", "1.0", "1.1"]`.
  - `test_part_counts_by_series`: with fake EQ stocks (2 pass) and SM stocks (0 pass) on the day, `result.part_counts["0"] == {"EQ": 2, "SM": 0}`. Every series present on the day appears, including those with 0.
  - `test_series_stocks`: with `with_counts=True` on the same fake cache, `result.series_stocks == {"EQ": 4, "SM": 3}` (every stock that has a row on `on_day`, matching or not). Without the flag it is `{}`.
  - `test_part_counts_skip_disabled`: the off path `"1.0"` is not in `part_counts`.
  - `test_part_counts_off_by_default`: `scan(...).part_counts == {}`.
  - `test_counts_cost_no_extra_batches`: patch `iter_stock_batches` with a counter; it is called once with or without `with_counts`.
  - `test_describe_label_and_off`: `describe_line` gives `"Trend: all of 2 parts"` and `"close > 1 (off)"`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement. Share one `memo` per batch between the condition, the value columns and the counted parts, so their number parts are computed once.
- [ ] **Step 4:** Run the tests and the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(scan): count stocks passing each rule and group, per series`

---

### Task 5: Explain by path; docs and library labels

**Files:**
- Modify: `src/conditions/scan.py` (add `explain_tree`; keep `explain` for Streamlit until plan 3)
- Modify: `strategies/library/*.json` (add `label` to groups only; no other changes)
- Modify: `docs/ENGINE_REFERENCE.md`, `CHANGELOG.md`
- Test: `tests/test_scan.py`

**Interfaces:**
- Produces: `explain_tree(condition: Node, history: pd.DataFrame, benchmarks: pd.DataFrame | None = None) -> list[dict[str, Any]]`.
  - One dict per `true_false_paths` entry: `{"path": str, "text": describe_line(part), "on": bool, "passed": bool | None, "left": float | None, "right": float | None}`.
  - `passed` is `None` for parts that are off.
  - `left` and `right` are set only for compares, from the last row.

- [ ] **Step 1:** Write `test_explain_tree_paths_and_values`. On a one-stock fake history, it asserts the list of paths, the `passed` values and `left`/`right` for one compare, and `passed is None` for an off rule.
- [ ] **Step 2:** Run the test. Expected: FAIL. Implement. Run the test. Expected: PASS.
- [ ] **Step 3:** Add a short `label` to each existing group in the three library files (for example "Trend", "Volume", "Returns"). Run `python -m src.strategies.cli validate strategies/library/<file>.json` for each. Expected: valid. A test asserts that the scan results for each library file are unchanged on the fake cache: compare `scan()` rows before and after removing the labels.
- [ ] **Step 4:** In ENGINE_REFERENCE, document `label`, `note`, `enabled`, the path format and `part_counts`. Add a CHANGELOG line. Run the full suite and ruff.
- [ ] **Step 5:** Commit, push and open PR B. Its Verification section lists the test counts. Its "Not verified" section says scan timing on the server with `with_counts` was not measured (it is measured in Task 10).

---

### Task 6: API skeleton, health and meta (PR C)

**Files:**
- Create: `api/__init__.py`, `api/main.py`, `api/deps.py`, `api/schemas.py`, `api/routes/__init__.py`, `api/routes/meta.py`
- Modify: `requirements.txt` (`fastapi==0.166.0`, `uvicorn==0.56.0`), `requirements-dev.txt` (`httpx==0.29.0`)
- Modify: `tests/test_ui_read_only.py` (its `UI_DIR` check becomes a loop over `ui/` and `api/`), `tests/test_requirements.py` if it lists packages
- Test: `tests/test_api_meta.py`

**Interfaces:**
- Produces:
  - `api.main.create_app() -> FastAPI`, with every route under the `/api` prefix and the docs at `/api/docs` and `/api/openapi.json`.
  - Module-level `app = create_app()` for `uvicorn api.main:app`.
  - `api.deps.cache_token() -> tuple[float, str]`: the same logic as `ui.data.get_cache_invalidation_token`, moved here without Streamlit.
  - `api.deps.NoDataError`: mapped to **503** with `{"detail": "No data yet: the nightly update has not built the cache."}` by an exception handler in `create_app`.
  - `GET /api/health` returns `{"ok": true, "data_date": str | None, "stale": bool}`. `stale` is true when the data date is more than `settings.API_STALE_DAYS` (new, `4`) calendar days before today. Four days covers a weekend plus one holiday. It always returns 200.
  - `GET /api/meta` returns:

    ```
    {"data_date": str,
     "series": [{"code": str, "label": str}],
     "default_series": list[str],
     "time_limit_seconds": float,
     "value_columns_max": int}
    ```

    - Series labels come from a new `settings.SERIES_LABELS`: `{"EQ": "Equity", "BE": "Trade-to-trade (BE)", "BZ": "Trade-to-trade (BZ)", "SM": "SME", "ST": "SME (trade-for-trade)"}`.
    - No stock counts here: they would need a pass over the cache. They arrive with each scan as `series_stocks` (Task 7).
    - `data_date` comes from `cache_reader.read_data_date()`, which reads only the meta file. The answer is cached by `cache_token()`.

- [ ] **Step 1:** Create the branch from `main` (`feat/api`) after PR B is merged. Install the pins.
- [ ] **Step 2: Write the failing tests** using `fastapi.testclient.TestClient(create_app())`.
  - `test_health_ok`
  - `test_meta_lists_series_and_defaults`: on the fake cache, the five series codes with labels, `default_series == ["EQ"]`, `time_limit_seconds == 120`.
  - `test_health_and_meta_read_no_parquet`: monkeypatch `pq.ParquetFile.read_row_group`, `pq.read_table` and `ds.dataset` to raise `AssertionError` (as `tests/test_ui_pages.py` does), then call both endpoints and expect 200.
  - `test_meta_without_cache_is_503`: delete the fake cache file and its meta file; expect 503 with "No data yet". `/api/health` still returns 200 with `data_date` null.
  - `test_api_never_imports_db`: the extended read-only test passes for `api/`.
- [ ] **Step 3:** Run the tests. Expected: FAIL. Implement. Run the tests. Expected: PASS.
- [ ] **Step 4:** Commit: `feat(api): FastAPI app with health and meta`

---

### Task 7: The scan endpoint

**Files:**
- Create: `api/scanning.py`, `api/routes/scan.py`
- Modify: `api/schemas.py`
- Test: `tests/test_api_scan.py`

**Interfaces:**
- Consumes: `scan(..., with_counts=True)`, `active_condition`, `value_parts`, `condition_to_dict`, `parse_condition`.
- Produces:
  - `POST /api/scan`, with body `{"condition": <tree>}`. It returns:

    ```
    {"day": str,
     "stocks_scanned": int,
     "series_stocks": {series: int},
     "seconds": float,
     "value_columns": [str],
     "rows": [{"symbol": str, "series": str, "close": float,
               "change_1d": float | None, "market_cap_crore": float | None,
               "values": {col: float | None}}],
     "part_counts": {path: {series: int}}}
    ```

    - Rows cover **every series**; filtering is done by the frontend.
    - `change_1d` is `percent_change(length=1)`, as `_CHANGE_1D_PART` in `ui/data.py`.
    - `market_cap_crore` is `market_cap / settings.RUPEES_PER_CRORE`.
    - NaN becomes `null`.
  - `api.scanning.run_scan(condition: Node) -> dict`:
    - Takes the lock with `_SCAN_LOCK.acquire(blocking=False)`. If the lock is held, it raises `ScanBusyError`, which maps to **429** with `{"detail": "Another scan is running. Try again in a few seconds."}` and the header `Retry-After: 5`.
    - `ScanTimeLimitError` maps to **408** with its message.
    - `ConditionError` maps to **422** with `{"detail": str(exc)}`.
    - Results are cached in an LRU of `settings.SCAN_CACHE_ENTRIES` entries keyed by `(condition_key(condition), cache_token())`. A stopped scan is not stored.
    - The time limit comes from `scan_time_limit()`, moved from `ui/data.py` into `src/conditions/scan.py` (it only reads settings). `ui/data.py` imports it from there, so `tests/test_ui_data.py` keeps passing unchanged and `api/` never imports `ui/` (which would pull in Streamlit). Plan 3 deletes the `ui/` copy.
  - The scan runs in FastAPI's thread pool: the route is a plain `def`, not `async def`.

- [ ] **Step 1: Write the failing tests** (fake cache)
  - `test_scan_returns_all_series_and_counts`: the result has EQ and SM rows, `part_counts` holds `""` and `"0"`, and `series_stocks` has every series of the day.
  - `test_scan_change_and_mcap_columns`
  - `test_scan_all_rules_off_is_422`: the detail is "Every rule is switched off".
  - `test_scan_invalid_tree_is_422`: an unknown indicator.
  - `test_second_scan_while_busy_is_429`: hold `api.scanning._SCAN_LOCK` in the test and post. Expect 429 with the `Retry-After` header.
  - `test_time_limit_is_408_and_not_cached`: monkeypatch `scan` to raise `ScanTimeLimitError`, post twice, and check that `scan` was called twice.
  - `test_same_condition_cached_until_cache_changes`: post twice and check `scan` ran once. Touch the cache file, post again, and check `scan` ran twice.
  - `test_scan_without_cache_is_503`
- [ ] **Step 2:** Run the tests. Expected: FAIL. Implement. Run the tests. Expected: PASS. Run the full suite. Expected: PASS.
- [ ] **Step 3:** Commit: `feat(api): scan endpoint with one-at-a-time lock, time limit and result cache`

---

### Task 8: Library scans, catalog and condition check

**Files:**
- Create: `api/routes/conditions.py`, `api/catalog.py`
- Test: `tests/test_api_conditions.py`

**Interfaces:**
- Produces:
  - `GET /api/scans` returns `[{"id": str, "name": str, "description": str, "condition": <tree>, "lines": [{"path", "text", "on"}], "last_count": int | None}]`.
    - `id` is the file stem.
    - The scans are read from `settings.STRATEGY_LIBRARY_DIR` like `ui.data.saved_scans`. A broken file is skipped with a warning.
    - `last_count` is `None` until roadmap N-2b stores nightly results. The field exists now so the frontend can be written against it.
  - `GET /api/catalog` returns:

    ```
    {"fields": [...], "indexes": [...], "indicators": [...],
     "window_stats": [...], "functions": [...],
     "math_ops": [...], "compare_ops": [...], "group_modes": [...]}
    ```

    - `fields` comes from `FieldNode.model_fields["name"]` (the Literal).
    - `indexes` comes from `sorted(cache_reader.read_benchmarks()["index_code"].unique())`, or `[]` when the file is missing.
    - `indicators` comes from `describe_indicators()`, with `window` and `value` removed.
    - `window_stats`, `functions`, `math_ops`, `compare_ops` and `group_modes` come from the Literal types in `nodes.py`.
    - **Nothing is typed by hand.** A test asserts that every catalog entry parses inside a minimal tree.
  - `POST /api/conditions/check`, with body `{"condition": <raw JSON>}`, returns either `{"ok": true, "lines": [{"path", "text", "on"}], "errors": []}` or `{"ok": false, "lines": [], "errors": [{"path": str, "message": str}]}` with status 200. Errors are data here, not failures. It reads no market data.
    - Error paths come from pydantic's `loc`: keep only the integer indexes that directly follow `"children"`, joined by `.`. Example: `("children", 1, "children", 0, "right")` becomes `"1.0"`.
    - `ConditionError`s from `active_condition` keep their own `Group N:` prefix, with path `""`.

- [ ] **Step 1: Write the failing tests**
  - `test_scans_lists_library_with_lines`
  - `test_catalog_has_engine_indicators_only`: the names equal `INDICATOR_NAMES`.
  - `test_every_catalog_entry_is_valid`: build a compare from each field, indicator (with defaults), window stat, function and operator, and check that each parses.
  - `test_check_valid_tree_lines`: the paths and the `(off)` text are right.
  - `test_check_error_path_points_at_rule`: an RSI with `length` set to `"abc"` at child `1.0` gives `errors[0]["path"] == "1.0"`.
  - `test_check_reads_no_cache`: monkeypatch `cache_reader.iter_stock_batches` to raise; the call still succeeds.
- [ ] **Step 2:** Run the tests. Expected: FAIL. Implement. Run the tests. Expected: PASS.
- [ ] **Step 3:** Commit: `feat(api): library scans, builder catalog and live condition check`

---

### Task 9: Stock history and explain

**Files:**
- Create: `api/routes/stocks.py`
- Test: `tests/test_api_stocks.py`

**Interfaces:**
- Produces:
  - `GET /api/stocks/{symbol}?days=250` returns `{"symbol": str, "series": str, "bars": [{"date", "open", "high", "low", "close", "volume"}], "indicators": {"sma_50": [...], "sma_200": [...], "ema_20": [...]}, "facts": {"high_52w", "low_52w", "market_cap_crore", "avg_volume_20", "rsi_14", "change_1d"}}`.
    - The symbol is upper-cased. `days` must be between 1 and `settings.API_HISTORY_DAYS_MAX` (new, `2600`); outside that range the API returns 422.
    - Data comes from `cache_reader.load_with_indicators(DETAIL_INDICATORS, symbols=[symbol])`, the same specs as `ui/data.py`, moved to `api/stocks.py`. Results are cached in an LRU of `settings.API_STOCK_CACHE_ENTRIES` (new, `32`) entries keyed by `(symbol, cache_token())`.
    - An unknown symbol gets **404** "Unknown symbol".
    - `days=63` is the hover chart.
  - `POST /api/explain`, with body `{"symbol": str, "condition": <tree>}`, returns `{"lines": explain_tree(...)}`, with the same 404, 422 and 503 rules.

- [ ] **Step 1: Write the failing tests**
  - `test_stock_bars_and_facts`
  - `test_stock_days_limits_bars`: `days=63` gives at most 63 bars.
  - `test_lowercase_symbol_works`
  - `test_unknown_symbol_404`
  - `test_days_out_of_range_422`
  - `test_explain_lines_by_path`
  - `test_stock_without_cache_is_503`
- [ ] **Step 2:** Run the tests. Expected: FAIL. Implement. Run the tests. Expected: PASS.
- [ ] **Step 3:** Commit: `feat(api): stock history, facts and explain by rule path`

---

### Task 10: Docs, a local run and a memory measurement; open PR C

**Files:**
- Modify: `README.md` (the command `uvicorn api.main:app --host 127.0.0.1 --port 8000`, and `/api/docs`)
- Modify: `docs/ARCHITECTURE.md` (the API layer, and the path format linked to ENGINE_REFERENCE)
- Modify: `CLAUDE.md` Commands block (the uvicorn line)
- Modify: `CHANGELOG.md`

- [ ] **Step 1:** Update the docs listed above.
- [ ] **Step 2:** Run the full suite and ruff. Expected: PASS, with coverage ≥ 70%.
- [ ] **Step 3: Local smoke test with the real cache, where one exists** (the server or a laptop with data):
  - Run `uvicorn api.main:app --port 8000`.
  - Run `curl -s localhost:8000/api/meta`. Expected: JSON with the data date.
  - Post the Swing Momentum 2R tree to `/api/scan`. Expected: a 200 response with `part_counts`.
  - Without a cache, record that this check was not done under "Not verified".
- [ ] **Step 4: Measure memory on the server** (decision 32). Run `/usr/bin/time -v python -c "..."`, calling `api.scanning.run_scan` on each library scan with `with_counts`. The server's cache must already be on `INDICATORS_SCHEMA_VERSION` 8 (PR #196 rebuilds it; check `indicators_schema_version` in `data/processed/indicators.meta.json`), so the numbers match what users will get. Record the maximum resident set size and the seconds in the PR, next to today's numbers: 6–14 s per saved scan and about 230 MB peak for the whole process. If the scan time grows by more than 25%, or the peak passes 400 MB (where systemd slows the service), stop and report instead of opening the PR.
- [ ] **Step 5:** Commit, push and open PR C. Stop: never merge.
