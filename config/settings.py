"""
Centralized project settings and logging configuration.
"""

import logging
import logging.handlers
import os
import sys
from datetime import date
from pathlib import Path

from src.computation.indicators.resolver import ind

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------
# Resolve the project root relative to this file (config/settings.py → ../)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOGS_DIR / "screener.log"

# ---------------------------------------------------------------------------
# Where output files live: ONE definition per folder (task D14)
# ---------------------------------------------------------------------------
# Code must read these as ``settings.REPORTS_DIR`` when a function runs (not copy them at
# import time). Then the tests can point every writer at a temporary folder by changing this
# one value, and no test can overwrite the owner's real reports.
# (Database backups are the only files outside the repo: ~/nse-backups, see
# scripts/backup_db.sh.)
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
# Raw benchmark index closes and the benchmark's own list of non-trading days.
BENCHMARK_CACHE_DIR: Path = PROJECT_ROOT / "data" / "raw" / "benchmark_cache"
BENCHMARK_NON_TRADING_DAYS_FILE: Path = BENCHMARK_CACHE_DIR / "non_trading_days.json"
# Days where NSE has no Bhavcopy (holidays), learned from 404s by the price loader.
PRICE_NON_TRADING_DAYS_FILE: Path = (
    PROJECT_ROOT / "data" / "raw" / "bhavcopy_cache" / "non_trading_days.json"
)
# The indicator cache. Its sidecar file is always the same name with ".meta.json"
# (``cache_path.with_suffix(".meta.json")``). The builder (src/db/data_service.py) writes it;
# the dashboard only reads it (src/computation/cache_reader.py).
INDICATORS_CACHE_PATH: Path = PROJECT_ROOT / "data" / "processed" / "indicators.parquet"
# Index closes (index_code, date, close) written by the cache build, so the read-only UI and the
# condition engine can use any stored index without opening MySQL.
BENCHMARKS_CACHE_PATH: Path = PROJECT_ROOT / "data" / "processed" / "benchmarks.parquet"
# RS Rating (1 to 99) of every EQ stock for every day with a score, written by the cache build.
RS_RATING_CACHE_PATH: Path = PROJECT_ROOT / "data" / "processed" / "rs_rating.parquet"
# Ten years of adjusted prices (base columns only) for backtests, built by `--backtest-prices`.
BACKTEST_PRICES_PATH: Path = PROJECT_ROOT / "data" / "processed" / "backtest_prices.parquet"
# A backtest stops when its entry condition is true on more stock-days than this (the candidate
# trades are held in memory); a condition that matches almost everything is a mistake.
BACKTEST_MAX_SIGNALS: int = 300_000
# Saved backtest runs: one folder per run (run.json, trades.parquet, equity.parquet).
BACKTESTS_DIR: Path = PROJECT_ROOT / "data" / "backtests"
# The first day a backtest may trade by default is this many trading days into the price file
# (the first day a 252-day indicator exists).
BACKTEST_WARMUP_BARS: int = 252
BACKTEST_DEFAULT_CAPITAL: float = 500_000.0
# Nightly update quiet window (UTC): the backtest queue worker pauses between these times.
BACKTEST_QUIET_START_UTC: tuple[int, int] = (17, 55)
BACKTEST_QUIET_END_UTC: tuple[int, int] = (19, 0)
BACKTEST_WORKER_POLL_SECONDS: int = 15
# One JSON file per scan run (what it used and found), written by the command line only.
RUNS_DIR: Path = PROJECT_ROOT / "data" / "runs"
# The matches of a scan on each of its last N days (one Parquet file per condition).
HISTORY_DIR: Path = PROJECT_ROOT / "data" / "history"
HISTORY_MAX_DAYS: int = 250
# Private strategy files (StrategySpec JSON): CLI tools and owner seeding only; never served
# publicly by GET /api/scans after Phase 2 scan separation.
STRATEGY_LIBRARY_DIR: Path = PROJECT_ROOT / "strategies" / "library"
# Generic public starter scans served by GET /api/scans (visible to guests and signed-in users).
STRATEGY_PUBLIC_DIR: Path = PROJECT_ROOT / "strategies" / "public"
# Owner account email (gets role='owner' in Phase 3 OAuth and owns seeded private scans).
OWNER_EMAIL: str = os.environ.get("OWNER_EMAIL", "yashvant333@gmail.com")
# Google OAuth 2.0 and session cookie settings (Phase 3; values live only in .env).
GOOGLE_CLIENT_ID: str = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET: str = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI: str = os.environ.get("GOOGLE_REDIRECT_URI", "")
SESSION_SECRET: str = os.environ.get("SESSION_SECRET", "")
SESSION_COOKIE_NAME: str = "nse_session"
OAUTH_STATE_COOKIE_NAME: str = "nse_oauth_state"
SESSION_MAX_AGE_SECONDS: int = 7 * 24 * 3600
OAUTH_STATE_MAX_AGE_SECONDS: int = 600
AUTH_COOKIE_SECURE: bool = os.environ.get("AUTH_COOKIE_SECURE", "1") != "0"
# Scoped MySQL credentials for user tables only (nse_web has zero market-table privileges).
MYSQL_WEB_USER: str = os.environ.get("MYSQL_WEB_USER", "nse_web")
MYSQL_WEB_PASSWORD: str = os.environ.get("MYSQL_WEB_PASSWORD", "")
# Rows read per batch when a scan streams the cache (whole stocks only, so a batch can be a
# little bigger). Measured on the server: 40,000 is ~15% faster than one row group (~19,000)
# and larger batches only add memory (each 100,000 rows add roughly 60 MB at a scan's peak).
CACHE_BATCH_ROWS: int = 40_000
# A one-day scan reads only the recent rows each part needs (src/conditions/history.py). EMA,
# RSI and ATR remember all history with fading weights; they get enough rows that the weight
# of everything older is below this share of the value (1e-10: the same answer to 10 digits).
SCAN_HISTORY_TOLERANCE: float = 1e-10

