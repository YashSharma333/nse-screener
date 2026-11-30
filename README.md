# NSE Screener

[![CI](https://github.com/YashSharma333/nse-screener/actions/workflows/python-app.yml/badge.svg)](https://github.com/YashSharma333/nse-screener/actions/workflows/python-app.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

An end-of-day stock scanner, strategy engine and (later) backtester for the **National Stock
Exchange of India**. It downloads NSE's official daily files, keeps ten years of raw prices in
MySQL, computes split- and bonus-adjusted prices from NSE's official corporate actions, caches
indicators in a Parquet file and shows them on a read-only Streamlit dashboard. Scans are your own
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
| `src/etl/` | The daily routine (`daily_update.py`), adjustment events and adjusted prices, gap flags, the review list. |
| `src/db/` | Tables (`models.py`), sessions, the dialect-agnostic upsert, the indicator-cache build (`data_service.py`). |
| `src/computation/` | Indicators (one plain function each, any numbers) and the cache reader. |
| `src/conditions/`, `src/strategies/` | Condition trees (true or false per stock per day) and trading plans built on them. |
| `src/review/`, `ui/` | The review screen for adjustment disagreements and the Streamlit dashboard; the UI only reads the cache. |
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
MYSQL_USER=your_user
MYSQL_PASSWORD=your_password
MYSQL_DB=nse_screener
```

Create the tables, then load the history (the full first-build order is in
[docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md), section 3):

```bash
alembic upgrade head
python run_pipeline.py --load-prices
python run_pipeline.py --update
```

## Daily use

```bash
scripts/run_app.sh
```

It runs the daily update (`python run_pipeline.py --update`: 9 steps, stops at the first failure)
and then opens the dashboard at http://localhost:8501. `streamlit run ui/Dashboard.py` opens the
dashboard without updating. The dashboard never writes data and never opens MySQL.

## Commands

Every data operation is one flag of `run_pipeline.py`; `python run_pipeline.py --help` lists them.
Details, what each one changes and the safety rules: [docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md).

| Flag | What it does |
|---|---|
| `--update` | The daily routine: prices, market cap, securities and renames, corporate actions, bogus-session check, benchmarks, gap flags, indicator cache, review list. |
| `--load-prices` | Load official Bhavcopy prices (all regular series) for `--from` / `--to` (default 2016-11-21 to today). |
| `--load-mcap` | Fill market cap from NSE's PR bundles (from 2024-02-01). |
| `--download-corporate-actions` | Download NSE's corporate actions, symbol changes and listing master. |
| `--benchmarks` | Download the five NIFTY index closes for `--from` / `--to`. |
| `--refresh-cache` | Refresh the applied events and rebuild the indicator cache from MySQL. |
| `--adjustment-reports` | Write the review reports (applied events, unexplained jumps, big gaps). |
| `--check-jump-flags` | Flag 20% overnight gaps and ask NSE about them by symbol. |
| `--review-list` | Store NSE's 52-week file and list where adjusted prices need a look. |
| `--apply-review` | Copy the review screen's approved proposals into the overrides file and rebuild. |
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

## Documentation

| File | For |
|---|---|
| [docs/PROJECT_BLUEPRINT.md](docs/PROJECT_BLUEPRINT.md) | Goal, decisions, status and roadmap. |
| [docs/DATA_REFERENCE.md](docs/DATA_REFERENCE.md) | Tables, migrations, every command, NSE file formats, corporate actions, the cache. |
| [docs/ENGINE_REFERENCE.md](docs/ENGINE_REFERENCE.md) | Conditions and strategies. |
| [CLAUDE.md](CLAUDE.md) | The rules for AI coding agents (and humans). |

## Tools for AI agents

Agents follow [CLAUDE.md](CLAUDE.md) and the skills in `.claude/skills/`; `/pr-ready` opens a pull
request and never merges. [.mcp.json](.mcp.json) gives Claude Code a read-only MySQL server
(`mysql`), a write server limited to INSERT, UPDATE and DELETE (`mysql_write`) and `github`; their
credentials come from `.env` through `scripts/mcp_*.sh`. Other tools read [AGENTS.md](AGENTS.md),
which points to CLAUDE.md.
