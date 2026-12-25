# Session Handover Notes — Post-PR #273

**Date:** 2026-12-25  
**Repository:** `YashSharma333/nse-screener`  
**Main baseline:** `902c927`  
**Worktree used:** `/home/ubuntu/nse-screener-scan` (shared venv at `/home/ubuntu/nse-screener/.venv`; leave `/home/ubuntu/nse-screener` untouched).

---

## 1. Live Production Status

Production on the Oracle VM (`/home/nse/nse-screener`) is deployed and active:
- **Database:** Alembic migrated to `c3d4e5f6a7b8` (`014`, `015`, `016`).
- **Scoped web DB user:** `nse_web` provisioned with access to `users`, `user_scans`, `user_watchlists`, and `backtest_jobs` only.
- **Auth & secrets:** Google OAuth 2.0 + built-in email/password (`hashlib.scrypt`) live; `SESSION_SECRET` rotated to a fresh 32-byte random secret; `EnvironmentFile=/home/nse/nse-screener/.env` configured in `nse-api.service`.
- **Nginx:** Basic Auth removed; `nse_auth` rate limit added to `/api/auth/`.
- **Cleanup completed:** Deleted the 3 seeded `user_scans` rows (`rsi_momentum_trail`, `swing_momentum_2r`, `swing_volume_atr_trail`) and the 2 legacy CLI backtest folders (`d768bd7fd476`, `f50f5b4dfd71`).

---

## 2. Completed & Merged PRs (#246–#273)

| PR | Scope |
|---|---|
| **#246** | Master plan, Decision 42, `ROADMAP.md` & `DECISIONS.md` updates. |
| **#247** | **Phase 5A:** Sticky top bar (`Header.tsx`), `SymbolJumpForm.tsx`, Landing (`/`), About (`/about`), Dashboard (`/dashboard`), SVG assets. |
| **#248** | **Phase 5B:** Screener & Rule Builder overhaul + `GroupNode.negate` & `any_1..any_5`. |
| **#249** | **Phase 2:** `User`, `UserScan`, `UserWatchlist`, migration `014`, `provision_nse_web.sql`, `strategies/public/`, `seed_owner_scans.py`. |
| **#250** | **Phase 3:** Google OAuth 2.0 (PKCE + state, signed `HttpOnly` cookie), isolated `api/user_db.py` (`nse_web`), private scan CRUD, `401` gating on `/api/backtests*`, nginx template cutover. |
| **#251** | Post-Phase 3 handover notes. |
| **#252** | **Phase 7A:** `AURUM` special-dividend fix, `--no-dividends`, configurable sizing/compounding/strict `.5`/`.0` `step_ratio`, `PartialExitSpec` + breakeven toggle, all 27 metrics, pinned `spec_hash` preserved. |
| **#253** | **Phase 7B:** `BacktestJob` model + migration `015`, login-gated `/api/backtests/jobs*`, single-job worker (`src/backtest/worker.py`, paused `17:55–19:00 UTC`), `/backtests/:id` **With Dividends / Price-Only** toggle + 27-metric tables, partial-exit columns. |
| **#254** | **Phase 7C (Pair Trading API):** `src/pairs/` scanner + `POST /api/pair-trading`. |
| **#255** | **Phase 7C (RS Line):** On-demand `rs_line` indicator with dynamic benchmark `index` choices. |
| **#256** | Post-Phase 7 handover notes. |
| **#257** | Rule Builder dynamic cross-category `OperandPicker`, `Number(0)` wrapper, empty new scan / empty sub-group, no auto-saved `Untitled scan`. |
| **#258** | `GET /api/stocks/search` (prefix-first) + debounced keyboard-navigable autocomplete combobox (`SymbolJumpForm.tsx`). |
| **#259** | Migration `016` (`users.password_hash`), email/password register & login (`hashlib.scrypt`), owner-only `/admin` overview + nav links, per-user backtest scoping (`?show_all=true`), **My Scans** vs **Starter Templates**, `+ New Backtest` button, `EnvironmentFile` in `nse-api.service`. |
| **#260** | Removed backtest CLI hint, unclipped symbol autocomplete, clickable starter scan cards, **History Grid** label, tightened rule-call spacing, `"Switch to another type…"` inside field/indicator/window menus, removed duplicate `⇄` / `Bracket()` clutter. |
| **#261** | **Delete on Right** in math operator menu, removed duplicate `±=` beside comparison operator, **Save scan** name dialog, removed **Edit as JSON** and **Min market cap (₹ cr)** box. |
| **#262** | Progressive rule creation (`Select an operation` -> `Select an operand`) when adding a new rule from `+ Add`. |
| **#263** | Removed `PassBadge` from rule rows & group headers, moved row actions beside condition, added **Scans** top-bar link (`/scan/new`), removed Dashboard Import/Backup buttons, hid Landing sign-in button when logged in, required sign-in before saving a scan. |
| **#264** | Fixed Landing starter scan links (`/scan/<id>`), removed `ml-auto` gap on rule row actions, added saved-scan dropdown picker in Backtest launcher. |
| **#265** | **Dynamic backtest engine:** `stop_loss_type="expression"` + numeric `stop_loss_expr` (no look-ahead, `bad_stop` guardrails), optional `max_holding_days` (`default=None`, `ge=1`, no upper cap). |
| **#266** | 4-card visual `StrategyBuilder.tsx` on `/backtests` with dynamic stops and togglable max holding days. |
| **#267** | Custom trailing stop condition (`custom_rule` -> `exit.exit_rules` via `GroupView`), **Run Backtest** button + active-job queue notice. |
| **#268** | Removed pre-filled stop expression default and hardcoded example text. |
| **#269** | Initial Stop-Loss **Custom condition** uses the same empty `GroupView` rule builder. |
| **#270** | 1-click **Backtest** button on `/scan/:id` pre-loading `StrategyBuilder`; clarified **`Signal candle Low (or N-day Low)`** / **`Lookback (1 = signal candle low)`**. |
| **#271** | Server-backed private scans (`/scan/db-<id>`) wired to `POST /api/scans`, `PATCH /api/scans/{id}`, and `GET /api/my-scans`; exported `apiPatch` / `apiDelete` in `web/src/api/client.ts`. |
| **#272** | Side-by-side backtest run comparison table (2–3 runs), **Download Trades CSV** on `/backtests/:id`, live 5 s polling in `useBacktestJobs()`. |
| **#273** | **Pair Trading UI (`/pairs`)** with parameter controls, stats table, and inline SVG ±2 SD band chart, linked as **Pairs** in top nav. |

