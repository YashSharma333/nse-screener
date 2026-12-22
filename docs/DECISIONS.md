# Decisions

Architecture decisions, in the lightweight ADR style: each entry says what was decided, why, and
what follows from it. Entries are not rewritten later; a new decision **supersedes** an old one and
says so. Reopen a decision only with a reason, and record the new one here (see CLAUDE.md).

Status: **Accepted** (in force), **Superseded** (replaced; kept for history).

| # | Decision | Date | Status |
|---|---|---|---|
| 1 | [Official NSE files only, every calendar day probed](#1-official-nse-files-only-every-calendar-day-probed) | 2026-11-19 | Accepted |
| 2 | [Raw prices are immutable; every regular series is kept](#2-raw-prices-are-immutable-every-regular-series-is-kept) | 2026-11-19 | Accepted |
| 3 | [Fund units are not loaded](#3-fund-units-are-not-loaded) | 2026-11-27 | Accepted |
| 4 | [Adjustment factors only from official corporate actions and reviewed overrides](#4-adjustment-factors-only-from-official-corporate-actions-and-reviewed-overrides) | 2026-11-22 | Accepted |
| 5 | [Adjusted prices are computed, never stored](#5-adjusted-prices-are-computed-never-stored) | 2026-11-30 | Accepted |
| 6 | [Rights issues use NSE's formula, all of them](#6-rights-issues-use-nses-formula-all-of-them) | 2026-12-05 | Accepted |
| 7 | [Demergers are adjusted through reviewed overrides](#7-demergers-are-adjusted-through-reviewed-overrides) | 2026-12-04 | Accepted |
| 8 | [Dividends are not adjusted](#8-dividends-are-not-adjusted) | 2026-12-04 | Accepted |
| 9 | [20% overnight gaps are flagged and asked to NSE by symbol](#9-20-overnight-gaps-are-flagged-and-asked-to-nse-by-symbol) | 2026-11-28 | Accepted |
| 10 | [Renamed stocks are one series in the cache](#10-renamed-stocks-are-one-series-in-the-cache) | 2026-11-30 | Accepted |
| 11 | [One function per indicator, custom numbers through a resolver](#11-one-function-per-indicator-custom-numbers-through-a-resolver) | 2026-11-23 | Accepted |
| 12 | [Cache only 15 indicators; compute the rest on demand](#12-cache-only-15-indicators-compute-the-rest-on-demand) | 2026-11-26 | Accepted |
| 13 | [No prebuilt screeners: user-built condition trees](#13-no-prebuilt-screeners-user-built-condition-trees) | 2026-11-26 | Accepted |
| 14 | [Chartink-style definitions for volume and 52-week ranges](#14-chartink-style-definitions-for-volume-and-52-week-ranges) | 2026-11-23 | Accepted |
| 15 | [The 52-week cross-check uses NSE's own definition](#15-the-52-week-cross-check-uses-nses-own-definition) | 2026-11-30 | Accepted |
| 16 | [Backtest rules are locked](#16-backtest-rules-are-locked) | 2026-11-26 | Accepted |
| 17 | [`--update` also tries today's file](#17---update-also-tries-todays-file) | 2026-11-26 | Accepted |
| 18 | [The cache is built in batches of stocks](#18-the-cache-is-built-in-batches-of-stocks) | 2026-11-30 | Accepted |
| 19 | [Readers never write real data](#19-readers-never-write-real-data) | 2026-11-30 | Accepted |
| 20 | [Keep MySQL](#20-keep-mysql) | 2026-12-05 | Accepted |
| 21 | [Separate database users per job](#21-separate-database-users-per-job) | 2026-12-05 | Accepted |
| 22 | [Production runs on a small cloud VM](#22-production-runs-on-a-small-cloud-vm) | 2026-12-06 | Accepted |
| 23 | [One nightly run with dead-man and failure alerts](#23-one-nightly-run-with-dead-man-and-failure-alerts) | 2026-12-07 | Accepted |
| 24 | [Backups stay on the server](#24-backups-stay-on-the-server) | 2026-12-07 | Accepted |
| 25 | [Streamlit for now, kept minimal](#25-streamlit-for-now-kept-minimal) | 2026-11-23 | Superseded by 26 |
| 26 | [React + Vite static build over a FastAPI JSON API](#26-react--vite-static-build-over-a-fastapi-json-api) | 2026-12-09 | Accepted |
| 27 | [Dashboard reachable through a public tunnel](#27-dashboard-reachable-through-a-public-tunnel) | 2026-12-07 | Accepted |
| 28 | [Agents never merge; one task, one branch, one PR](#28-agents-never-merge-one-task-one-branch-one-pr) | 2026-11-23 | Accepted |
| 29 | [Offline tests that move with the code](#29-offline-tests-that-move-with-the-code) | 2026-11-23 | Accepted |
| 30 | [A scanner-first page that streams the cache](#30-a-scanner-first-page-that-streams-the-cache) | 2026-12-09 | Accepted |
| 31 | [A one-day scan reads only the history it needs](#31-a-one-day-scan-reads-only-the-history-it-needs) | 2026-12-09 | Accepted |
| 32 | [The server is tuned for 1 GB of RAM](#32-the-server-is-tuned-for-1-gb-of-ram) | 2026-12-09 | Accepted |
| 33 | [Web app foundations: CI job, pins and browser storage](#33-web-app-foundations-ci-job-pins-and-browser-storage) | 2026-12-11 | Accepted |
| 34 | [Rule builder: edits, router and limits](#34-rule-builder-edits-router-and-limits) | 2026-12-14 | Accepted |
| 35 | [The API and the web app run next to Streamlit behind one nginx login](#35-the-api-and-the-web-app-run-next-to-streamlit-behind-one-nginx-login) | 2026-12-16 | Accepted |
| 36 | [Rules read day first; phone results are cards](#36-rules-read-day-first-phone-results-are-cards) | 2026-12-16 | Accepted |
| 37 | [Streamlit is removed before the three-night trial](#37-streamlit-is-removed-before-the-three-night-trial) | 2026-12-16 | Accepted |
| 38 | [Rate limits count the real visitor address behind Cloudflare](#38-rate-limits-count-the-real-visitor-address-behind-cloudflare) | 2026-12-17 | Accepted |
| 39 | [P4: records and history in files, RS Rating as a field, Chartink waits for the owner](#39-p4-records-and-history-in-files-rs-rating-as-a-field-chartink-waits-for-the-owner) | 2026-12-17 | Accepted |
| 40 | [The history table: the API computes it on demand and stores nothing](#40-the-history-table-the-api-computes-it-on-demand-and-stores-nothing) | 2026-12-17 | Accepted |
| 41 | [The backtester: two stages, a ten-year price file, run from the command line, view on the web](#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web) | 2026-12-17 | Accepted |
| 42 | [Public landing, scoped user data, Google OAuth, and backtester upgrades](#42-public-landing-scoped-user-data-google-oauth-and-backtester-upgrades) | 2026-12-22 | Accepted |

---

## 1. Official NSE files only, every calendar day probed

**Context.** The first data set missed NSE's weekend special sessions, kept 197 fake sessions (on
holidays NSE serves the previous day's file) and guessed split factors from price jumps. An audit
on 19 Nov 2026 found it unsafe.
**Decision.** Rebuild from official NSE files only. Probe every calendar day; reject a file whose
inside date differs from the requested date; never cache a 404 from the last 3 days as a holiday.
**Consequences.** One polite download helper (`nse_files.py`); about 2,490 trading dates from
2016-11-21. The rules are listed in ARCHITECTURE section 5 and the `nse-data-integrity` skill.
(D-series, PRs #73 to #88.)

## 2. Raw prices are immutable; every regular series is kept

**Context.** A stored "universe" of chosen stocks created survivorship bias and broke when stocks
moved series.
**Decision.** Load every regular series (EQ, BE, BZ, SM, ST), delisted stocks included. Raw prices
are never modified and price history is never deleted. No stored universe: filters are applied when
reading.
**Consequences.** Every backtest result carries a `survivorship_biased` flag until a per-date
tradable universe exists.

## 3. Fund units are not loaded

**Context.** ETF and fund-unit splits are not in NSE's corporate-actions feed, so their prices can
never be adjusted correctly.
**Decision.** Securities with an ISIN starting `INF` are not loaded anywhere (PR #146).
**Consequences.** 352,872 fund rows were removed once, after a backup; ingestion skips them.

## 4. Adjustment factors only from official corporate actions and reviewed overrides

**Context.** Factors guessed from price jumps mixed real events with news moves.
**Decision.** Factors come only from NSE's official corporate-actions lists (main board and SME,
both needed: SME actions are in a separate list) and from `config/adjustment_overrides.csv`, whose
row wins. Unexplained jumps and gaps are reported, never changed.
**Consequences.** Missing official events are found through the gap flags (decision 9) and added as
reviewed overrides (for example the JSLL 5:1 split, PR #184).

## 5. Adjusted prices are computed, never stored

**Context.** Stored adjusted columns went stale whenever a new event arrived and doubled the table.
**Decision.** Adjusted prices are computed from raw prices and the applied events (`adj_factors`)
when the indicator cache is built (PRs #151, #152; backward cumulative factors, the industry
standard).
**Consequences.** A new event takes effect at the next cache build; the stored `adj_*` columns were
dropped (migration 012).

## 6. Rights issues use NSE's formula, all of them

**Context.** Rights issues change the fair price on the ex-date; NSE adjusts its F&O prices with a
published formula.
**Decision.** Every rights issue uses that formula: P = close before ex-date, S = face value +
premium, E = (P - S) x A / (A + B), factor = (P - E) / P. Unclear terms stay "needs review" (PR
#147); the last two exceptions were removed (PR #186).
**Consequences.** A few stocks where the market did not move to the theoretical price keep NSE's
factor anyway; one consistent rule beats case-by-case matching.

## 7. Demergers are adjusted through reviewed overrides

**Context.** NSE's lists carry no factor for demergers, so 96 demergers showed fake 20-95% falls.
**Decision.** Each demerger gets an override, checked against record dates: NSE's special pre-open
price over the last close; where price discovery failed, the first close after a circuit-locked
repricing, or the ex-day close (PR #185).
**Consequences.** A few cases are deliberately not adjusted (a court-stayed demerger, conflicting
dates, a cancelled record date); they are listed in `reports/adj_continuity.csv`.

## 8. Dividends are not adjusted

**Context.** Adjusting for dividends changes every older price slightly and hides cash income.
**Decision.** Prices are adjusted for capital events only (splits, bonuses, rights, demergers,
consolidations). The backtester will credit dividends as cash (issue #183).
**Consequences.** Special dividends large enough to look like a capital event are handled as
reviewed overrides.

## 9. 20% overnight gaps are flagged and asked to NSE by symbol

**Context.** NSE's date-window download misses actions that have only a record date.
**Decision.** An open 20% or more away from the previous close is flagged, and the symbol is looked
up in NSE's per-symbol list; the result is stored with a status in `jump_flags` (PR #150). 20% was
chosen because lower thresholds flood the list (1-6% real events) while 20% finds about 94% of
them with about 32 lookups a year.
**Consequences.** Step 6 of `--update`; gaps NSE cannot explain stay listed, never changed.

## 10. Renamed stocks are one series in the cache

**Context.** A rename split one company's history in two, so SMA-200 and 52-week windows restarted.
**Decision.** Raw `daily_prices.symbol` keeps the traded name; the cache build joins former names
into the current one when the ISIN issuer code (first 7 characters) matches
(`join_renamed_stocks`).
**Consequences.** Mergers and demergers are not renames. A rename whose names traded years apart
joins with a long gap, like a suspension.

## 11. One function per indicator, custom numbers through a resolver

**Context.** Fixed-name helpers (`sma_50`, `sma_200`) multiplied with every new number.
**Decision.** One function per indicator with its defaults in the signature
(`sma(df, length=20, source="close")`). Every window is `length`, every column choice is `source`,
multi-output indicators take `output=`. Custom numbers and "N days ago" pass through the resolver;
an operand may itself be an indicator. One window helper for N-day highs, lows and averages; day
pickers for past values.
**Consequences.** A Chartink-style builder can offer any length, source and offset without new
code.

## 12. Cache only 15 indicators; compute the rest on demand

**Context.** A wide cache (74 columns, 15 unused) cost memory and rebuild time.
**Decision.** The cache holds the price columns plus 15 indicators (`PRECOMPUTED_INDICATORS`); the
252-day high and low are stored as the prior-day versions, because a window that includes today can
never be broken by today's close. Everything else is computed on demand and never written.
**Consequences.** Bump `INDICATORS_SCHEMA_VERSION` whenever the stored columns or formulas change.

## 13. No prebuilt screeners: user-built condition trees

**Context.** Twenty prebuilt screeners each hard-coded their numbers and logic.
**Decision.** All prebuilt screeners were deleted (CL-24B). A condition is a JSON tree of parts,
checked when loaded, with no `eval`; strategies take a condition tree as their entry (CL-24C).
**Consequences.** The UI's future job is a condition builder; the tree JSON is the API format.

## 14. Chartink-style definitions for volume and 52-week ranges

**Context.** Results should match the maintainer's own Chartink scans.
**Decision.** "Volume spike" compares today's volume with the 20-day average **as of yesterday**
(multiplier 1.5); length, offset and multiplier are parameters. 52-week windows are strict: no
value until 252 trading days exist.
**Consequences.** The acceptance scan (ENGINE_REFERENCE) uses these definitions.

## 15. The 52-week cross-check uses NSE's own definition

**Context.** The independent check against NSE's 52-week file is only meaningful with NSE's
calendar-based window.
**Decision.** `--crosscheck-52w` uses a 366-calendar-day window ending the day before the file date
(98.5% agreement, against 94.8% when the file day is included), printed in the report header.
**Consequences.** It is a check of the data, not the definition the conditions use (decision 14).

## 16. Backtest rules are locked

**Context.** Backtests that peek at the future or ignore costs look better than reality.
**Decision.** Signal at the close of `t`, fill at the open of `t+1`; stop and target in the same bar
means the stop was hit first; gaps through a stop exit at the open; costs and slippage always on
(Zerodha rates, 10 bps slippage; a missing `costs.json` is an error); every random process seeded;
every shift and rolling window inside one stock, with a test. ATR uses Wilder smoothing.
**Consequences.** These rules are in CLAUDE.md "Rules that must not change".

## 17. `--update` also tries today's file

**Context.** Waiting a day for every file delays the data by a day.
**Decision.** `--update` and `--load-prices` try today's Bhavcopy; a 404 is not remembered as a
holiday (decision 1), so a late file is picked up at the next run.
**Consequences.** Running the update in the evening gives same-day data.

## 18. The cache is built in batches of stocks

**Context.** Building the 2-year cache for all stocks in one table needed about 1 GB, too much for
the server (issue #166).
**Decision.** The cache is built 50 stocks at a time (`CACHE_BUILD_BATCH_SYMBOLS`), written as
parts and swapped in atomically (PR #174); a failed build stops the command with exit 1.
**Consequences.** Peak memory about 360 MB; the cache is identical to a one-go build.

## 19. Readers never write real data

**Context.** A dashboard that can write data can damage it by accident.
**Decision.** The UI (and later the API) reads only the Parquet cache, never opens MySQL and may
not import `src.db`, `src.ingestion` or `src.etl`; a test enforces it. Review screens save
proposals to a separate folder; a person applies them.
**Consequences.** All writes go through the CLI and the nightly job.

## 20. Keep MySQL

**Context.** DuckDB over Parquet and PostgreSQL were considered for analytics and the small server.
**Decision.** Keep MySQL 8; the measured comparison was not run (task N-1).
**Consequences.** Alembic, the upsert layer and the MCP tools stay as they are. The question can be
reopened with measurements.

## 21. Separate database users per job

**Context.** The pipeline logged in as `root` (issue #173).
**Decision.** `nse_admin` (all rights on the one database) runs migrations through
`MYSQL_ADMIN_USER`; `nse_app` (rows only, no table changes) runs the pipeline; `nse_readonly` runs
backups and read-only checks (PR #188).
**Consequences.** An unattended job cannot drop or alter tables.

## 22. Production runs on a small cloud VM

**Context.** The nightly update should not depend on the laptop.
**Decision.** An always-free Oracle Cloud VM (1 GB RAM, 4 GB swap) runs MySQL and the nightly job.
SSH keys only; MySQL local only, no binary log, 128 MB buffer pool. The laptop is for development
only; its database copy is retired once the server has proven itself.
**Consequences.** Everything on the server shares about 525 MB of free memory (ARCHITECTURE section
9).

## 23. One nightly run with dead-man and failure alerts

**Context.** A job that fails silently leaves stale data unnoticed.
**Decision.** `nse-nightly.timer` runs `scripts/nightly_update.sh` once a day at 23:59 IST:
`--update`, then `--data-health`. Success pings a dead-man check (healthchecks.io: it alerts when no
ping arrives, so a dead server is noticed too); a failure pings its `/fail` address and sends a
Telegram message; the job exits with the failed step's code.
**Consequences.** One run means no same-night retry; a late file is picked up the next night.

## 24. Backups stay on the server

**Context.** Backups are needed, and the laptop is no longer part of production.
**Decision.** Daily database dumps on the server (newest 5 kept), together with the two
`non_trading_days.json` files, without which a restore re-probes NSE for every past holiday.
**Consequences.** All copies share the server's disk; protection against losing the VM itself
(for example a provider volume backup) is a separate choice.

## 25. Streamlit for now, kept minimal

**Context.** The cleanup programme needed a working UI without spending time on it.
**Decision.** The Streamlit dashboard was made read-only and trimmed, not polished.
**Status.** Superseded by decision 26.

## 26. React + Vite static build over a FastAPI JSON API

**Context.** Streamlit is heavy for a 1 GB server and limited for charts and a condition builder.
**Decision.** A FastAPI JSON layer over the Parquet cache and saved conditions, and a React + Vite
(TypeScript) frontend with TradingView Lightweight Charts, built on the laptop and deployed as a
static build: no Node process runs on the server; FastAPI is the only API. Streamlit is removed
once the new frontend matches it. Design:
[frontend design](superpowers/specs/2026-12-09-frontend-design.md).
**Consequences.** The API follows decision 19 (read-only). Considered: Next.js static export (its
server features are off in static export; chosen first for marketability, dropped 2026-12-09).

## 27. Dashboard reachable through a public tunnel

**Context.** The dashboard should open from any device without a VPN.
**Decision.** A public HTTPS tunnel on the server in front of the web app, with no login (superseded in part by [decision 35](#35-the-api-and-the-web-app-run-next-to-streamlit-behind-one-nginx-login): one nginx login); the SSH
tunnel stays the fallback. Accepted risk: the data is market data and the app is read-only.
**Consequences.** Anything that can be expensive (a scan) runs one at a time with a time limit. The
web app no longer stops during the nightly job: both run together under memory limits
([decision 32](#32-the-server-is-tuned-for-1-gb-of-ram)). A scan on the page stops after
`SCAN_TIME_LIMIT_SECONDS` (120 s, never below 60; saved scans take 6–14 s), checked between batches
with no threads or signals; a stopped scan shows a message and is never remembered. Scans over
every day (CLI, backtests) have no limit.

## 28. Agents never merge; one task, one branch, one PR

**Decision.** Agents implement on task branches and open pull requests; only the maintainer merges.
Conventional Commits; one task, one branch, one PR; never commit on `main`.
**Consequences.** The rules and the PR format are in CLAUDE.md.

## 29. Offline tests that move with the code

**Decision.** Tests run offline (SQLite, `tmp_path`, no network) with real column types. Every bug
fix gets a regression test that fails first. When code is deleted, its tests go in the same PR;
tests of rules that stay are never weakened.
**Consequences.** A session guard fails the run if a test touches real files.

## 30. A scanner-first page that streams the cache

**Context.** The server has 1 GB of RAM. The old Dashboard read the whole 1.33 million-row cache and
computed eight indicators for every stock-day to show one day: about 88 s and 516 MB per cold load,
paged in from swap. Conditions must stay free to use any indicator with any numbers.
**Decision.** The Dashboard is replaced by a scanner page that reads nothing until a scan runs. A
scan evaluates the condition one Parquet row group (about 50 whole stocks) at a time and keeps only
the matches (`src/conditions/scan.py`); every look-back works inside one stock, so the answer equals
one table of every stock. No chart for now. Results are remembered until the cache file changes,
and scans run one at a time.
**Consequences.** Nothing is precomputed for the page. The FastAPI layer of decision 26 can call
the same `scan`. Backtests and parameter sweeps should stream batches the same way.

## 31. A one-day scan reads only the history it needs

**Context.** After decision 30 a scan took 13–28 s on the server, almost all of it computing
indicators over every cached row (about 490 per stock) to keep one day.
**Decision.** `src/conditions/history.py` works out, for any condition, how many of a stock's newest
rows give the same answer on the newest day; a one-day scan reads only those (up to the day).
Windows (SMA, WMA, max/min, days ago, crosses) are exact. EMA, RSI, ATR and MACD remember all
history with fading weights, so they get enough rows that everything older weighs less than
`SCAN_HISTORY_TOLERANCE` (1e-10 of the value): EMA 20 needs 230 rows, RSI 9 about 200, EMA 200 more
than the cache holds (it reads everything). An indicator `history.py` does not know reads the whole
history, and a test fails until it is listed. Scans over every day (`on_day=None`) are unchanged.
**Consequences.** Results equal the whole-history answer to about 10 significant digits (the tests
allow 1e-9); a value exactly on a threshold could in theory flip. Rejected alternatives: reading the
cached indicator columns (they cover only the fixed periods and add I/O), and a faster EWM (a
vectorised version was bit-identical but slower than pandas' groupby on these batch sizes).

## 32. The server is tuned for 1 GB of RAM

**Context.** The server has 951 MB of usable RAM and a 4 GB swapfile on a network block volume, so
every page swapped back in waits on the network. The nightly job peaks near 700 MB, MySQL used about
225 MB with a 128 MB buffer pool, and a restart of the page left nginx answering 502 for over a
minute while Streamlit waited for open sessions.
**Decision.** (9 Dec 2026) Compressed swap in RAM first (zram, half the RAM, lz4, priority 100) with
swap settings that suit it (swappiness 100, page-cluster 0, watermark scale 125, cache pressure 50);
MySQL's buffer pool at 64 MB (MySQL is busy only during the nightly job); the page protected from
reclaim up to 150 MB, slowed above 400 MB and restarted at 650 MB, with a 10 s stop limit; the
nightly job at lower CPU and disk priority with no memory cap; `MALLOC_ARENA_MAX=2` and Arrow's
system allocator for both; gzip in nginx for the page's scripts. Every file is kept in `deploy/`.
**Consequences.** zram held about 120 MB of swapped memory in 30 MB on the first day; MySQL uses
about 70 MB; a deploy costs about 15 s of downtime; the page's main script is 136 KB instead of
443 KB. The page no longer has to stop during the nightly job (the old memory-budget rule). The
nightly job's memory cap proposed in the audit (550 MB) was rejected: it would throttle a job that
needs 700 MB. A reboot test on 9 Dec 2026 proved that the files load at boot. On 10 Dec 2026
MySQL's `net_write_timeout` went from 60 s to 600 s: the low-priority nightly job paused in swap
for over a minute mid-read and MySQL dropped it (#195).
**Measured with the API (16 Dec 2026, Phase 2 of the deploy plan).** `nse-api` started by hand on
127.0.0.1:8000, not enabled, Streamlit idle, no nightly running. Idle 15 s after a restart: 227 MB
(peak 239 MB). One library scan over 3415 stocks: 8.7 s alone, 11.4 s in the concurrency test, cgroup peak 312 MB
(limit `MemoryHigh` 400 MB); a second scan 1.5 s later got 429 with `Retry-After: 5` at once. A stock with the
largest history (`days=2600`): 2.8 s, 70 KB, peak 295 MB, memory fell back to 76 MB afterwards. Available memory
stayed between 388 and 480 MB with Streamlit idle. Not measured: API and Streamlit busy at the same time
(Streamlit has peaked at 271 MB), so Phase 4 watches `MemoryPeak` of both and `free -m`.

## 33. Web app foundations: CI job, pins and browser storage
**Context.** PR D builds the first part of the web app (plan 2) on a server that must never run Node.
**Decision.** (11 Dec 2026) (1) The `web` CI job lives in `.github/workflows/python-app.yml` (there is no
`ci.yml`): Node 22, `npm ci`, lint, typecheck, test, build. (2) Every package is pinned exactly
(`save-exact`); TypeScript stays on 5.9.3 and ESLint on 9.39.5 because `typescript-eslint`,
`openapi-typescript` and `jsx-a11y` do not support the newer majors yet. (3) shadcn's own `cn` package
replaces `clsx` + `tailwind-merge`, and `shadcn` is a runtime dependency because `index.css` imports
`shadcn/tailwind.css`; `next-themes` is present only because the generated sonner wrapper imports it.
(4) `parseTree` checks shape only (the backend stays the authority on meaning); the importer requires a
rule or group at the top. (5) Browser storage is `localStorage` (`nse.myScans.v1`, `nse.watchlist.v1`,
`version: 1`): corrupt or partly valid data is copied once to `<key>.broken` before the first save; a
different version is never overwritten (changes stay in memory); limits are 1 MB per import, 500 scans
per backup, 200 watchlist symbols. (6) A library scan the app cannot read is counted and hidden with a
message; My scan rules are fetched when a card is expanded, so search covers name and description only.
**Consequences.** Later PRs reuse the model and stores unchanged; a stricter parser later cannot destroy
saved scans silently (the `.broken` copy); the inline theme script in `index.html` needs a hash if plan 3
adds a Content-Security-Policy.

## 34. Rule builder: edits, router and limits

**Decision.** (1) One edit path: every change to a scan is a pure function on the tree, applied by the
Screener, which also copies a library scan on the first edit and keeps undo history; the browser still
never evaluates a condition and posts the tree unchanged. (2) Notes use the engine's own `note` key
(compare and group only, 200 characters, ignored by the cache key). (3) Reordering uses a Move up /
Move down menu, not pointer dragging (keyboard and touch first). (4) The app uses a data router
(`createBrowserRouter`) so `useBlocker` can ask Save / Discard / Stay; "unsaved" means a browser-storage
write failed, because edits otherwise save at once. `UNSAFE_DataRouterContext` is the only way in
React Router 7.18.7 to tell a data router from a plain one; re-check it when upgrading. (5) A failed
live check counts as ok (quiet notice): the server stays the authority and Run reports its own error.
(6) `axe-core` 4.14.1 is a pinned dev dependency used directly (jest-axe only wraps it); colour contrast
and landmarks are not machine-checked in jsdom. (7) Known limits: window, math and function operands
are read-only text, no UI to set a group label, a scan whose top part is a single rule has no "+".
**Consequences.** Later work (stock drawer, watchlist) reuses the edit path and limits; trees the UI
can build but the engine refuses (for example "at least two" with one rule) come back as check errors
shown under the rule and block Run.


## 35. The API and the web app run next to Streamlit behind one nginx login

**Context.** Decision 27 accepted a public tunnel with no login. The API (decision 26) can run a scan of up to 120 s, so open access is no longer acceptable, and the owner asked for a login (16 Dec 2026). The server has 1 GB of RAM (decision 32).
**Decision.** (1) One HTTP Basic login in nginx, over HTTPS, at `server` level: it covers the web app, `/api/` and Streamlit together, needs no change in Python or React, and works with `fetch` and Streamlit's WebSocket. The password file (`/etc/nginx/.htpasswd-nse`, bcrypt) is created by the owner on the server and never enters the repository, CI or an agent session. Only `/robots.txt` is open. An app-level login (sessions, a login page) is left for later, if one shared login stops being enough. (2) `nse-api.service` (uvicorn, one worker, `127.0.0.1:8000`, user `nse`) has exactly the memory limits of `nse-dashboard` (decision 32), checked by a test. (3) nginx serves `web/dist` from `/srv/nse-web/current` (a symlink to a release folder installed by `scripts/deploy_web.sh`; the last 3 releases are kept, rollback re-points the symlink), proxies `/api/` with a 150 s read timeout (above the 120 s scan limit), rate-limits `/api/scan` and `/api/explain` to 1 request/s, and keeps `index.html` uncached and hashed assets immutable. (4) Streamlit moves to `/classic/` (`--server.baseUrlPath classic`) on the same host until it is removed. (5) The built app reaches the server as the `web-dist` CI artifact (no Node on the server).
**Consequences.** Decision 27's "no login" is superseded; the SSH tunnel stays the fallback. `deploy/` holds the unit, the nginx example, the scripts and the steps; nothing is deployed by this decision. Each server phase of `docs/superpowers/plans/2026-12-16-deploy.md` still needs the owner's go-ahead. The API's real memory on the production cache is not yet measured (Phase 2).

## 36. Rules read day first; phone results are cards
**Context.** The owner used the live app on a phone and found rules confusing: the day came last (`SMA Close 200 today`) and long rules ran past the screen edge; the results table was too wide.
**Decision.** (16 Dec 2026) (1) A rule operand is shown as day, then subject: `Daily` for `days_ago` 0 or missing, `N day ago` otherwise, always singular (the owner's wording), and an indicator as `NAME(source, params)`. Only the editable words changed: the grey sentence and the read-only parts keep "N days ago". (2) Below 640 px the Screener shows result cards instead of the table; the table stays on wider screens. Cards reuse the table's rows, so sort, search and the filters are one implementation. (3) The owner chose these two phone fixes out of four; moving the row actions into a menu and spacing for the bottom bar were not chosen (only the cards keep their own bottom padding so "Show more" is never hidden).
**Consequences.** Cards start numeric sorts descending while the table's header starts ascending. The wrapping rules are verified by class tests only; a real phone check is still owed. The result list on a phone keeps at most 100 cards in the page.

## 37. Streamlit is removed before the three-night trial

**Context.** Plan 3 kept Streamlit at `/classic/` for three nights (phase 4) in case the web app was not enough. The owner reviewed the new app on the live site and on a phone (16 Dec 2026) and asked to drop Streamlit completely.
**Decision.** (16 Dec 2026) (1) Remove `ui/`, `.streamlit/`, `scripts/run_app.sh`, the UI tests, the `nse-dashboard` unit and the `/classic/` route, and the `streamlit` and `plotly` pins (plotly was used only by `ui/`). (2) The API keeps the memory limits it copied from the dashboard (decision 32); they now stand on their own in `nse-api.service.d`. (3) The server steps (stop and disable the unit, take the `/classic/` blocks out of nginx, uninstall the two packages) are the owner's, listed in `deploy/README.md`.
**Consequences.** The ~270 MB that Streamlit used at peak is free for the API and the nightly job. The nightly job does not depend on Streamlit. Rolling back means checking out the commit before this change and restoring the unit and nginx blocks from git. The first nights with only the API on the box are still unmeasured, so the nightly memory peak is the number to watch.

## 38. Rate limits count the real visitor address behind Cloudflare

**Context.** The site is behind Cloudflare, so nginx sees Cloudflare's addresses. The two rate limits (`nse_page` 10 r/s, `nse_scan` 1 r/s) are per address, so all visitors shared one counter: a second person's scan could be refused because of the first.
**Decision.** (17 Dec 2026) (1) `deploy/nginx/cloudflare-real-ip.conf` lists Cloudflare's published IPv4 and IPv6 ranges as `set_real_ip_from` and sets `real_ip_header CF-Connecting-IP`; the site file includes it. (2) The header is trusted only from those ranges, so a visitor who reaches the server another way cannot pick their own address. (3) A test checks the ranges parse, none is wider than Cloudflare's own (/13 for IPv4, /29 for IPv6), and the header is not `X-Forwarded-For`. (4) The ranges are copied, not fetched by a job: they change rarely, and a job that rewrites nginx config would be a new moving part.
**Consequences.** Real addresses appear in nginx's access log and in the limits. If Cloudflare adds a range, visitors from it are counted as that Cloudflare address until the file is updated (the limits still work, only shared). The file is not on the server until the owner copies it and reloads nginx.

## 39. P4: records and history in files, RS Rating as a field, Chartink waits for the owner

**Context.** The roadmap's P4 row named five things (history backend, run-parameter recording, Chartink reconciliation, look-ahead and determinism tests, RS Rating and more benchmarks) with no design. The owner asked for all of them (17 Dec 2026) and had not yet answered four questions (index list, export layout, acceptance scan, RS weights), so the plan's defaults were used.
**Decision.** (1) Run records are JSON files in `data/runs/`, one per run, with an id made from the rules, data date, code version and indicator schema; match history is one Parquet file per condition in `data/history/`. Both are written by the command line (`python -m src.history.cli`), never by the API: decision 19 stands and no table or database grant is added. (2) The history is one `scan()` pass that keeps `symbol` and `date` of the matches of the last N trading days (`since` and `keep` options), at most 250 days. (3) RS Rating is a condition `field` named `rs_rating`, not a new node type: score = 0.4 x 63-day + 0.2 x 126 + 0.2 x 189 + 0.2 x 252-day return inside each stock's own rows, rating = rank among the day's scored `EQ` stocks scaled to 1 to 99, none on a day with fewer than 100 scored stocks; the cache build writes `rs_rating.parquet` and a scan attaches it only when a condition reads it. The API accepts it; the web catalog hid it until the web app's own field list had it (17 Dec 2026 follow-up: both now list it). (4) Five more indices (NEXT 50, 200, MIDCAP 100, SMALLCAP 100, TOTAL MARKET) and `--benchmarks --refetch` to fill their history. (5) The Chartink comparison compares only days Chartink gave, lists Chartink stocks we have no rows for separately, and marks a difference that follows a corporate action in the 60 days before; the owner judges the result.
**Consequences.** A scan that uses `rs_rating` before the first cache refresh after this change stops with "RS Rating is not built yet". The first nightly after the merge builds the file (measured on synthetic data of real size: 7 s, 259 MB peak; not yet measured on the real cache). The ten-year index backfill is a separate, owner-run command. Nothing is scheduled: no nightly step runs a history. Saved JSON that uses `rs_rating` would need a migration if it ever becomes its own node type. The Chartink check is built but not run on real exports.

## 40. The history table: the API computes it on demand and stores nothing

**Context.** The owner wanted to see which stocks a scan matched on each of the last days (a stock-by-day grid) on the scanner page (17 Dec 2026). Saved scans live in the browser, so the server cannot precompute them for any rule set but the three library ones, and decision 39 keeps history files for the command line.
**Decision.** (1) `POST /api/history` takes the rules being edited, a day count and the selected series, runs the existing one-pass match history (`history_matches`, a `scan()` with `since` and `keep`) behind the same one-at-a-time lock, time limit and answer memory as `POST /api/scan`, and returns the grid as plain data. Nothing is written and the nightly job is unchanged (decision 19 stands). (2) Caps: 1 to 120 days (default 20; the command line keeps 250), at most 500 stock rows; the per-day counts stay the true counts when rows are cut, and the answer says `truncated`. (3) The server filters by the selected series before it counts and cuts; the minimum market cap box is not applied, and the page says so. (4) The page offers 10, 20 and 60 days and runs only when the button is pressed.
**Consequences.** Opening a grid costs a scan-sized run (measured on the real cache, as a separate process: 4.7 to 13.8 s, 208 to 258 MB peak resident memory including Python and pandas; `nse-api`'s own `MemoryPeak` while serving one was not measured). A repeat with the same rules, days, series and cache is answered from memory. A rule that matches almost everything shows only its 500 most persistent stocks.

## 41. The backtester: two stages, a ten-year price file, run from the command line, view on the web

**Context.** ROADMAP P5 asked for signals to trades to an equity curve under the locked rules (decision 16), dividends as cash (issue #183) and the cost rates recorded per run (issue #140). The server has 1 GB of RAM, and the indicator cache keeps only two years, too little for 252-day indicators (17 Dec 2026). The owner asked for the engine and a results page, and for every series to be tradable.
**Decision.** (1) **A separate ten-year price file**, `data/processed/backtest_prices.parquet` (adjusted prices of every stock, price columns only), built on request by `run_pipeline.py --backtest-prices`, never by the nightly job; the engine computes indicators from it with the calculators the cache used (a test checks the signals are the same). (2) **Two stages.** Stage A (`candidates.py`) streams the file a batch of whole stocks at a time and walks every entry signal to its exit using only that stock's own bars (`simulate.py`); a trade's end never depends on the portfolio. Stage B (`portfolio.py`) takes or skips the candidates in entry order, then `equity_curve` marks the taken trades to the closes of those stocks only. (3) **Locked rules in code:** the fill is the next open; the stop, target and R use that raw open; each bar from the entry bar on checks the open against the stop (a gap exits at the open), then the low against the stop, then the open and the high against the target, so a bar that reaches both is a stop; the trailing stop and the break-even move are updated at each close from the highs up to that bar and apply from the next bar; time exits and exit rules fill at the next open; data ending while open exits at the last close (`end_of_data`); `support` stops and `resistance` targets are refused (no price level). (4) **Portfolio:** one position per stock; `max_positions`; total risk (heat, measured at the initial stops) against `max_portfolio_heat_percent`; shares from `position_size` on the slipped fill price, cut to the cash left; sizing equity is cash plus the cost of the open positions; candidates on one day are taken by turnover on the signal day (highest first), then symbol; an exit at the open (time, rule, gap) frees its slot, cash and stock for that day's entries, an intraday exit for the next day. (5) **Dividends:** credited in cash when `entry_date < ex_date <= exit_date`, no tax on them; amounts are read from NSE's text, and bond interest and REIT/InvIT distributions that carry the `DIVIDEND` type are ignored, never credited; unreadable rows are counted in the run record. The run reports price return and total return separately. (6) **All series are tradable** (the owner's answer), with `--series` to limit; slippage stays 10 bps for all. (7) **Runs are files** under `data/backtests/<run id>/` written only by the command line (`python -m src.backtest.cli`); the API reads them without importing the engine (decision 19) and the web app lists and draws them. There is no Run button. (8) **The run record** keeps the strategy and its `spec_hash`, the RESOLVED cost rates, the parameters, the price file token, the code and schema versions, `survivorship_biased` (always true), the skips of both stages and the summary; the run id names all of those, so the same inputs give the same id and byte-identical Parquet files. (9) Basic statistics only (trades, win rate, profit, costs, dividends, price and total return, max drawdown, average R and days held); CAGR, Sharpe, Sortino, expectancy and MAE/MFE are P7.
**Consequences.** A real backtest needs one slow build of the price file and a manual run per strategy. The default period starts at the 253rd trading day of the file. An RS Rating rule can only be true in the two years the RS file covers (a warning is logged). A condition that matches on more than `BACKTEST_MAX_SIGNALS` (300,000) stock-days stops with a message. Results stay survivorship-biased: there is no per-date tradable universe (ROADMAP risk 1). SME stocks (SM, ST) are charged the same 10 bps, which is optimistic for them; each trade keeps its series and the page can filter by it. Not measured on the real data when this was written: the price file's build time, size and memory, a real run's time and memory, and whether a real run's numbers look believable.

## 42. Public landing, scoped user data, Google OAuth, and backtester upgrades

**Context.** After Phase 1 went live on the server (`becfaca`), the owner finalized the plan for public launch, rule-builder polish, per-user scans/auth, and backtester upgrades ([master plan](superpowers/plans/2026-12-22-ui-auth-backtest-master-plan.md)). The first real CLI backtest (`swing_momentum_2r`, run `d768bd7fd476`) also exposed the `AURUM` (Majesco) Dec 2020 `₹974` special-dividend bug caused by multiplying raw dividends by split-adjusted share counts.
**Decision.** (1) **Public shell and starter scans (Phases 5A–5B, 2):** Replace the desktop sidebar with a Chartink-style top bar, move `Dashboard` to `/dashboard`, add `Landing` (`/`) and `About` (`/about`), overhaul the rule builder in one pass (including `GroupNode` `negate` and `any_1..any_5` semantics), and add 3–4 generic starter scans in `strategies/public/` (refining decision 13 for generic examples only). (2) **Scoped user data (Phase 2):** Keep market tables strictly read-only to the API (decisions 19 and 21). Store auth and user state (`users`, `user_scans`, `user_watchlists`, and later `backtest_jobs`) in MySQL accessed solely through a dedicated scoped user `nse_web` with zero privileges on market tables. Remove `strategies/library/` from public `GET /api/scans` and seed the owner's 3 personal scans once into `user_scans` owned by `OWNER_EMAIL`. (3) **Google OAuth and cutover (Phase 3):** Use server-side Google OAuth 2.0 (PKCE + `state`, `HttpOnly` `Secure` `SameSite=Lax` cookie) to replace nginx `auth_basic` (superseding decision 35's Basic Auth only at Phase 3 cutover, never before Phase 2 finishes). Guests may browse public pages and run scans, but cannot save scans or access `/api/backtests*` (`401`). (4) **Backtester upgrades, Pair Trading and RS Line (Phase 7):** Refine decision 41 by scaling cash dividends with cumulative `adj_factor` and skipping extraordinary dividends already absorbed by `adj_factor` (plus `--no-dividends` / UI toggle), adding configurable sizing/compounding (`.5`/`.0` validated `step_ratio`), 1 partial exit rule with breakeven toggle and multi-leg costs, 27 metrics (8 top KPI cards + two metric tables), a 1-at-a-time MySQL `backtest_jobs` queue paused around the nightly window (`17:55–19:00 UTC`), a liquid `EQ` Pair Trading scan (`src/pairs/`), and `@iArpanK v1.3` RS Line.
**Consequences.** Execution order is strictly Phase 5A -> 5B -> 2 -> 3 -> 7, keeping nginx `auth_basic` enabled until Phase 3 cutover. All `web/` builds and tests continue to run off the 1 GB VM (Mac or GitHub CI `web-dist`). Confirmed for Phase 7A: `step_ratio` uses multiplicative thresholds for `step_ratio >= 1` (`capital * ratio`; e.g. `1.5` at `1.5x`, `2.0` at `2.0x`) and `capital * (1 + ratio)` for `step_ratio == 0.5` (`1.5x`).
