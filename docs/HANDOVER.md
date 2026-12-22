# Session Handover Notes — Post-Phase 3

**Date:** 2026-12-22  
**Repository:** `YashSharma333/nse-screener`  
**Main baseline:** `04d8faa`  
**Worktree used:** `/home/ubuntu/nse-screener-scan` (shared venv at `/home/ubuntu/nse-screener/.venv`; leave `/home/ubuntu/nse-screener` untouched — it holds `main` @ `71787c6` with pre-existing untracked `docs/superpowers/`).

---

## 1. Completed & Merged PRs (This Session)

| PR | Branch | Merge Commit | Scope |
|---|---|---|---|
| **#246** | `docs/ui-auth-backtest-master-plan` | `86db6dc` | Master plan (`docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`), Decision 42, `ROADMAP.md` & `DECISIONS.md` updates. |
| **#247** | `feat/web-topbar-landing` | `19d735c` | **Phase 5A:** Sticky top navigation bar (`Header.tsx` replacing `Sidebar.tsx`), `SymbolJumpForm.tsx`, `SignInDialog.tsx` stub, `Landing.tsx` (`/`), `About.tsx` (`/about`), `Dashboard.tsx` moved to `/dashboard`, SVG assets in `web/public/images/` (`hero-grid.svg` 1.4 KB, `hero-preview.svg` 7.2 KB). Main chunk: `174.8 kB` gzip. |
| **#248** | `feat/rule-builder-overhaul` | `457a941` | **Phase 5B:** All 12 Screener & Rule Builder updates — series selector moved into root group header (`Stock [passes|fails] [all|any 1..5] of the below filters in [EQ] segment:`), tighter spacing, `Add new rule` title, cleaner Index/Indicator/Math grouping, `%Change` label, `RS Rating` moved under `Indicators`, searchable `DayEditor`, editable `WindowEditor`, single `Sub-group` + unlimited nesting, backend `GroupNode.negate` & `any_1..any_5` (`any` alias kept), `±=` operation selector + recursive `Bracket( ... )` editor. Main chunk: `174.8 kB` gzip. |
| **#249** | `feat/user-tables-scan-separation` | `ca1e654` | **Phase 2:** `User`, `UserScan`, `UserWatchlist` models, Alembic migration `014` (`a1b2c3d4e5f6`, chained from `013`), `scripts/provision_nse_web.sql`, 4 generic public starter scans in `strategies/public/`, idempotent `scripts/seed_owner_scans.py`, public `GET /api/scans` switched off private `strategies/library/`. |
| **#250** | `feat/google-oauth-cutover` | `04d8faa` | **Phase 3:** Google OAuth 2.0 (PKCE `S256` + CSRF `state`, signed `HttpOnly` `Secure` `SameSite=Lax` cookie, `google-auth==2.63.7`, `itsdangerous==2.2.0`), isolated `api/user_db.py` on `nse_web` (zero `src.db` imports in `api/`), private scan CRUD + 1-click browser-scan import, `401` gating on `/api/backtests*`, frontend auth wiring, and nginx template cutover (`auth_basic` removed, `nse_auth` rate limit added). Main chunk: `175.1 kB` gzip. |

All merged feature branches were deleted locally and on origin. Every PR passed **10/10** GitHub Actions checks (`lint`, MySQL 8.0 `migrations`, Python 3.11 & 3.12 `test`, and `web` build/lint/test/bundle/Playwright E2E).

---

## 2. Manual Production Rollout & Cutover *(Pending Owner Execution)*

These steps have **not** been run against the live Oracle VM yet:

1. **Database backup & migration `014`:**
   ```bash
   bash scripts/backup_db.sh
   alembic upgrade head
   ```
2. **Provision scoped `nse_web` MySQL user:**
   - Replace `WEB_PASSWORD` in `scripts/provision_nse_web.sql` and run as MySQL root.
   - Confirm `nse_web` can read `users` and gets `ER_TABLEACCESS_DENIED_ERROR` on `daily_prices`.
3. **Seed owner's 3 private scans:**
   ```bash
   python -m scripts.seed_owner_scans --dry-run
   python -m scripts.seed_owner_scans
   ```
4. **Configure Google OAuth & `.env`:**
   - Google Cloud Console redirect URIs:
     - `http://localhost:5173/api/auth/google/callback`
     - `https://rush.bababuilds.com/api/auth/google/callback`
   - Add to server `.env` (never commit): `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`, `MYSQL_WEB_USER=nse_web`, `MYSQL_WEB_PASSWORD`, `OWNER_EMAIL=yashvant333@gmail.com`.
5. **Deploy backend & frontend:**
   - Pull `main` (`04d8faa`), `pip install -r requirements.txt`, restart `nse-api`.
   - Deploy `web-dist` CI artifact via `scripts/deploy_web.sh`.