---

## 3. Hard Constraints

1. **1 GB RAM VM (Decision 32):** Never run `npm install`, `npm run build`, or full `vitest` locally; rely on GitHub Actions (`web-dist`). Avoid heavy jobs during `17:55–19:00 UTC`.
2. **Read-only market data (Decisions 19 & 21):** `api/` must never import `src.db`, `src.backtest`, `src.ingestion`, or `src.etl`. User data and `backtest_jobs` stay in `api/user_db.py` via `nse_web`.
3. **Bundle budget (`web/bundle-budget.json`):** Main JS chunk ≤ `250 kB` gzipped; `lightweight-charts` stays lazy-loaded.
4. **OpenAPI & error contract:** After any API change, run `python -m scripts.dump_openapi`, update `tests/test_api_errors.py`, and re-record `web/e2e/fixtures/` when catalog/response fixtures change (`python -m scripts.record_e2e_fixtures`).
5. **PR & wording rules:** One task = one branch = one PR (`main` protected, never merge PRs). Small Conventional Commits. Do not use third-party screener brand names in new PRs, docs, or comments. Never pre-fill hardcoded rules/conditions/defaults in builders.

---

## 4. Suggested Next Work

- **Saved Strategy Presets per user:** save, duplicate, and edit named backtest strategies in MySQL.
- **Stop-loss line overlay on trade charts:** plot initial/trailing stop levels on `/backtests/:id` candlestick drawer.
- **RS Line chart overlay:** plot `rs_line` with new-high markers on `/stock/:symbol`.
- **Parameter sweep (optimization):** sweep one knob across a range (e.g. ATR multiplier, lookback bars, target R) and rank runs side by side.
- **Server-synced watchlists:** persist `/watchlist` to `user_watchlists` for signed-in users.
