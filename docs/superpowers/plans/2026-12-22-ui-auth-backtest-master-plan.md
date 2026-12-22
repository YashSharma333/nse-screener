# NSE Screener — Complete UI, Auth, Screener & Backtester Master Plan

> **Save location:** `docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`  
> **Repository baseline:** `YashSharma333/nse-screener` @ `becfaca`  
> **Status:** Phase 1 complete on production VM (`rush.bababuilds.com`). Finalized master plan for Phases 5A -> 5B -> 2 -> 3 -> 7.

---

## 0. Hard Architectural Guardrails

All phases obey the locked rules in `CLAUDE.md`, [docs/DECISIONS.md](../../DECISIONS.md), and [docs/ARCHITECTURE.md](../../ARCHITECTURE.md):

1. **1 GB RAM VM (Decision 32, `deploy/README.md`):**
   - **Never** run `npm install`, `npm run build`, or full `vitest` on the production Oracle VM (`951 MiB` usable RAM). Build and test `web/` on a laptop/Mac or via GitHub Actions (`web-dist` artifact), and deploy via `scripts/deploy_web.sh`.
   - Scans run one at a time (`SCAN_TIME_LIMIT_SECONDS = 120`). Backtest jobs must run one at a time and pause around the nightly update window (`23:59 IST` / `17:55–19:00 UTC`).
2. **Security Cutover Rule:**
   - **Keep nginx `auth_basic` ENABLED** throughout Phases 5A and 5B.
   - Only remove `auth_basic` / `auth_basic_user_file` in Phase 3 **after** the owner's 3 personal scans (`rsi_momentum_trail.json`, `swing_momentum_2r.json`, `swing_volume_atr_trail.json`) are removed from public `GET /api/scans` and seeded into the owner's private MySQL account.
3. **Read-Only Market Data (Decisions 19 & 21):**
   - `api/` must **never** write to market tables (`daily_prices`, `securities`, `adj_factors`, `corporate_actions`, `benchmark_prices`, `jump_flags`, `symbol_alias`, `index_membership`). `tests/test_ui_read_only.py` continues to enforce that read-only market paths do not import `src.ingestion` or `src.etl`.
   - Auth, user scans, watchlists, and backtest jobs live in MySQL via a dedicated scoped MySQL user **`nse_web`** restricted strictly to `users`, `user_scans`, `user_watchlists`, and `backtest_jobs` (zero privileges on market tables).
4. **Bundle Budget (`web/bundle-budget.json`):**
   - Main JS chunk must stay ≤ `250 kB` gzipped (`maxMainGzipKb: 250`).
   - `lightweight-charts` must stay lazy-loaded (`lazyChunkPrefix: "lightweight-charts"`).
   - Static images go in `web/public/images/` as `.svg` or compressed `.webp` (`< 100 KB`), referenced by URL rather than bundled into `web/src/`.
5. **PR Discipline (Decision 28):**
   - One task = one branch = one PR. Never commit on `main`. Agents never merge PRs.
   - Every PR updates `CHANGELOG.md` under `Unreleased`, and updates `docs/` when commands, tables, columns, settings, or workflows change.
   - After any FastAPI schema change, run `python -m scripts.dump_openapi` and `cd web && npm run types` (on Mac/CI or Python + committed types).

---

## 1. Completed Baseline — Phase 1 *(Verified on Server)*

- `scripts/smoke_api.py` passed (`3,424` stocks scanned in `8.4 s`).
- `/srv/nse-web/current` updated to `becfaca` (GitHub Actions run `50227706734`).
- `deploy/nginx/cloudflare-real-ip.conf` installed and nginx reloaded.
- `backtest_prices.parquet` built (`4,977,854` rows, `3,933` symbols up to `2026-12-18`, `43m 38s`, `296,976 KB` peak RSS).
- First CLI backtest `swing_momentum_2r` (run `d768bd7fd476`, `2m 34s`, `281,292 KB` peak RSS) surfaced a real bug in `src/backtest/dividends.py`:
  - **`AURUM` (Majesco) Dec 2020 `₹974` special dividend** was multiplied by `5,956` split-adjusted shares (`₹58,01,144` dividend on a `₹50k` trade).
  - Cause verified in code: `load_dividends()` reads raw rupees per share from `CorporateAction` (`action_type == "DIVIDEND"`) without scaling by the cumulative backward `adj_factor` or skipping `(symbol, ex_date)` rows already absorbed by an `adj_factor`.

