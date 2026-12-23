# Session Handover Notes — Post-Phase 7

**Date:** 2026-12-23  
**Repository:** `YashSharma333/nse-screener`  
**Main baseline:** `bffd5b3`  
**Worktree used:** `/home/ubuntu/nse-screener-scan` (shared venv at `/home/ubuntu/nse-screener/.venv`; leave `/home/ubuntu/nse-screener` untouched).

---

## 1. Completed & Merged PRs

| PR | Branch | Merge Commit | Scope |
|---|---|---|---|
| **#246** | `docs/ui-auth-backtest-master-plan` | `86db6dc` | Master plan (`docs/superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md`), Decision 42, `ROADMAP.md` & `DECISIONS.md` updates. |
| **#247** | `feat/web-topbar-landing` | `19d735c` | **Phase 5A:** Sticky top bar (`Header.tsx`), `SymbolJumpForm.tsx`, `Landing.tsx` (`/`), `About.tsx` (`/about`), `Dashboard.tsx` (`/dashboard`), SVG assets. |
| **#248** | `feat/rule-builder-overhaul` | `457a941` | **Phase 5B:** All 12 Screener & Rule Builder updates + `GroupNode.negate` & `any_1..any_5`. |
| **#249** | `feat/user-tables-scan-separation` | `ca1e654` | **Phase 2:** `User`, `UserScan`, `UserWatchlist`, migration `014` (`a1b2c3d4e5f6`), `scripts/provision_nse_web.sql`, `strategies/public/`, `scripts/seed_owner_scans.py`. |
| **#250** | `feat/google-oauth-cutover` | `04d8faa` | **Phase 3:** Google OAuth 2.0 (PKCE + state, signed `HttpOnly` cookie), isolated `api/user_db.py` (`nse_web`), private scan CRUD, `401` gating on `/api/backtests*`, nginx template cutover. |
| **#251** | `docs/phase-3-handover` | `3807325` | Post-Phase 3 handover notes and roadmap updates. |
| **#252** | `feat/backtest-engine-upgrades` | `668d7bb` | **Phase 7A:** `AURUM` special-dividend fix (cumulative backward `adj_factor` scaling + skip absorbed ex-dates), `--no-dividends` CLI flag, configurable sizing/compounding/strict `.5`/`.0` `step_ratio` (multiplicative for `>= 1`, `1 + ratio` for `0.5`), `PartialExitSpec` + breakeven toggle + multi-leg costs, all 27 metrics (`overall_metrics`: 12, `performance_averages`: 15), pinned `spec_hash` preserved. |
| **#253** | `feat/backtest-ui-queue` | `52bb68f` | **Phase 7B:** `BacktestJob` model + migration `015` (`b2c3d4e5f6a7`), `nse_web` grant, login-gated `/api/backtests/jobs*` endpoints, single-job worker (`src/backtest/worker.py`, paused `17:55–19:00 UTC`), `/backtests/:id` **With Dividends / Price-Only** toggle + 27-metric tables, partial-exit columns in `TradesTable`, queue list & launcher form on `/backtests`. |
| **#254** | `feat/pair-trading` | `d32985a` | **Phase 7C (Pair Trading):** `src/pairs/` pure NumPy/Pandas scanner over top liquid `EQ` stocks (`100` default, `200` max) + `POST /api/pair-trading` (`Ratio`, `Mean`, `SD ddof=1`, `Z-Score`, `Return Correlation`, `Hedge Ratio β`, `Half-Life`, DF/ADF(0) `adf_score`, ±2 SD band series). |
| **#255** | `feat/rs-line` | `bffd5b3` | **Phase 7C (RS Line):** On-demand `rs_line` indicator in `REGISTRY` and `api/catalog.py` alongside `sma`/`ema` with dynamic benchmark `index` choices from `benchmarks.parquet`, auto-loaded via `uses_index()`, `rows_needed` lookback = `1`, no look-ahead, updated `web/e2e/fixtures/catalog.json`. |

All merged branches have been deleted locally and on origin.

---

## 2. Manual Production Rollout & Cutover *(Pending Owner Execution)*

Run against the live Oracle VM in order:

1. **Database backup & migrations `014` + `015`:**
   ```bash
   bash scripts/backup_db.sh
   alembic upgrade head
   ```
2. **Provision scoped `nse_web` MySQL user (includes `backtest_jobs`):**
   - Replace `WEB_PASSWORD` in `scripts/provision_nse_web.sql` and run as MySQL root.
   - Confirm `nse_web` can read `users` and `backtest_jobs` and gets `ER_TABLEACCESS_DENIED_ERROR` on `daily_prices`.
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
   - Pull `main` (`bffd5b3`), `pip install -r requirements.txt`, restart `nse-api`.
   - Deploy `web-dist` CI artifact via `scripts/deploy_web.sh`.
   - Optionally start the single-job backtest worker via cron/systemd: `python -m src.backtest.worker --once`.
6. **Nginx cutover (only after steps 1–5 succeed):**
   - Remove `auth_basic` / `auth_basic_user_file` from `/etc/nginx/sites-available/rush` and add the `nse_auth` rate-limit zone/location matching `deploy/nginx/site.conf.example`.
   - Run `sudo nginx -t && sudo systemctl reload nginx`.
   - Verify in Incognito: public pages load without Basic Auth popup, personal scans are absent from `GET /api/scans`, `/api/backtests` returns `401` when logged out, Google Sign-in succeeds, and the owner sees the 3 private scans.

---

## 3. Hard Constraints

1. **1 GB RAM VM (Decision 32):** Never run `npm install`, `npm run build`, or full `vitest` on the server; rely on Mac or GitHub Actions (`web-dist`). Avoid heavy jobs during `17:55–19:00 UTC`.
2. **Read-only market data (Decisions 19 & 21):** `api/` must never import `src.db`, `src.backtest`, `src.ingestion`, or `src.etl`. User data and `backtest_jobs` stay in `api/user_db.py` via `nse_web`.
3. **Bundle budget (`web/bundle-budget.json`):** Main JS chunk ≤ `250 kB` gzipped; `lightweight-charts` stays lazy-loaded.
4. **OpenAPI & error contract:** After any API change, run `python -m scripts.dump_openapi`, update `tests/test_api_errors.py`, and re-record `web/e2e/fixtures/` when catalog/response fixtures change (`python -m scripts.record_e2e_fixtures`).
5. **PR & wording rules:** One task = one branch = one PR (`main` protected, never merge PRs). Small Conventional Commits. Do not use third-party screener brand names in new PRs, docs, or comments.

---

## 4. Follow-Ups Next

- **Production verification:** Run the rollout checklist above and re-run `swing_momentum_2r` on live `backtest_prices.parquet` + `adj_factors` to confirm the `AURUM` payout drop end-to-end.
- **Pair-Trading UI page:** Dedicated web page + ±2 SD ratio band chart calling `POST /api/pair-trading`.
- **RS Line chart overlay (optional):** Overlay `rs_line` with new-high markers on `web/src/components/stock/PriceChart.tsx`.
- **TypeScript schema sync:** Run `cd web && npm run types` on Mac/CI when regenerating `web/src/api/schema.ts` from the updated `web/openapi.json`.
