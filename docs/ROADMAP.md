# Roadmap

Where the project stands and what comes next, in order. Why things are built the way they are is in
[DECISIONS.md](DECISIONS.md); how they work in [ARCHITECTURE.md](ARCHITECTURE.md); what changed and
when in [CHANGELOG.md](../CHANGELOG.md). The backlog of smaller items is the list of
[open GitHub issues](https://github.com/YashSharma333/nse-screener/issues); this file names only the
ones that block a phase.

**Last updated:** 23 Dec 2026.

The finalized plan for Phases 5A -> 5B -> 2 -> 3 -> 7 is in
[2026-12-22-ui-auth-backtest-master-plan.md](superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md),
and current session handover notes (after Phase 7 merged) are in [HANDOVER.md](HANDOVER.md).

## Status now

| Area | State |
|---|---|
| Data foundation | Done: official raw prices from 2016-11-21, market cap, both listing files, renames joined, official corporate actions with computed adjusted prices, gap flags, a read-only data-health proof, one daily `--update`. |
| Cleanup programme (CL-00 to CL-43) | Done (30 Nov 2026). |
| Adjusted-price accuracy | Done: rights formula for every rights issue, 96 demergers and other special cases as reviewed overrides (PRs #184 to #186). |
| N-1 Database decision | Done: MySQL stays ([decision 20](DECISIONS.md#20-keep-mysql)). |
| N-2 Server | In progress: data restored and current, alerts work (they caught the failed health check of 9 Dec 2026, fixed by PRs #194 to #196), the nightly timer is live, the scanner page is live behind nginx, memory tuned for 1 GB (decision 32) and every configuration file is in `deploy/`. Left: see below. |
| Scanner page | Live: scanner-first page (decision 30); one-day scans read only the history they need, about 6–14 s on the server (decision 31); a scan on the page stops after 120 s (decision 27). A History view (a stock-by-day grid of the last 10, 20 or 60 days, [decision 40](DECISIONS.md#40-the-history-table-the-api-computes-it-on-demand-and-stores-nothing)) and RS Rating in the rule picker are live (17 Dec 2026). |
| API and new frontend (N-3) | In progress: the design, the engine changes (switch rules on and off, group labels and notes, pass counts per rule and series, [#199](https://github.com/YashSharma333/nse-screener/pull/199)) and the read-only FastAPI backend with 8 routes ([#202](https://github.com/YashSharma333/nse-screener/pull/202)) are merged but **not deployed**; the web app is planned ([plan](superpowers/plans/2026-12-10-web-app.md)); PR D (tasks 1-5: scaffold, frame, tree model, storage, My Scans page, [#205](https://github.com/YashSharma333/nse-screener/pull/205)) is merged; the scan hook and the Screener page (tasks 6 and 7, [#206](https://github.com/YashSharma333/nse-screener/pull/206)) are merged, the end-to-end test (task 8, [#207](https://github.com/YashSharma333/nse-screener/pull/207)) is merged, the rule builder (tasks 9 to 12, [#208](https://github.com/YashSharma333/nse-screener/pull/208)) is merged; the stock drawer, watchlist and bundle budget (tasks 13 and 14, PR G) are in review; none of it is deployed. |
| Backtest engine | Built and first run completed on production (PRs #235 to #243, 17 Dec 2026, [decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web)): `backtest_prices.parquet` built (`4,977,854` rows, `3,933` symbols up to `2026-12-18`, `43m 38s`, `296,976 KB` peak) and first CLI run `swing_momentum_2r` (`d768bd7fd476`, `2m 34s`, `281,292 KB` peak) exposed the `AURUM` (Majesco) Dec 2020 `₹974` special-dividend bug (raw dividend × split-adjusted shares). Fix, sizing/compounding, partial exit, 27 metrics, UI builder/queue, pair trading and RS Line are planned in Phase 7 ([master plan](superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md)). |

## Next, in order

| # | Work | Depends on | Notes |
|---|---|---|---|
| N-2 | **Finish the server**: a reboot test (done 9 Dec 2026: zram, swap and service settings came back), two green nights in a row from 10 Dec 2026 (the 9 Dec run failed its health check; the 10 Dec run passed, so one of two; `journalctl -u nse-nightly`), a daily server backup including the holiday files, retire the laptop database, real-data checks (golden check, read-only MCP) pointed at the server | staging (done), `deploy/` (done) | [decisions 22 to 24, 32](DECISIONS.md#22-production-runs-on-a-small-cloud-vm) |
| N-2b | **Scanner follow-ups**: a time limit per scan (decision 27; done: `SCAN_TIME_LIMIT_SECONDS`, 120 s); run the saved scans right after the nightly update so they open instantly; reuse the indicator columns the cache already stores | — | small; each its own PR |
| N-3 | **API and new frontend**: FastAPI JSON API (read-only, one scan at a time), React + Vite frontend with TradingView Lightweight Charts (screener table, stock chart, saved-condition scans) and a rule builder (P11 folded in), public tunnel in front; then remove Streamlit. Done: design, engine changes, API, web app, deploy plan phases 0 to 3, Streamlit removal (decision 37), Cloudflare real-address rate limits (decision 38, applied on server), `becfaca` deployed (`smoke_api.py` passed: `3,424` stocks in `8.4 s`). Next (per [master plan](superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md), [decision 42](DECISIONS.md#42-public-landing-scoped-user-data-google-oauth-and-backtester-upgrades)): **Phase 5A** (sticky top navigation bar, Landing & About pages — merged #247), **Phase 5B** (12-item Screener & Rule Builder overhaul — merged #248), **Phase 2** (`nse_web` user tables & scan separation — merged #249), **Phase 3** (Google OAuth 2.0 & nginx `auth_basic` cutover template — merged #250; manual server cutover checklist in [HANDOVER.md](HANDOVER.md)). Next: **Phase 7A -> 7B -> 7C**. Open: [#200](https://github.com/YashSharma333/nse-screener/issues/200), [#201](https://github.com/YashSharma333/nse-screener/issues/201) | one green night | [decisions 26, 27, 42](DECISIONS.md#26-react--vite-static-build-over-a-fastapi-json-api); [design](superpowers/specs/2026-12-09-frontend-design.md) |
| N-4 | VWAP indicators: rolling N-day VWAP from typical price x volume (no new data) or exact daily VWAP (needs traded value: new column, migration, re-download) | when asked | |
| P4 | History backend (view on the scanner page: [decision 40](DECISIONS.md#40-the-history-table-the-api-computes-it-on-demand-and-stores-nothing), PRs #230 to #233), run-parameter recording, reconciliation with the maintainer's Chartink history, look-ahead and determinism tests, RS Rating (1 to 99) and more benchmarks. Built and deployed (PRs #220 to #233, 17 Dec 2026, [decision 39](DECISIONS.md#39-p4-records-and-history-in-files-rs-rating-as-a-field-chartink-waits-for-the-owner)): the index backfill (`--benchmarks --refetch`) ran on 17 Dec 2026 (ten indices, 23,089 rows), the RS Rating file is built, and a history run on the real cache took 4.7 to 13.8 s with a peak of 208 to 258 MB (as a separate process; `nse-api` peaked at 341 MB while serving the history grid). Left: the Chartink check itself (needs the owner's exports, the acceptance scan and the four open questions of the plan) | N-2 | acceptance = the Chartink scan ([ENGINE_REFERENCE](ENGINE_REFERENCE.md#acceptance-scan)) |
| P5 | **Backtest engine**: signals to trades to equity curve, under the locked rules. **Phase 7A merged (#252):** `AURUM` dividend fix (`adj_factor` scaling + skip absorbed dates), `--no-dividends` toggle, configurable sizing/compounding/strict `.5`/`.0` `step_ratio` (multiplicative for `>= 1`), 1 partial exit + breakeven toggle + multi-leg costs, and all 27 metrics (`overall_metrics` 12 + `performance_averages` 15). | P4 | [decision 16](DECISIONS.md#16-backtest-rules-are-locked), [decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web), [decision 42](DECISIONS.md#42-public-landing-scoped-user-data-google-oauth-and-backtester-upgrades); dividends as cash (#183), costs recorded per run (#140) |
| P6 | Experiment lab: parameter sweeps, walk-forward, run registry | P5 | every run stores its parameters |
| P7 | Analytics: CAGR, Sharpe, Sortino, expectancy, MAE/MFE (P5 + Phase 7A now cover all 27 overall and performance-average metrics, drawdown ₹/%, payoff ratio, profit factor, expectancy ₹/R, streaks, holding periods, initial risk ₹/%) | P5 | |
| P8 | UI for backtests, strategy builder, job queue, pair trading and RS Line. **Phase 7B merged (#253):** `backtest_jobs` migration `015`, `/api/backtests/jobs*`, single-job worker paused `17:55–19:00 UTC`, dividend toggle + 27-metric tables + partial exit columns + queue launcher. **Phase 7C merged (#254, #255):** `src/pairs/` + `POST /api/pair-trading`, and on-demand `rs_line` indicator with dynamic benchmark `index` choices. Left: dedicated pair-trading web UI page & optional `PriceChart.tsx` RS Line overlay. | N-3, P5, P7, Phase 2–3 | |
| P10 | Fundamentals for stocks that pass scans (quota-aware, cached) | N-2 | |
| P11 | Condition builder UI (Chartink-style) | N-3 | folded into N-3; the condition tree JSON is the API format |

## Known risks and open items

1. **Survivorship bias:** no per-date tradable universe yet; every result keeps the
   `survivorship_biased` flag.
2. **NSE access:** the corporate-actions API is undocumented and listed in `robots.txt` (#54); a
   provider address could be blocked. Downloads from the server work today.
3. **Record-date-only actions:** the gap flags catch most, not all; unexplained gaps stay listed
   (#106, #144).
4. **Single disk:** all backups are on the server's disk until VM-level protection is chosen
   ([decision 24](DECISIONS.md#24-backups-stay-on-the-server)).
5. **Memory on the server:** 1 GB of RAM. The nightly job peaks near 700 MB and leans on swap
   (zram first, then the network swapfile); the page is protected and limited (decision 32). New
   features must stream the cache in batches and be measured on the server, not only on a laptop.
   A check that read 2 million rows at once took 7 to 18 minutes there and failed the 9 Dec run
   (#194): read only the rows a check needs.
6. **Chartink differences:** on 8 Dec 2026 a scan matched 23 of Chartink's 24 stocks. The 24th,
   CCAVENUE, is a Chartink error: it did not adjust the 1:10 share consolidation of 13 Oct 2026, so
   its averages mix ~₹14 and ~₹130 prices (its SMA 50 showed 92.32). Our adjusted prices match
   Zerodha's chart to the paisa (SMA 200, SMA 50, EMA 10/20, volume SMA 21). Expect Chartink to
   differ for a while after any consolidation, split or bonus; Zerodha is the better reference.
7. **Technical debt with issues:** INSERT IGNORE fallback hides data errors (#170), cache builder
   layering (#172), full-table scans in adjusted prices (#167) and
   MCP dates one day early (#44).