# RS Rating (decision 39): score = sum of weight x return over each window (trading days, in the
# stock's own rows); the 1 to 99 rating is the rank of the score among the EQ stocks of that day.
# A day with fewer scored stocks than the minimum gets no rating.
RS_RATING_WEIGHTS: tuple[tuple[int, float], ...] = ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))
RS_RATING_MIN_STOCKS: int = 100

# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------
# Longest label or note (characters) a rule or group in a condition tree may carry.
CONDITION_TEXT_MAX: int = 200

# ---------------------------------------------------------------------------
# Scanner (API)
# ---------------------------------------------------------------------------
# How many different scans the API remembers (each result is small: the matching rows
# only; one worst-case API answer is about 4 MB, so 16 entries are about 64 MB at most).
SCAN_CACHE_ENTRIES: int = 16
# At most this many "values the condition used" columns next to the matches.
SCAN_VALUE_COLUMNS_MAX: int = 8
# A scan on the page stops after this many seconds, checked between batches (decision 27), so one
# heavy custom condition cannot hold the one-at-a-time scan lock for long. Saved scans take
# 6-14 s on the server and up to about 25 s under load; EMA 200 reads the whole history (about
# 2x the rows). The CLI and scans over every day have no limit.
SCAN_TIME_LIMIT_SECONDS: float = 120
# The page never uses a limit below this, whatever SCAN_TIME_LIMIT_SECONDS says.
SCAN_TIME_LIMIT_MIN_SECONDS: float = 60
# Series ticked by default in the scanner's universe filter.
SCAN_DEFAULT_SERIES: tuple[str, ...] = ("EQ",)
# Readable name of each series code, shown by the API (/api/meta) in the universe filter.
SERIES_LABELS: dict[str, str] = {
    "EQ": "Equity",
    "BE": "Trade-to-trade (BE)",
    "BZ": "Trade-to-trade (BZ)",
    "SM": "SME",
    "ST": "SME (trade-for-trade)",
}
# /api/health reports "stale" when the data is more than this many calendar days old. Four days
# covers a weekend plus one market holiday.
API_STALE_DAYS: int = 4
# /api/conditions/check lists at most this many errors, so one broken tree gives a small answer.
API_CHECK_ERRORS_MAX: int = 20
# /api/stocks returns at most this many bars (about ten years of trading days); also caps what is
# remembered per stock.
API_HISTORY_DAYS_MAX: int = 2600
# The API remembers the detail of this many stocks (plain lists; measured at about 1.5 MB each for
# 2600 bars, so 16 stocks are about 24 MB at most).
API_STOCK_CACHE_ENTRIES: int = 16
# /api/stocks returns this many bars when the request gives no ``days`` (about one trading year).
API_STOCK_DAYS_DEFAULT: int = 250
# The API accepts symbols up to this long (the longest NSE symbol is about 10 characters).
API_SYMBOL_MAX_LENGTH: int = 20
# Retry-After (seconds) of the 429 answer sent while another scan is running.
API_BUSY_RETRY_SECONDS: int = 5
# The History view (POST /api/history): default and largest number of days, and the most stock rows.
API_HISTORY_GRID_DAYS_DEFAULT: int = 20
API_HISTORY_GRID_DAYS_MAX: int = 120
API_HISTORY_GRID_ROWS_MAX: int = 500
# GET /api/backtests/{id}/trades: the default and the largest page of trades.
API_BACKTEST_TRADES_DEFAULT: int = 100
API_BACKTEST_TRADES_MAX: int = 500
# Pair trading scanner (POST /api/pair-trading): capped for 1 GB RAM safety.
PAIR_UNIVERSE_DEFAULT: int = 100
PAIR_UNIVERSE_MAX: int = 200
PAIR_LOOKBACK_DEFAULT: int = 120
PAIR_LOOKBACK_MIN: int = 30
PAIR_LOOKBACK_MAX: int = 252
PAIR_MIN_OBS: int = 30
PAIR_RESULTS_DEFAULT: int = 50
PAIR_RESULTS_MAX: int = 200
# At most this many stock/explain loads read the cache at once (each cold load holds about 10-20 MB
# for a moment); more requests wait their turn instead of being refused.
API_STOCK_LOADS_MAX: int = 2
# /api/scan, /api/explain and /api/conditions/check refuse a condition with more than this many
# parts (objects in the JSON), counted before validation. The largest library strategy has 82 and
# a hand-built tree in the rule builder a few dozen; a scan keeps a number column per part in
# memory, so an unlimited tree could exhaust the 1 GB server.
API_CONDITION_NODES_MAX: int = 300
# Market cap is stored in rupees; the page asks for crores (1 crore = 10,000,000).
RUPEES_PER_CRORE: int = 10_000_000

