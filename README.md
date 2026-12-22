# NSE Screener

[![CI](https://github.com/YashSharma333/nse-screener/actions/workflows/python-app.yml/badge.svg)](https://github.com/YashSharma333/nse-screener/actions/workflows/python-app.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

An end-of-day stock scanner, strategy engine and (later) backtester for the **National Stock
Exchange of India**. It downloads NSE's official daily files, keeps ten years of raw prices in
MySQL, computes split- and bonus-adjusted prices from NSE's official corporate actions, caches
indicators in a Parquet file and scans them through a read-only API and a web app. Scans are your own
**conditions** (prices, indicators with any numbers, index prices, math, comparisons, groups);
there are no prebuilt screeners. Long-only, delivery, no F&O.

## How it works

```
NSE files -> src/ingestion -> MySQL -> adjusted prices (computed, never stored)
          -> indicator cache (data/processed/indicators.parquet) -> conditions -> strategies -> ui
```

| Folder | What it holds |
|---|---|
| `src/ingestion/` | NSE downloads: Bhavcopy prices, PR-bundle market cap, the two listing files, renames, index closes, corporate actions, the 52-week file. `nse_files.py` is the one polite download helper. |
| `src/etl/` | The daily routine (`daily_update.py`), adjustment events and adjusted prices, gap flags. |
| `src/db/` | Tables (`models.py`), sessions, the dialect-agnostic upsert, the indicator-cache build (`data_service.py`). |
| `src/computation/` | Indicators (one plain function each, any numbers) and the cache reader. |
| `src/conditions/`, `src/strategies/` | Condition trees (true or false per stock per day) and trading plans built on them. |
| `api/`, `web/` | The read-only JSON API and the React web app; they only read the cache. |
| `scripts/` | Read-only checks (`data_health.py`, `verify_prices.py`, `crosscheck_52w.py`, `check_nse_reports.py`), the backup script and one-time tools. |
| `config/` | `settings.py` (every tunable number and path), `costs.json`, `adjustment_overrides.csv`. |

## Setup

```bash
git clone https://github.com/YashSharma333/nse-screener.git && cd nse-screener
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Create `.env` in the project folder (it is git-ignored; never commit it):

```bash
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=nse_app
MYSQL_PASSWORD=your_password
MYSQL_ADMIN_USER=nse_admin
MYSQL_ADMIN_PASSWORD=your_admin_password
MYSQL_DB=nse_screener
```

`.env.example` lists every setting, including the backup and MCP users and the nightly alerts.

### Database users

Each job logs in with its own MySQL user and only the rights it needs, so a bug or a leaked
password in the unattended nightly run cannot change or drop tables.

| User | Rights on `nse_screener` | Used by | `.env` settings |
|---|---|---|---|
| `nse_admin` | ALL (tables, indexes, ALTER, DROP) | `alembic upgrade head` / `downgrade` | `MYSQL_ADMIN_USER`, `MYSQL_ADMIN_PASSWORD` |
| `nse_app` | SELECT, INSERT, UPDATE, DELETE | `run_pipeline.py`, `scripts/nightly_update.sh` | `MYSQL_USER`, `MYSQL_PASSWORD` |
| `nse_readonly` | SELECT | `scripts/backup_db.sh`, the `mysql` MCP server | `MYSQL_READONLY_USER`, `MYSQL_READONLY_PASSWORD` |
| `nse_agent` | SELECT, INSERT, UPDATE, DELETE | the `mysql_write` MCP server | `MYSQL_AGENT_USER`, `MYSQL_AGENT_PASSWORD` |
| `nse_web` | SELECT, INSERT, UPDATE, DELETE on `users`, `user_scans`, `user_watchlists` only | web auth/scans/watchlists (`scripts/provision_nse_web.sql`) | `MYSQL_WEB_USER`, `MYSQL_WEB_PASSWORD` |

Create them once as the MySQL root user (`mysql -u root -p`, or `sudo mysql` on Ubuntu). Make each
password with `openssl rand -hex 24`; use the host your MySQL accounts already use
(`SELECT user, host FROM mysql.user;`):

```sql
CREATE DATABASE IF NOT EXISTS nse_screener CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'nse_admin'@'localhost' IDENTIFIED BY 'ADMIN_PASSWORD';
GRANT ALL PRIVILEGES ON nse_screener.* TO 'nse_admin'@'localhost';
CREATE USER 'nse_app'@'localhost' IDENTIFIED BY 'APP_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.* TO 'nse_app'@'localhost';
CREATE USER 'nse_readonly'@'localhost' IDENTIFIED BY 'READONLY_PASSWORD';
GRANT SELECT ON nse_screener.* TO 'nse_readonly'@'localhost';
CREATE USER 'nse_agent'@'localhost' IDENTIFIED BY 'AGENT_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.* TO 'nse_agent'@'localhost';
```

Without `MYSQL_ADMIN_USER` the migrations use the `MYSQL_USER` login.

Create the tables (as `nse_admin`), then load the history (the full first-build order is in
[docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md), section 3):

```bash
alembic upgrade head
python run_pipeline.py --load-prices
python run_pipeline.py --update
```

Phase 2 adds `users`, `user_scans`, and `user_watchlists` (migration `014`, revision `a1b2c3d4e5f6`).
Provision the scoped `nse_web` user from `scripts/provision_nse_web.sql` (replace `WEB_PASSWORD`)
and seed the owner's 3 private scans into `user_scans`:

```bash
bash scripts/backup_db.sh
alembic upgrade head
python -m scripts.seed_owner_scans --dry-run
python -m scripts.seed_owner_scans
```

## Match history

`python -m src.history.cli run <saved condition or strategy .json> --days 60` scans the cache once and saves which
stocks a condition matched on each of the last 60 trading days (`data/history/<id>.parquet`) with a
run record (`data/runs/<run id>.json`: the rules, data date, code version and settings, so the result
can be reproduced). `python -m src.history.cli show <id>` prints the matches per day. At most 250 days.
`python -m src.history.cli compare <id> <Chartink exports> [--report]` lines the saved matches up with
your Chartink exports (a folder of `YYYY-MM-DD.csv` files with a `Symbol` column, or one CSV with `date`
and `Symbol`) and marks every difference that follows a split, bonus or consolidation in the 60 days
before; the exports stay outside the repository.

## Backtests

Build the ten-year price file once (`python run_pipeline.py --backtest-prices`, slow; the nightly job does not),
then:

```bash
python -m src.backtest.cli run swing_momentum_2r --capital 500000 --series EQ,BE --stcg
python -m src.backtest.cli list
python -m src.backtest.cli show <run id>
```

`python -m src.backtest.cli run <strategy .json | library id>` backtests a strategy under the locked rules
(signal at the close, fill at the next open, the stop wins a same-bar tie, gaps exit at the open, costs and
slippage always on, dividends credited as cash) and saves the run in `data/backtests/<run id>/` (`run.json`,
`trades.parquet`, `equity.parquet`). Options: `--start` and `--end` (dates, default from day 253 of the data to
the newest day), `--capital` (rupees, default 500000), `--series` (default every series), `--stcg` (take
short-term capital gains tax) and `--no-dividends` (exclude cash dividends for a price-only backtest).
`list` shows saved runs, `show <run id>` one run. Every run carries
`survivorship_biased`: there is no per-date list of tradable stocks yet.

## Daily use

```bash
python run_pipeline.py --update
```

It runs the daily update (8 steps, stops at the first failure). Scans run in the web app, which
talks to the read-only API (`uvicorn api.main:app --host 127.0.0.1 --port 8000`; the web app is
in `web/`, `npm run dev` there). Pick a saved scan or build rules, and press **Run**: the app lists the stocks that
match on the newest day. The API never writes data, never opens MySQL and reads nothing from the
cache until a scan runs. A scan that takes longer than `SCAN_TIME_LIMIT_SECONDS` (120 s, in
`config/settings.py`) is stopped with a message asking for a simpler condition.

On a server, `scripts/nightly_update.sh` runs the update and then `--data-health`, and exits with the
failed step's code. It pings `HEALTHCHECK_URL` (healthchecks.io) when all passed, and on a failure
pings `HEALTHCHECK_URL/fail` and sends a Telegram message (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
Empty settings are skipped.

The production server (1 GB of RAM) runs the nightly job and the scanner page behind nginx. Its
systemd units, memory settings, MySQL and nginx configuration, and how to deploy a merged pull
request are in [deploy/README.md](deploy/README.md).

### Developing on a laptop

Code on the laptop, run it on the laptop, and only deploy what fits the server. The page and the
scan engine need only the Parquet cache, not MySQL, so a copy of the server's cache is enough:

```bash
git status                       # keep any local work first: commit it on a branch
git checkout main && git pull
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
mkdir -p data/processed
for f in indicators.parquet indicators.meta.json benchmarks.parquet; do
  ssh <server> "sudo cat /home/nse/nse-screener/data/processed/$f" > "data/processed/$f"
done
uvicorn api.main:app --host 127.0.0.1 --port 8000   # the read-only API; docs at http://localhost:8000/api/docs
```

Refresh the copy after a nightly update when you need the newest day. A laptop is several times
faster and has far more memory than the server, so laptop timings do not carry over:

- **Memory is the limit that matters.** The page must stay under about 400 MB for the whole process
  (`MemoryHigh` in `deploy/`). Measure a change's peak with `/usr/bin/time -l` (macOS, "maximum
  resident set size") or `/usr/bin/time -v` (Linux), and stream the cache with
  `cache_reader.iter_stock_batches` instead of loading it whole.
- **Python:** the server runs 3.14 and CI runs 3.11 and 3.12; use the pinned `requirements.txt`.
- **Before merging** anything that reads more data or adds work to a scan, time it on the server
  against the real cache (a scan of a saved strategy takes about 6–14 s there today).
- Work that needs MySQL (the pipeline, `--data-health`) runs against a restored server backup
  (`~/nse-backups` on the server) or on the server itself.

## Commands

Every data operation is one flag of `run_pipeline.py`; `python run_pipeline.py --help` lists them.
Details, what each one changes and the safety rules: [docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md).

| Flag | What it does |
|---|---|
| `--update` | The daily routine: prices, market cap, securities and renames, corporate actions, bogus-session check, benchmarks, gap flags, indicator cache. |
| `--load-prices` | Load official Bhavcopy prices (all regular series) for `--from` / `--to` (default 2016-11-21 to today). |
| `--load-mcap` | Fill market cap from NSE's PR bundles (from 2024-02-01). |
| `--download-corporate-actions` | Download NSE's corporate actions, symbol changes and listing master. |
| `--benchmarks` | Download the ten NIFTY index closes (50, Next 50, 100, 200, 500, Midcap 100, Midcap 150, Smallcap 100, Smallcap 250, Total Market) for `--from` / `--to`. |
| `--refetch` | With `--benchmarks`: download every day again instead of using the day cache (once, to fill the history of newly added indices). |
| `--refresh-cache` | Refresh the applied events and rebuild the indicator cache from MySQL. |
| `--backtest-prices` | Build the ten-year price file backtests read (`data/processed/backtest_prices.parquet`: adjusted prices of every stock, base columns only) from MySQL. Slow and rare; the nightly job does not run it. |
| `--adjustment-reports` | Write the review reports (applied events, unexplained jumps, big gaps). |
| `--check-jump-flags` | Flag 20% overnight gaps and ask NSE about them by symbol. |
| `--data-health` | Read-only data checks; exit code 1 on any FAIL. |
| `--verify-prices` | Re-download ~48 dates from NSE and compare them with the database. |
| `--crosscheck-52w` | Compare adjusted prices with NSE's 52-week High/Low files. |

Strategies:

```bash
python -m src.strategies.cli list
python -m src.strategies.cli signals strategies/library/swing_volume_atr_trail.json
```

Before any write to the database: `bash scripts/backup_db.sh` (compressed dump to `~/nse-backups`,
keeps 5).

## Tests

```bash
MYSQL_HOST=127.0.0.1 MYSQL_PORT=1 pytest -q
ruff check . && ruff format --check .
```

The suite runs offline on SQLite and temporary folders (coverage must stay at 70% or more). CI runs
it on Python 3.11 and 3.12, plus a MySQL job.

## Developing the web app

The web app (React, Vite, TypeScript, Tailwind CSS, shadcn/ui) lives in `web/`. It calls the
read-only API with relative `/api` URLs. The server never runs Node: the app is built elsewhere
and only `web/dist` is served.

```bash
export PATH=$HOME/.local/node/bin:$PATH   # Node 22 (or use nvm)
cd web && npm ci                          # install the exact pinned versions
uvicorn api.main:app --host 127.0.0.1 --port 8000   # in another shell: the API
npm run dev                               # http://localhost:5173, /api is proxied to port 8000
npm run lint && npm run typecheck && npm test && npm run build
npm run check:bundle                    # after the build: main chunk <= 250 kB gzipped, charts chunk loads on demand
```

After the API changes (a route, a field), refresh the generated types from the repo root and
commit both files; a test fails when `web/openapi.json` is out of date:

```bash
python -m scripts.dump_openapi            # writes web/openapi.json
cd web && npm run types                   # writes web/src/api/schema.d.ts
```

`npm run samples` copies the entry conditions of `strategies/library/*.json` into
`web/src/model/samples/` (rerun it when a library file changes; a test pins their part counts).
End-to-end test (Playwright, Chromium only): run `npx playwright install chromium` once (on Linux
add `--with-deps`, which needs root), then `npm run e2e` in `web/`. It starts the Vite dev server on
port 5179 and answers every `/api` call from `web/e2e/fixtures/*.json`, real API answers recorded
by `python -m scripts.record_e2e_fixtures` (rerun it after an API or strategy-library change; a
test fails when the files are out of date). **Memory:** Chromium needs roughly 300 MB of RAM on top of the
dev server, so do not run it on the 1 GB server next to the live page; use a laptop or CI.
Browser data lives in `localStorage` only (`nse.myScans.v1`, `nse.watchlist.v1`); Download all (backup)
on the Scans page exports My scans as one JSON file.

## Documentation

| File | For |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system works: data flow, modules, tables, cache, server. |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Status now and what comes next. |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why it is built this way (decision records). |
| [CHANGELOG.md](CHANGELOG.md) | What changed, by period and pull request. |
| [docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md) | Tables, migrations, every command, NSE file formats, corporate actions, the cache. |
| [docs/ENGINE_REFERENCE.md](docs/ENGINE_REFERENCE.md) | Conditions and strategies. |
| [CLAUDE.md](CLAUDE.md) | The rules for AI coding agents (and humans). |

## Tools for AI agents

Agents follow [CLAUDE.md](CLAUDE.md) and the skills in `.claude/skills/`; `/pr-ready` opens a pull
request and never merges. [.mcp.json](.mcp.json) gives Claude Code a read-only MySQL server
(`mysql`), a write server limited to INSERT, UPDATE and DELETE (`mysql_write`) and `github`; their
credentials come from `.env` through `scripts/mcp_*.sh`. Other tools read [AGENTS.md](AGENTS.md),
which points to CLAUDE.md.