6. **Nginx cutover (only after steps 1–5 succeed):**
   - Remove `auth_basic` / `auth_basic_user_file` from `/etc/nginx/sites-available/rush` and add the `nse_auth` rate-limit zone/location matching `deploy/nginx/site.conf.example`.
   - Run `sudo nginx -t && sudo systemctl reload nginx`.
   - Verify in Incognito: public pages load without Basic Auth popup, personal scans are absent from `GET /api/scans`, `/api/backtests` returns `401` when logged out, Google Sign-in succeeds, and the owner sees the 3 private scans.

---

## 3. Hard Constraints for the Next Session

1. **1 GB RAM VM (Decision 32):** This session ran directly on the `951 MiB` RAM VM. **Never** run `npm install`, `npm run build`, or full `vitest` on the server; rely on Mac or GitHub Actions (`web-dist`). Avoid heavy jobs during the nightly window (`23:59 IST` / `17:55–19:00 UTC`).
2. **Read-only market data (Decisions 19 & 21):** `api/` must never import `src.db`, `src.backtest`, `src.ingestion`, or `src.etl` (`tests/test_api_backtests.py::test_the_api_imports_nothing_from_the_backtest_package`). User data stays in `api/user_db.py` via `nse_web`.
3. **Bundle budget (`web/bundle-budget.json`):** Main JS chunk ≤ `250 kB` gzipped (currently `175.1 kB`); `lightweight-charts` stays lazy-loaded; static images in `web/public/images/` (`.svg`/`.webp` `< 100 KB`).
4. **OpenAPI & error contract:** After any API change, run `python -m scripts.dump_openapi`, declare all non-2xx status codes with `ErrorResponse` in `tests/test_api_errors.py`, and run `cd web && npm run types` on Mac/CI when response schemas change.
5. **PR & wording rules:** One task = one branch = one PR (`main` protected, never merge PRs). Small Conventional Commits. Do not use third-party screener brand names in new PR titles/bodies, new official docs, or new code comments.

---

## 4. Next Up — Phase 7 (Start Here)

### Phase 7A — Backtester Engine (`feat/backtest-engine-upgrades`)
**Open question to resolve first:** For `step_ratio >= 1`, confirm whether the equity step-up threshold is **additive** (`capital * (1 + ratio)` → `+ratio × capital`) or **multiplicative** (`capital * ratio`).

Scope (`src/backtest/`, `src/strategies/spec.py`, `src/backtest/cli.py`):
1. **Fix `AURUM` special-dividend bug (`src/backtest/dividends.py`, `portfolio.py`):** Scale cash dividends by cumulative backward `adj_factor` and skip `(symbol, ex_date)` rows already absorbed by an `adj_factor` (write failing regression test first). Add `--no-dividends` CLI flag + metadata for UI toggle.
2. **Configurable sizing & compounding:** `capital`, `risk_percent`, `max_positions`, `max_allocation_percent`, `max_portfolio_heat_percent`, optional `fixed_amount`, `compounding_mode` (`fixed` | `continuous` | `step_ratio`). Strictly validate `step_ratio` to `.5` or `.0` increments (`0.5, 1, 1.5, 2, 5, 6.5` — reject `1.25`, `3.2`, etc.).
3. **1 Partial Exit rule (`PartialExitSpec`) + breakeven toggle + multi-leg cost accounting** (`Partial P&L`, `Remaining P&L`, `Charges & Taxes` across buy/partial-sell/final-sell legs, `Net Take-Home P&L`, `Realized R`, `Days Held`).
4. **All 27 metrics (`src/backtest/results.py`):** 12 Overall Metrics + 15 Performance Averages (exact list in `docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`).

### Phase 7B — Backtester UI & P8 Queue (`feat/backtest-ui-queue`)
- `/backtests/:id`: top 8 KPI cards + **Price-Only / With Dividends** toggle + two metric tables (all 27 metrics) + trade table with partial exit columns.
- Strategy & Backtest Builder UI backed by a 1-at-a-time MySQL `backtest_jobs` queue (migration `015`, grant `nse_web` privileges on `backtest_jobs`, login required, paused `17:55–19:00 UTC`).

### Phase 7C — Pair Trading & `@iArpanK v1.3` RS Line (2 PRs)
- `feat/pair-trading`: `src/pairs/` + `POST /api/pair-trading` over top 100–200 liquid `EQ` stocks (`Ratio`, `Mean`, `SD ddof=1`, `Z-Score`, `Return Correlation`, `Hedge Ratio β`, `Half-Life`, `Cointegration ADF score`) + band chart.
- `feat/rs-line`: `close / index_close` overlay on `PriceChart.tsx` with RS new-high markers (and RS-before-price highlight) + screener/backtest rule support.