# ---------------------------------------------------------------------------
# Logging configuration
# ---------------------------------------------------------------------------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 MB per file
LOG_BACKUP_COUNT = 3  # keep 3 rotated copies


# ---------------------------------------------------------------------------
# Indicator Computation & Cache Window Configuration
# ---------------------------------------------------------------------------
INDICATOR_HISTORY_YEARS: int = int(os.getenv("INDICATOR_HISTORY_YEARS", "2"))
INDICATOR_WARMUP_BARS: int = int(os.getenv("INDICATOR_WARMUP_BARS", "300"))
# The warm-up is never shorter than this, even if the environment asks for fewer bars:
# the longest cached indicator (the 200-day average and its slope) needs about this many.
INDICATOR_MIN_WARMUP_BARS: int = 300
# The index every relative-strength indicator is measured against.
BENCHMARK_INDEX_CODE: str = "NIFTY 500"

# The columns every cache row starts with (the price columns, no indicators).
CACHE_BASE_COLUMNS: list[str] = [
    "symbol",
    "date",
    "series",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "market_cap",
]

# The ONLY indicators saved in the cache (owner list, CL-25). Each column is named by the
# resolver (``spec.column``), for example ``sma_close_50``. Everything else is computed when it
# is asked for (``cache_reader.load_with_indicators``). The two 252-day columns are the
# PRIOR-day window: today's close can never break a window that includes today.
PRECOMPUTED_INDICATORS = [
    ind("sma", length=20),
    ind("sma", length=50),
    ind("sma", length=200),
    ind("ema", length=9),
    ind("ema", length=10),
    ind("ema", length=20),
    ind("ema", length=50),
    ind("ema", length=200),
    ind("bollinger_bands", output="upper"),
    ind("bollinger_bands", output="lower"),
    ind("sma", source="volume", length=20),
    ind("sma", source="volume", length=50),
    ind("rsi", length=14),
    ind("window", source="high", length=252, stat="max", days_ago=1),
    ind("window", source="low", length=252, stat="min", days_ago=1),
]