---

## 2. Execution Order & PR Breakdown

| Order | Phase | Branch | Status | Security / Gate |
|---|---|---|---|---|
| 0 | Master plan doc + `ROADMAP.md` / `DECISIONS.md` refs | `docs/ui-auth-backtest-master-plan` | **Merged (#246)** | Docs only |
| 1 | **Phase 5A:** Top bar, Landing page, About page, SVG assets | `feat/web-topbar-landing` | **Merged (#247)** | `auth_basic` stayed **ON** |
| 2 | **Phase 5B:** Screener & Rule Builder overhaul (12 changes + `GroupNode` backend) | `feat/rule-builder-overhaul` | **Merged (#248)** | `auth_basic` stayed **ON** |
| 3 | **Phase 2:** MySQL user tables (migration `014`), `nse_web` SQL, scan separation | `feat/user-tables-scan-separation` | **Merged (#249)** | Personal scans removed from public API |
| 4 | **Phase 3:** Google OAuth 2.0, privacy gating, nginx cutover template | `feat/google-oauth-cutover` | **Merged (#250)** | Run prod cutover checklist in `docs/HANDOVER.md` |
| 5 | **Phase 7A:** Backtester engine (dividend fix, sizing/compounding, partial exit, 27 metrics) | `feat/backtest-engine-upgrades` | Next | Confirm `step_ratio >= 1` rule first |
| 6 | **Phase 7B:** Backtester UI (8 KPIs, 27-metric tables, Builder UI, `backtest_jobs` queue) | `feat/backtest-ui-queue` | Pending | Login required for queue |
| 7 | **Phase 7C:** Pair Trading (`src/pairs/`, API/UI) & `@iArpanK v1.3` RS Line | `feat/pair-trading`, `feat/rs-line` | Pending | Split into 2 PRs |

*(Post-launch backlog: `N-2b`, `P4` Chartink CSV reconciliation, `P6` parameter sweeps, `N-4` rolling VWAP, `P10` cached fundamentals.)*

---

## 3. Detailed Phase Specifications

### Phase 5A — Chartink-Style Top Bar, Landing Page & About Page (`web/`)

**Goal:** Replace the desktop sidebar + minimal header with a public-ready Chartink-style top navigation bar, move the existing dashboard off `/`, and add Landing and About pages. Keep nginx `auth_basic` ON.

**Assets (`web/public/images/`):**
- Lightweight custom `.svg` or compressed `.webp` (`< 100 KB` each) — hero visual, subtle background waves/grids, generic app preview mockup (showing only generic starter scans, never personal scans). Never imported from `web/src/`.

**Layout & Navigation (`web/src/App.tsx`, `web/src/routes.tsx`, `web/src/components/layout/Header.tsx`, `Sidebar.tsx`):**
- Replace desktop `Sidebar.tsx` + minimal `Header.tsx` with a sticky Chartink-style top bar using existing shadcn `dropdown-menu.tsx` and `sheet.tsx` (mobile drawer):
  - **Brand Logo** -> `/` (`Landing.tsx`)
  - **Screener** (dropdown): New Scan (`/scan/new`), Starter Scans, Import JSON
  - **Charts** (dropdown + quick symbol jump to `/stock/:symbol`, Watchlist `/watchlist`)
  - **Dashboard** -> `/dashboard` (move existing `web/src/pages/Dashboard.tsx` off `/`)
  - **Backtester** -> `/backtests`
  - **About** -> `/about` (new page `web/src/pages/About.tsx`: NSE EOD coverage, split/bonus/rights/demerger adjustment accuracy, survivorship-bias disclosure)
  - **Profile** (right side alongside `DataBadge.tsx` & `ThemeSwitch.tsx`): `Sign in with Google` modal stub when logged out; user avatar menu when logged in (wired in Phase 3).
- Update `web/src/App.test.tsx`, `web/src/a11y.test.tsx`, and layout tests for the new routes and landmarks.

**Landing Page (`web/src/pages/Landing.tsx` at `/`):**
- Hero section with custom `.svg`/`.webp` graphics from `/images/...` and CTAs (*Launch Screener*, *Sign in with Google*).
- Quick symbol chart search bar (navigates to `/stock/:symbol`).
- Generic starter scan cards (no personal scans).
- 4-card feature showcase: **Condition Builder**, **Adjusted Charts**, **60-Day History Grid**, **Backtester**.
- Disclaimer footer (educational/research use, EOD data, survivorship bias).

**Verification:** GitHub CI `web` job (lint, typecheck, test, build, `npm run check:bundle` ≤ 250 kB gzip, Playwright `e2e`). Never run `npm` build/vitest on the 1 GB VM.

---

### Phase 5B — Screener & Rule Builder Overhaul (All 12 Changes in One Pass)

**Primary files:**
- Frontend: `web/src/components/rules/AddMenu.tsx`, `GroupView.tsx`, `RuleLine.tsx`, `DayEditor.tsx`, `IndicatorParams.tsx`, `UniverseFilters.tsx`, `WordButton.tsx`, `FieldMenu.tsx`, `web/src/model/catalog.ts`, `web/src/model/groupModes.ts`, `web/src/model/tree.ts`, `web/src/model/edit.ts`, `web/src/pages/Screener.tsx`, plus new `WindowEditor` and `ExpressionEditor` components.
- Backend: `api/catalog.py`, `src/conditions/nodes.py`, `src/conditions/evaluate.py`, `src/conditions/describe.py`, `src/computation/indicators/resolver.py`.

**All 12 changes:**
1. **Remove series pill bar:** Drop `EQ 4/2,452 · SM 0/372 · BE 0/165 · ST 0/89 · BZ 0/39` from `UniverseFilters.tsx` / `Screener.tsx`. Move the series selector into the root group header: `Stock [passes] [all] of the below filters in [EQ] segment:`. New scans default to **`EQ` only**.
2. **Tighten rule sentence spacing:** Tighten `WordButton.tsx`, `RuleLine.tsx`, and `IndicatorParams.tsx` padding/gaps so calls render cleanly without awkward spaces around parentheses and commas (e.g. `Daily SMA(Volume, 20) Greater than 250000`).
3. **Neutral picker title:** Change dialog title in `AddMenu.tsx` from `Add to <scan/group>` to **`Add new rule`**.
4. **Clean direct picks & Index list:** Remove `New rule: Price > 0 (a starting point)` prose. Offer clean direct picks (`Close`, `Open`, `High`, `Low`, `Volume`, `SMA`, `EMA`, etc.). Under **Index**, list **only** index names (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, etc., defaulting to `Close`) — OHLC selection stays editable inline via `FieldMenu.tsx`.
5. **Remove `Saved scan:` entries** from the `+` rule picker (`AddMenu.tsx`).
6. **Short indicator labels only:** In `api/catalog.py` / `catalog.ts`, display **only** `NAME: Full Name` (e.g. `SMA: Simple Moving Average`), removing formula/source explanation prose.
7. **Rename `percent_change`:** Display label **`%Change`**.
8. **Clean picker grouping:**
   - **Price:** `Open`, `High`, `Low`, `Close`, `Volume`, `Market cap`
   - **Index:** index names only (defaulting to `Close`)
   - **Indicators:** `SMA`, `EMA`, `%Change`, `RS Rating` (moved out of `Price`), future `RS Line`
   - **Math:** `Max`, `Min`, `Count`, `Sum`, `Mean` (remove *"over n days"* phrasing), plus `Abs/Sqrt/...` and `+ - * /`.
9. **Searchable `DayEditor.tsx`:** Clicking `Daily` opens a searchable offset dropdown: `Daily` (with optional `Switch all`), `1 day ago`, `2 days ago`, `3 days ago`, `20 days ago`, `60 days ago`, `120 days ago`, `180 days ago`, `252 days ago`, and `n days ago` (opens custom integer input).
10. **Editable `WindowEditor` for `Max / Min / Count / Sum / Mean`:** Replace the currently read-only window rendering in `RuleLine.tsx`. Make `days_ago`, `stat` (`Max`/`Min`/`Count`/`Sum`/`Mean`), inner `source` operand (any `OHLCV`, Indicator, Index, Math), and `length` (`1`, `20`, `50`, `252`, `500`, etc.) all clickable/editable (e.g. `1 day ago Max(252, Daily Wma(Daily Close, 10))`).
11. **Single `Sub-group` + 2-part header + unlimited nesting:**
    - Show **one** `Sub-group` entry in `AddMenu.tsx`.
    - Allow nesting sub-groups inside sub-groups (no arbitrary UI depth block).
    - Update `GroupNode` (`src/conditions/nodes.py` + `src/conditions/evaluate.py`):
      - Add `negate: bool | None = None` (dropped when `None` in `_Switchable._drop_unset_extras`, preserving existing condition JSON and `spec_hash`).
      - Support modes `all`, `any_1`..`any_5` meaning **at least 1..5** (note: **codebase audit** — today `GROUP_MODES` in `src/conditions/nodes.py:41` is `("all", "any", "any_1", "any_2")` where `any` = at least 1 and `any_1` = **exactly 1**! During Phase 5B implementation, check all existing strategy JSONs and tests for `any` / `any_1` and document the exact backward-compatibility or migration rule).
      - Split `GroupView.tsx` header into two separate dropdowns: **`passes` | `fails`** and **`all` | `any 1` | `any 2` | `any 3` | `any 4` | `any 5`**.
12. **`±=` Operation Selector & `Bracket( ... )` nesting (`ExpressionEditor.tsx`):**
    - Add a `±=` button to every operand opening **Select an operation** (`Remove all on right`, Arithmetic `+ - * /`, Comparison ops, Cross ops).
    - Render `MathNode` with clickable **`Bracket( ... )`** wrapping/chaining so nested expressions like `Bracket( Bracket( 1 day ago Close - 60 days ago Close ) / 60 days ago Close ) * Number 100 <= 40` can be built and edited visually.

**Codebase hygiene note found during planning:**
- `src/conditions/nodes.py:36` `FIELD_NAMES` does not include `rs_rating` even though `FieldNode.name` Literal (`line 78`) already does. Align this during Phase 5B.

**Schema sync:** After changing `GroupNode` / `api/catalog.py`, run `python -m scripts.dump_openapi` and `cd web && npm run types` and check `tests/test_e2e_fixtures.py` and `web/src/model/contract.test.ts`.

---

### Phase 2 — Database Tables & Scan Separation

1. **ORM models (`src/db/models.py`) + Alembic migration `014`** (chained after `013`, `e1f2a3b4c5d6`):
   - `users` (`id`, `google_sub` unique immutable, `email` unique, `name`, `avatar_url`, `role` `'user' | 'owner'`, `created_at`, `last_login_at`).
   - `user_scans` (`id`, `user_id` FK -> `users.id`, `name`, `description`, `condition_json`, `series_default`, `created_at`, `updated_at`).
   - `user_watchlists` (`id`, `user_id` FK -> `users.id`, `symbol`, `created_at`, unique `(user_id, symbol)`).
   - *(Note: `backtest_jobs` can be added in Phase 2 or Phase 7B migration `015`; see `db-migration` skill for MySQL-compatibility and backup rules.)*
2. **Scoped MySQL user `nse_web`:**
   - Provisioned on the server with `SELECT, INSERT, UPDATE, DELETE` **only** on `users`, `user_scans`, `user_watchlists` (and `backtest_jobs` once created).
   - Zero grants on `daily_prices`, `securities`, `adj_factors`, `corporate_actions`, `benchmark_prices`, `jump_flags`, `symbol_alias`, `index_membership`.
   - Separate connection helper/session using `nse_web` env credentials (never committed; stored only in server `.env`).
3. **Move personal scans out of public `GET /api/scans`:**
   - Remove `strategies/library/` (`rsi_momentum_trail.json`, `swing_momentum_2r.json`, `swing_volume_atr_trail.json`) from public `GET /api/scans`.
   - Write a one-time idempotent seed command/script to insert those 3 scans into `user_scans` owned by `OWNER_EMAIL` (`yashvant333@gmail.com`) — hidden from all other users, fully editable/deletable like normal user scans.
   - Check `web/src/model/samples/` and contract tests so removing `strategies/library/` from public serving does not break offline tests.
4. **Generic public starter scans (`strategies/public/`):**
   - Add 3–4 generic educational starter scans:
     - Golden Cross (`SMA 50` crossed above `SMA 200`, `EQ`)
     - RSI Oversold Bounce (`RSI 14` recovering above `30`, `EQ`)
     - Near 52W High (`Close` near `252`-day high, liquid `EQ`)
     - Volume Surge (`Volume > 2 * SMA(Volume, 20)` as of yesterday, `EQ`)
5. **Backup before production migration:** Run `bash scripts/backup_db.sh` before `alembic upgrade head` on the server.

---

### Phase 3 — Google OAuth 2.0, Privacy Gating & Nginx Cutover

1. **Google Cloud Console:** Configure OAuth 2.0 Web Client with redirect URIs:
   - `http://localhost:5173/api/auth/google/callback`
   - `https://rush.bababuilds.com/api/auth/google/callback`
   - Store `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`, and `OWNER_EMAIL` only in `.env`.
2. **Backend (`api/routes/auth.py`):**
   - Dependencies (pinned exactly in `requirements.txt`, justified in PR): `google-auth` + `PyJWT` or `itsdangerous`.
   - `GET /api/auth/google`: generate PKCE (`code_verifier` / `code_challenge`) + CSRF `state`, redirect to Google.
   - `GET /api/auth/google/callback`: verify `state`, exchange code with PKCE, verify ID token via `google-auth`, upsert `users` by immutable `google_sub`, assign `role='owner'` when `email == OWNER_EMAIL`, set `HttpOnly`, `Secure`, `SameSite=Lax` signed session cookie.
   - `GET /api/auth/me`: return current user profile/role or `401`.
   - `POST /api/auth/logout`: clear session cookie.
3. **Access Control Matrix:**

   | Surface | Guest (logged out) | Logged-in User (`user`) | Owner (`owner`) |
   |---|---|---|---|
   | Landing `/`, About `/about`, Charts `/stock/:symbol` | Allowed | Allowed | Allowed |
   | Generic starter scans (`strategies/public/`) | Read & run | Read, run, copy | Read, run, copy |
   | `POST /api/scan`, `POST /api/history`, `POST /api/conditions/check` | Allowed (rate-limited) | Allowed | Allowed |
   | Save / edit / delete scans (`POST/PATCH/DELETE /api/scans`) | **Blocked (`401`)** | Own `user_scans` only | Own `user_scans` (incl. 3 seeded scans) |
   | Import `localStorage` (`nse.myScans.v1`) | N/A | Optional 1-click import | Optional 1-click import |
   | `/api/backtests*` | **Blocked (`401`)** | Allowed (own jobs/runs) | Allowed (+ private CLI runs) |

4. **Nginx Cutover (only after Phase 2 seed is verified):**
   - Remove `auth_basic` and `auth_basic_user_file` from `/etc/nginx/sites-available/rush` and `deploy/nginx/`.
   - Keep per-IP rate limits (`cloudflare-real-ip.conf`) on `/api/scan`, `/api/history`, and add rate limiting on `/api/auth/`.
   - Verify in an Incognito browser: public pages load without Basic Auth popup, personal scans are absent, `/api/backtests` returns `401` when logged out, Google sign-in succeeds, owner sees the 3 private scans.

---

### Phase 7 — Backtester Upgrades, Pair Trading & RS Line

#### Phase 7A — Backtest Engine (`src/backtest/`, `src/strategies/spec.py`)

1. **Fix `AURUM` special dividend bug (`src/backtest/dividends.py`, `portfolio.py`):**
   - Scale cash dividends on `ex_date` by the same cumulative backward `adj_factor` applied to prices after `ex_date`, so share counts and per-share dividends live in the same adjusted basis.
   - Skip `(symbol, ex_date)` rows where an `adj_factor` already absorbed an extraordinary payout (prevents double-counting special dividends like `AURUM` / Majesco Dec 2020 `₹974`).
   - Add regression test reproducing the split + extraordinary dividend case (must fail before the fix, pass after).
   - Add `--no-dividends` CLI flag in `src/backtest/cli.py` and persist price-only vs with-dividends outputs/metadata so the UI can toggle **With Dividends / Price-Only**.
2. **Capital, Risk, Allocation, Heat & Compounding (`src/strategies/spec.py`, `portfolio.py`):**
   - User-configurable: `capital`, `risk_percent`, `max_positions`, `max_allocation_percent`, `max_portfolio_heat_percent`, optional `fixed_amount`.
   - Togglable `compounding_mode`: `"fixed" | "continuous" | "step_ratio"`.
   - `step_ratio` validation: **strictly** allow only `.5` or `.0` increments (`0.5, 1, 1.5, 2, 5, 6.5`, etc.); reject values like `1.25`, `3.2`.
   - **Open question to confirm when starting Phase 7A:** For `step_ratio >= 1`, confirm whether the equity step-up threshold is additive (`capital * (1 + ratio)` -> `+ratio * capital`) or multiplicative (`capital * ratio`).
3. **1 Partial Exit rule + Breakeven toggle + Multi-leg cost accounting (`simulate.py`, `portfolio.py`):**
   - Add `PartialExitSpec` (book `X%` of qty at `Y R` or `Z%` gain) + toggleable **"Move SL to Breakeven after partial exit"** checkbox (`move_sl_to_breakeven_after_partial: bool`).
   - Exact multi-leg buy/sell cost accounting across distinct legs (buy, partial sell, final sell): `Partial P&L`, `Remaining P&L`, `Gross P&L`, `Charges & Taxes` (including per-sell-day DP & brokerage), `Net Take-Home P&L`, `Realized R`, `Days Held`.
   - Keep all locked rules intact (Decision 16): signal at `t` close, fill at `t+1` open, stop before target on same bar, gap exits at open, costs & slippage always on, `survivorship_biased` always `true`.
4. **All 27 Metrics (`src/backtest/results.py`):**
   - **Overall Metrics (12):**
     1. `Total Trades`
     2. `Winning Trades`
     3. `Losing Trades`
     4. `Win Rate %`
     5. `Total Net P&L`
     6. `Total Return on Capital (%)`
     7. `Expectancy per Trade (₹)`
     8. `Max Winning Streak`
     9. `Max Losing Streak`
     10. `Peak P&L`
     11. `Max Drawdown (₹)`
     12. `Max Drawdown (%)`
   - **Performance Averages (15):**
     1. `Average Winner (%)`
     2. `Average Winner (₹)`
     3. `Average Loser (%)`
     4. `Average Loser (₹)`
     5. `Payoff Ratio`
     6. `Avg Realized R:R (Winners)`
     7. `Average Holding Period (All Trades)`
     8. `Average Holding Period (Winners)`
     9. `Average Holding Period (Losers)`
     10. `Profit Factor`
     11. `Average Initial Risk (₹)`
     12. `Average Initial Risk %`
     13. `Expectancy in R`
     14. `Average Realized R (Winners)`
     15. `Average Realized R (Losers)`

#### Phase 7B — Backtester UI & P8 Job Queue (`web/`, `api/`)

- **Results view (`/backtests/:id`, `Backtest.tsx`, `TradesTable.tsx`):**
  - Top **8 key KPI cards** + **Price-Only / With Dividends** toggle.
  - Equity / Drawdown chart (`EquityChart.tsx`, lazy-loaded `lightweight-charts`).
  - Below the chart: **two clean tables** — **Overall Metrics (12)** and **Performance Averages (15)** covering all 27 metrics.
  - Trade table updated with partial exit columns (`Partial P&L`, `Remaining P&L`, `Charges & Taxes`, `Net Take-Home P&L`, `Realized R`, `Days Held`).
- **Strategy & Backtest Launcher UI (P8, login required):**
  - Reuses `GroupView` for Entry rules.
  - Exit / SL / TSL / 1 Partial Exit + Breakeven toggle.
  - Capital / Risk % / Max Positions / Max Allocation % / Max Heat % / optional Fixed Amount / Compounding / Step-Ratio / Dividends controls.
- **Job queue (`backtest_jobs` table via `nse_web`):**
  - Login required (`401` for guests).
  - Single worker processing **1 job at a time**, automatically pausing around the nightly window (`17:55–19:00 UTC`).
  - Status polling/view for queued, running, completed, failed, cancelled jobs.

#### Phase 7C — Pair Trading & `@iArpanK v1.3` RS Line

1. **Pair Trading (`src/pairs/`, `POST /api/pair-trading`, dedicated scan page):**
   - Pre-filtered liquid `EQ` universe from `indicators.parquet`: top 100–200 stocks by `market_cap` & 20D avg turnover (for 1 GB RAM safety).
   - Vectorized calculations per pair `(A, B)`:
     - `Ratio` ($P_A / P_B$)
     - `Mean`
     - `SD` (`ddof=1`)
     - `Z-Score`
     - `Return Correlation` (Pearson on daily log returns)
     - `Hedge Ratio β` (OLS)
     - `Half-Life` (Ornstein-Uhlenbeck)
     - `Cointegration ADF score`
   - Sorted by top pairs + Ratio / Z-score band chart (lazy-loaded `lightweight-charts`).
   - All rolling/shifted stats strictly inside symbol/date alignment with no look-ahead.
2. **`@iArpanK v1.3` RS Line:**
   - Compute `close / index_close` against selected benchmark from `benchmarks.parquet`.
   - Overlay on `web/src/components/stock/PriceChart.tsx` with **RS new-high markers** and **RS-before-price highlight**.
   - Expose `rs_line` in screener/condition engine and backtest rules (update `api/catalog.py` + `src/conditions/` + `src/computation/indicators/` + look-ahead tests).

---

## 4. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| 1 GB RAM OOM during backtest / pair trading / web build | Never run Node builds/vitest on VM; stream Parquet in batches; cap pair universe to top 100–200 liquid `EQ`; 1 backtest job at a time paused `17:55–19:00 UTC`. |
| Personal scans leaking when `auth_basic` is removed | Strict ordering: Phase 2 removes `strategies/library/` from public API and seeds owner account first; Phase 3 removes `auth_basic` only after Incognito check passes. |
| `GroupNode` `any_1` meaning change breaking old JSON | Audit all strategy JSONs and tests in Phase 5B before changing `any_1` from "exactly 1" to "at least 1". |
| API accidentally gaining write access to market data | Dedicated `nse_web` MySQL user granted privileges strictly on `users`, `user_scans`, `user_watchlists`, `backtest_jobs`. |
| Bundle budget regression from new Landing/Builder UI | Keep images in `web/public/images/` (`.svg`/`.webp` `< 100 KB`), keep `lightweight-charts` lazy-loaded, enforce `npm run check:bundle` (`<= 250 kB` gzip) in CI. |
| `step_ratio >= 1` ambiguity | Confirm additive vs multiplicative threshold with owner before implementing Phase 7A. |

---

## 5. Verification Checklist per Phase

- **Phase 5A:** CI `web` job green (lint, typecheck, test, build, bundle budget, Playwright `e2e`); manual check of `/`, `/dashboard`, `/about`, mobile sheet menu; `auth_basic` still active.
- **Phase 5B:** Python pytest + ruff green; `dump_openapi` & `npm run types` synced; CI `web` job green; all 12 items verified including `Bracket(...)`, `WindowEditor`, `DayEditor`, `passes`/`fails` + `all`/`any 1..5`, default `EQ` segment.
- **Phase 2:** DB backup taken; Alembic `014` tested on SQLite & MySQL CI; `nse_web` denied on `daily_prices` SELECT/UPDATE proof; 3 personal scans absent from public `GET /api/scans`.
- **Phase 3:** Auth unit/integration tests green; Incognito check confirms no Basic Auth prompt, `401` on `/api/backtests` and scan writes, Google login works, owner sees 3 seeded scans.
- **Phase 7:** `AURUM` regression test fails before fix & passes after; 27-metric unit tests; multi-leg cost accounting matches reference; `step_ratio` rejects `.25`/`.2`; queue pauses in nightly window; pair trading & RS Line pass no-lookahead tests and stay within VM memory budget.
