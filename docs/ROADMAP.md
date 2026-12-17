# Roadmap

Where the project stands and what comes next, in order. Why things are built the way they are is in
[DECISIONS.md](DECISIONS.md); how they work in [ARCHITECTURE.md](ARCHITECTURE.md); what changed and
when in [CHANGELOG.md](../CHANGELOG.md). The backlog of smaller items is the list of
[open GitHub issues](https://github.com/YashSharma333/nse-screener/issues); this file names only the
ones that block a phase.

**Last updated:** 17 Dec 2026.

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
| Backtest engine | Built (PRs #235 to #243, 17 Dec 2026, [decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web)): trades under the locked rules, portfolio, costs and dividends, saved runs, read-only API routes and two web pages; **not deployed and not yet run on real data**. Next: deploy it, build the price file (`run_pipeline.py --backtest-prices`), run one library strategy, measure the time and memory, and judge whether the numbers look believable ([deploy/README.md](../deploy/README.md#run-a-backtest-on-the-server)). |

## Next, in order

| # | Work | Depends on | Notes |
|---|---|---|---|
| N-2 | **Finish the server**: a reboot test (done 9 Dec 2026: zram, swap and service settings came back), two green nights in a row from 10 Dec 2026 (the 9 Dec run failed its health check; the 10 Dec run passed, so one of two; `journalctl -u nse-nightly`), a daily server backup including the holiday files, retire the laptop database, real-data checks (golden check, read-only MCP) pointed at the server | staging (done), `deploy/` (done) | [decisions 22 to 24, 32](DECISIONS.md#22-production-runs-on-a-small-cloud-vm) |
| N-2b | **Scanner follow-ups**: a time limit per scan (decision 27; done: `SCAN_TIME_LIMIT_SECONDS`, 120 s); run the saved scans right after the nightly update so they open instantly; reuse the indicator columns the cache already stores | — | small; each its own PR |
| N-3 | **API and new frontend**: FastAPI JSON API (read-only, one scan at a time), React + Vite frontend with TradingView Lightweight Charts (screener table, stock chart, saved-condition scans) and a rule builder (P11 folded in), public tunnel in front; then remove Streamlit. Done: design, engine changes, API (merged, not deployed). Web app built (plan 2 done, [#209](https://github.com/YashSharma333/nse-screener/pull/209)); the deploy plan ([plan 3](superpowers/plans/2026-12-16-deploy.md), with a login) is merged and its phases 0 to 3 are done (16 Dec 2026): the app is live at `/` behind an nginx login, Streamlit moved to `/classic/` and was then removed (decision 37, 16 Dec 2026), before the planned three nights. Cloudflare real-address rate limits are applied (decision 38, 17 Dec 2026). Next: the owner watches two more nights (the first, 16 Dec, passed: 17 min 28 s, 335.8 MB peak); a stronger login (Google sign-in is planned). Open: [#200](https://github.com/YashSharma333/nse-screener/issues/200), [#201](https://github.com/YashSharma333/nse-screener/issues/201) | one green night | [decisions 26, 27](DECISIONS.md#26-react--vite-static-build-over-a-fastapi-json-api); [design](superpowers/specs/2026-12-09-frontend-design.md) |
| N-4 | VWAP indicators: rolling N-day VWAP from typical price x volume (no new data) or exact daily VWAP (needs traded value: new column, migration, re-download) | when asked | |
| P4 | History backend (view on the scanner page: [decision 40](DECISIONS.md#40-the-history-table-the-api-computes-it-on-demand-and-stores-nothing), PRs #230 to #233), run-parameter recording, reconciliation with the maintainer's Chartink history, look-ahead and determinism tests, RS Rating (1 to 99) and more benchmarks. Built and deployed (PRs #220 to #233, 17 Dec 2026, [decision 39](DECISIONS.md#39-p4-records-and-history-in-files-rs-rating-as-a-field-chartink-waits-for-the-owner)): the index backfill (`--benchmarks --refetch`) ran on 17 Dec 2026 (ten indices, 23,089 rows), the RS Rating file is built, and a history run on the real cache took 4.7 to 13.8 s with a peak of 208 to 258 MB (as a separate process; `nse-api` peaked at 341 MB while serving the history grid). Left: the Chartink check itself (needs the owner's exports, the acceptance scan and the four open questions of the plan) | N-2 | acceptance = the Chartink scan ([ENGINE_REFERENCE](ENGINE_REFERENCE.md#acceptance-scan)) |
| P5 | **Backtest engine**: signals to trades to equity curve, under the locked rules. Built (PRs #235 to #243, 17 Dec 2026); left: the first real run and its measurements (see the status table) | P4 | [decision 16](DECISIONS.md#16-backtest-rules-are-locked), [decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web); dividends as cash (#183), costs recorded per run (#140) |
| P6 | Experiment lab: parameter sweeps, walk-forward, run registry | P5 | every run stores its parameters |
| P7 | Analytics: CAGR, Sharpe, Sortino, expectancy, MAE/MFE (P5 already gives trades, win rate, profit, costs, dividends, price and total return, max drawdown, average R and the survivorship flag) | P5 | |
| P8 | UI for backtests and the strategy lifecycle. The result pages (list and one run) are built with P5; left: starting a run from the web (needs a queue, the API may not write) and the strategy lifecycle | N-3, P5, P7 | |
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