def setup_logging() -> None:
    """Configure the root logger with a file handler and a stdout handler.

    • File handler  → logs/screener.log  (rotating, 5 MB × 3 backups)
    • Stream handler → sys.stdout

    Call this once at application startup (e.g. in api/main.py).
    """
    # Ensure the logs directory exists
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger()
    root_logger.setLevel(LOG_LEVEL)

    # Avoid adding duplicate handlers if setup_logging is called more than once
    if root_logger.handlers:
        return

    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

    # --- Rotating file handler ---
    file_handler = logging.handlers.RotatingFileHandler(
        filename=str(LOG_FILE),
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(LOG_LEVEL)
    file_handler.setFormatter(formatter)

    # --- Stdout stream handler ---
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(LOG_LEVEL)
    stream_handler.setFormatter(formatter)

    root_logger.addHandler(file_handler)
    root_logger.addHandler(stream_handler)


# ---------------------------------------------------------------------------
# Unexplained price-jump report (prices are adjusted from OFFICIAL actions only, task CA2)
# ---------------------------------------------------------------------------
# "Jump ratio" = previous close / new close. An overnight move this big (down 20 percent
# or more, or the matching rise) that no applied corporate action explains is only LISTED
# for the owner in reports/adj_events_uncertain.csv. It never changes a price.
JUMP_REPORT_MIN_RATIO: float = 1.25
# If more than this share of symbols jump on one date, it is a data problem, not a corporate
# action, so that date is left out of the report. The check needs at least
# JUMP_REPORT_MIN_SYMBOLS symbols on the date to mean anything.
JUMP_REPORT_MAX_BAD_DAY_SHARE: float = 0.15
JUMP_REPORT_MIN_SYMBOLS: int = 5
# ---------------------------------------------------------------------------
# Official NSE corporate-actions reports (task CA1)
# ---------------------------------------------------------------------------
# Raw NSE responses and parsed snapshots are kept here (git-ignored, see .gitignore).
CORP_ACTIONS_DIR: Path = PROJECT_ROOT / "data" / "corporate_actions"
# NSE's website API. NSE also mirrors the site on nseindia.in, so the host can be switched
# with an environment variable if nseindia.com ever stops answering.
NSE_API_BASE: str = os.getenv("NSE_API_BASE", "https://www.nseindia.com")
NSE_CORP_ACTIONS_API_PATH: str = "/api/corporates-corporateActions"
# Static report files live on the same archive host as the Bhavcopy files.
NSE_ARCHIVES_BASE: str = "https://nsearchives.nseindia.com"
# NSE's API returned the full 10 years in one call (verified 18 Nov 2026). We still ask one
# calendar year at a time so a failed call only repeats one small piece.
CORP_ACTIONS_HISTORY_YEARS: int = 10
# Include actions NSE has already announced for the coming weeks (future ex-dates).
CORP_ACTIONS_FORWARD_DAYS: int = 90
# Stop before writing to the database when more than this share of split, bonus and
# consolidation actions cannot be turned into an exact factor. Real data today: about 0.3
# percent, so a jump means NSE changed its wording.
CORP_ACTIONS_MAX_UNPARSED_SHARE: float = 0.05

# Owner-approved corrections to the detected events (see load_adjustment_overrides).
ADJUSTMENT_OVERRIDES_FILE: Path = PROJECT_ROOT / "config" / "adjustment_overrides.csv"

# ---------------------------------------------------------------------------
# Official NSE file download settings (task D2)
# ---------------------------------------------------------------------------
# Official NSE hosts
NSE_WWW_HOST: str = "www.nseindia.com"
NSE_ARCHIVES_HOST: str = "nsearchives.nseindia.com"
# One timeout (seconds) for every NSE download, and the polite pause (seconds) after a
# downloaded Bhavcopy or PR-bundle file and after each benchmark day.
NSE_REQUEST_TIMEOUT_SECONDS: int = 30
PRICE_DOWNLOAD_PAUSE_SECONDS: float = 0.3
BENCHMARK_DOWNLOAD_PAUSE_SECONDS: float = 0.5
# The 52-week cross-check looks back this many calendar days from the checked date and stops the
# day before it, like NSE's own file. Measured on 14 real NSE files (2020-2026): 366 matches 98.5%
# of equity highs and lows; 365 gives 97.2%, 367 gives 97.6%, 371 gives 94.3%.
CROSSCHECK_WINDOW_DAYS: int = 366
# A cross-check comparison fails when our 52-week high or low is more than this many percent
# away from NSE's official number.
CROSSCHECK_TOLERANCE_PCT: float = 1.0

# Continuity check of applied adjustment events: an event is listed when the ADJUSTED price still
# moves more than this on its ex-day (0.22 = just above a 20% circuit limit, so a split followed
# by a normal upper-circuit day is not listed).
CONTINUITY_MAX_MOVE: float = 0.22
# The continuity check reads only the stored rows from this many calendar days before each event
# date to MAX_DAYS_TO_EX_DAY after it (not the whole history: that took 7 minutes and over 1 GB of
# swap on the 1 GB server). A stock with no row in that window (a long suspension) gets its one
# previous row read separately, so the answer is the same as reading everything.
CONTINUITY_LOOKBACK_DAYS: int = 30
# Events per query when reading those windows (keeps each SQL statement a modest size).
CONTINUITY_EVENTS_PER_QUERY: int = 200

# NSE keeps main-board and SME stocks in separate corporate-action lists. Both are needed: with
# only "equities" every SME split and bonus (ENSER, CHAVDA, REMUS ...) was missing.
CORP_ACTIONS_INDEXES: tuple[str, ...] = ("equities", "sme")

# Gap flags: a stock is flagged when its open differs from the previous close by at least this
# share (0.20 = 20%, chosen after comparing 5 to 25% on 10 years of data: 106 flags a year, 70%
# are real NSE events, 94% of known splits and bonuses are caught). Flagged stocks are then
# looked up on NSE by symbol, because NSE's date-window download hides actions that have a
# record date but no ex-date.
JUMP_FLAG_GAP_PCT: float = 0.20
# Below this previous close the 0.05 price tick alone makes huge percentage gaps (0.05 to 0.03).
JUMP_FLAG_MIN_PRICE: float = 2.0
# Rights-entitlement and partly-paid tickers (OLIL-RE, BHANDA-RE2) are not shares; skip them.
JUMP_FLAG_SKIP_SYMBOL_REGEX: str = r"-(?:RE|PP)\d*$"
# A flag that found nothing is asked again after this many days, for this many days after the
# gap (NSE may list an action late; after a while it is unlikely to appear).
JUMP_FLAG_RECHECK_DAYS: int = 7
JUMP_FLAG_RECHECK_WINDOW_DAYS: int = 60
# A flag is explained by a price-moving NSE action dated up to this many days BEFORE the gap or
# this many days after it. Before is long because a stock is often halted for weeks around a
# consolidation (KAUSHALYA: action 12 Jan 2024, first trade 6 Feb 2024).
JUMP_FLAG_MATCH_DAYS_BEFORE: int = 45
JUMP_FLAG_MATCH_DAYS_AFTER: int = 10
# A symbol lookup that keeps failing is given up after this many tries (NSE blocks now and then).
JUMP_FLAG_MAX_TRIES: int = 5
# Daily run: rescan this many recent days (a re-scan is harmless; flags are unique).
JUMP_FLAG_LOOKBACK_DAYS: int = 30

# Official file start dates:
# • 2016-11-21: earliest daily price history in scope
# • 2024-01-01: cut-over date to the new UDiFF Bhavcopy format
# • 2024-02-01: earliest PR bundle containing usable market cap files
NSE_HISTORY_START: date = date(2016, 11, 21)
NSE_UDIFF_START: date = date(2024, 1, 1)
FIRST_MCAP_DATE: date = date(2024, 2, 1)

# ---------------------------------------------------------------------------
# Bhavcopy parsing and raw cache settings (task D3 & D6)
# ---------------------------------------------------------------------------
# Regular equity trading series kept in daily_prices:
# • EQ: Normal rolling settlement equity shares
# • BE: Trade-for-trade equity shares (illiquid or under surveillance)
# • BZ: Surveillance/restricted trading category
# • SM: SME equity shares (normal trading)
# • ST: SME trade-for-trade equity shares
# All other series (BL block deals, N* debentures, P1 preference, W*, GB, GS, IV)
# are other instruments sharing a ticker symbol that would violate the (symbol, date) primary key.
REGULAR_SERIES: tuple[str, ...] = ("EQ", "BE", "BZ", "SM", "ST")

# Fund units (ETFs, mutual fund units) are not screened. Their ISIN starts with "INF" while a
# company share starts with "INE". The ISIN is in every Bhavcopy row, so this also catches
# delisted funds.
EXCLUDED_ISIN_PREFIXES: tuple[str, ...] = ("INF",)

# NSE's symbolchange.csv misses some renames (INTEGRA -> ESSENTIA, PHILIPCARB -> PCBL ...). One
# ISIN that continues under a new symbol is the same share, so such a pair is stored as a rename
# when the old name's last row and the new name's first row are at most this many days apart.
ISIN_RENAME_MAX_GAP_DAYS: int = 30

# Raw parsed Bhavcopy parquet cache (new full-universe folder; old EQ-only cache is deprecated)
BHAVCOPY_ALL_DIR: Path = PROJECT_ROOT / "data" / "raw" / "nse" / "bhavcopy_all"

# Raw parsed Market Cap parquet cache (task D6)
MCAP_DIR: Path = PROJECT_ROOT / "data" / "raw" / "nse" / "mcap"

# ---------------------------------------------------------------------------
# Data health report (scripts/data_health.py, ``--data-health``; read-only)
# ---------------------------------------------------------------------------
# How many stocks the cache spot checks compare (prices and indicators), and the seed that picks
# them, so two runs on the same data compare the same stocks.
DATA_HEALTH_SAMPLE_SYMBOLS: int = 20
DATA_HEALTH_SEED: int = 7
# A date with fewer rows than this share of the median of the previous DATA_HEALTH_DAY_WINDOW
# dates is listed as an outlier (a half-loaded Bhavcopy, for example).
DATA_HEALTH_MIN_DAY_SHARE: float = 0.5
DATA_HEALTH_DAY_WINDOW: int = 20
# Example rows shown per check in the printed report.
DATA_HEALTH_SAMPLE_ROWS: int = 5
# Ex-day continuity per series: a series with at least DATA_HEALTH_CONTINUITY_MIN_EVENTS applied
# events whose pass rate is below DATA_HEALTH_CONTINUITY_MIN_PASS_PCT is a WARN. Smaller series
# are shown but never judged (one bad event in five would be 80%).
DATA_HEALTH_CONTINUITY_MIN_PASS_PCT: float = 97.0
DATA_HEALTH_CONTINUITY_MIN_EVENTS: int = 10

# A security is 'active' when it has a price in the last N trading dates, else 'inactive'
# (src/ingestion/securities.py refresh_security_status). The data health report uses the same
# window to call a symbol "still trading".
SECURITY_ACTIVE_TRADING_DAYS: int = 10

# The indicator cache is built this many stocks at a time (src/db/data_service.py), so memory stays
# near one batch instead of the whole window. Measured on the real data (1 Dec 2026): one go 3.3 GB;
# 250 stocks 705 MB; 50 stocks 347 MB, all in about 46 s (issue #166).
CACHE_BUILD_BATCH_SYMBOLS: int = 50
