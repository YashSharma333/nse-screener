"""
SQLAlchemy ORM Models
=====================
Declarative models for the NSE Screener database.

All models derive from a shared :data:`Base` so that
``Base.metadata.create_all()`` can bootstrap every table in one call.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase


# ---------------------------------------------------------------------------
# Declarative base (SQLAlchemy 2.x style)
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""

    pass


# ---------------------------------------------------------------------------
# Daily price model (recreated task D4: raw-first, series, market_cap, isin)
# ---------------------------------------------------------------------------
class DailyPrice(Base):
    """OHLCV record for a single stock on a single trading day.

    The composite unique constraint ``(symbol, date)`` guarantees strict
    deduplication at the database level — duplicate inserts are safely
    handled via ``INSERT … ON DUPLICATE KEY UPDATE`` in the ETL loader.
    """

    __tablename__ = "daily_prices"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    # No separate index on symbol: the (symbol, date) unique key below starts with symbol and
    # already serves lookups by symbol (migration 013 dropped the duplicate index).
    symbol = Column(String(20), nullable=False)
    date = Column(Date, nullable=False, index=True)
    series = Column(String(4), nullable=False, default="EQ", server_default=text("'EQ'"))
    isin = Column(String(12), nullable=True)
    open = Column(Numeric(10, 2), nullable=True)
    high = Column(Numeric(10, 2), nullable=True)
    low = Column(Numeric(10, 2), nullable=True)
    close = Column(Numeric(10, 2), nullable=True)
    prev_close = Column(Numeric(10, 2), nullable=True)
    volume = Column(BigInteger, nullable=True)
    market_cap = Column(Numeric(20, 2), nullable=True)

    __table_args__ = (UniqueConstraint("symbol", "date", name="uq_daily_prices_symbol_date"),)


# ---------------------------------------------------------------------------
# Securities master model (task D4)
# ---------------------------------------------------------------------------
class Security(Base):
    """Master registry of listed securities from official NSE reports."""

    __tablename__ = "securities"

    symbol = Column(String(20), primary_key=True)
    isin = Column(String(12), nullable=True)
    name = Column(String(200), nullable=True)
    series = Column(String(4), nullable=True)
    listing_date = Column(Date, nullable=True)
    # 'active' / 'inactive' follow the prices (securities.refresh_security_status); any other
    # value is set by hand and kept.
    status = Column(
        String(10),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )


# ---------------------------------------------------------------------------
# Corporate-action adjustment factors
# ---------------------------------------------------------------------------
class AdjFactor(Base):
    """Detected split, bonus, and corporate-action adjustment factors."""

    __tablename__ = "adj_factors"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)  # the unique key below serves symbol lookups
    date = Column(Date, nullable=False, index=True)
    factor = Column(Numeric(18, 8), nullable=False)
    detected_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (UniqueConstraint("symbol", "date", name="uq_adj_factors_symbol_date"),)


# ---------------------------------------------------------------------------
# Benchmark index prices
# ---------------------------------------------------------------------------
class BenchmarkPrice(Base):
    """Daily benchmark closing price for market indices."""

    __tablename__ = "benchmark_prices"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    index_code = Column(String(40), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    close = Column(Numeric(14, 4), nullable=False)
    source = Column(String(20), nullable=False)

    __table_args__ = (UniqueConstraint("index_code", "date", name="uq_benchmark_code_date"),)


# ---------------------------------------------------------------------------
# Official NSE corporate actions and symbol changes (task CA1)
# ---------------------------------------------------------------------------
class CorporateAction(Base):
    """One action from NSE's corporate-actions report, one row per action part.

    A subject such as "Bonus 1:1/Face Value Split ..." holds two actions, so it becomes
    two rows (``part_no`` 0 and 1). ``price_factor`` is the number to multiply prices
    BEFORE the ex-date by; it is only set when the ratio is exact (``parse_status`` =
    'exact'). Rows marked 'needs_review' are never applied automatically.
    """

    __tablename__ = "corporate_actions"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    symbol = Column(String(50), nullable=False, index=True)
    ex_date = Column(Date, nullable=False, index=True)
    series = Column(String(10), nullable=False)
    isin = Column(String(20), nullable=True)
    company = Column(String(255), nullable=True)
    face_value = Column(Numeric(14, 4), nullable=True)
    record_date = Column(Date, nullable=True)
    action_type = Column(String(30), nullable=False, index=True)
    part_no = Column(Integer, nullable=False, default=0, server_default=text("0"))
    subject = Column(String(500), nullable=False)
    # md5 of the normalised subject: a short, stable stand-in for the long text in the key.
    subject_hash = Column(String(32), nullable=False)
    old_face_value = Column(Numeric(14, 4), nullable=True)
    new_face_value = Column(Numeric(14, 4), nullable=True)
    bonus_new_shares = Column(Numeric(14, 4), nullable=True)
    bonus_held_shares = Column(Numeric(14, 4), nullable=True)
    rights_new = Column(Numeric(14, 4), nullable=True)
    rights_held = Column(Numeric(14, 4), nullable=True)
    price_factor = Column(Numeric(18, 8), nullable=True)
    parse_status = Column(String(20), nullable=False)
    fetched_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "ex_date",
            "series",
            "subject_hash",
            "part_no",
            name="uq_corporate_actions_key",
        ),
    )


class JumpFlag(Base):
    """A stock whose open gapped far from the previous close, and what NSE said about it.

    Why: NSE's date-window corporate-actions download hides actions that have a record date but
    no ex-date (consolidations, capital reductions). A big gap is the sign; the stock is then
    looked up on NSE by symbol. ``status``: ``new`` (not asked yet, or the ask failed),
    ``found_action`` (a price-moving action was stored), ``no_action`` (NSE lists none near the
    gap: news, a thin stock). ``no_action`` flags are asked again for a while.
    """

    __tablename__ = "jump_flags"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    symbol = Column(String(50), nullable=False, index=True)
    date = Column(Date, nullable=False)
    prev_close = Column(Numeric(14, 4), nullable=False)
    open = Column(Numeric(14, 4), nullable=False)
    gap = Column(Numeric(14, 6), nullable=False)
    status = Column(String(20), nullable=False, default="new", server_default=text("'new'"))
    check_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    checked_at = Column(DateTime, nullable=True)

    __table_args__ = (UniqueConstraint("symbol", "date", name="uq_jump_flags_symbol_date"),)


class SymbolChange(Base):
    """Official NSE symbol change (``symbolchange.csv``), e.g. ICICIPRULI -> ICICILIFE.

    This is evidence only. Raw prices are never relabelled: a renamed stock's history is
    joined into one series when the indicator cache is built
    (``src.ingestion.renames.join_renamed_stocks``).
    """

    __tablename__ = "symbol_changes"

    old_symbol = Column(String(50), primary_key=True)
    new_symbol = Column(String(50), primary_key=True)
    effective_date = Column(Date, primary_key=True)
    company = Column(String(255), nullable=True)


# ---------------------------------------------------------------------------
# User accounts, saved scans and watchlists (Phase 2, accessed via nse_web)
# ---------------------------------------------------------------------------
class User(Base):
    """Registered user authenticated via Google OAuth 2.0 (Phase 3)."""

    __tablename__ = "users"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    google_sub = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    name = Column(String(200), nullable=False)
    avatar_url = Column(String(500), nullable=True)
    password_hash = Column(String(255), nullable=True)
    role = Column(String(20), nullable=False, default="user", server_default=text("'user'"))
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    last_login_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("google_sub", name="uq_users_google_sub"),
        UniqueConstraint("email", name="uq_users_email"),
    )


class UserScan(Base):
    """A saved condition tree owned by one user (private; editable and deletable)."""

    __tablename__ = "user_scans"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(200), nullable=False)
    description = Column(String(1000), nullable=False, default="", server_default=text("''"))
    condition_json = Column(Text, nullable=False)
    series_default = Column(String(50), nullable=False, default="EQ", server_default=text("'EQ'"))
    source_key = Column(String(100), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        UniqueConstraint("user_id", "source_key", name="uq_user_scans_user_source_key"),
    )


class UserWatchlist(Base):
    """A starred symbol in one user's watchlist."""

    __tablename__ = "user_watchlists"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    symbol = Column(String(20), nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (UniqueConstraint("user_id", "symbol", name="uq_user_watchlists_user_symbol"),)


class BacktestJob(Base):
    """Queued backtest job submitted by a signed-in user (Phase 7B, accessed via nse_web)."""

    __tablename__ = "backtest_jobs"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(200), nullable=False)
    strategy_json = Column(Text, nullable=False)
    params_json = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="queued", server_default=text("'queued'"))
    run_id = Column(String(12), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class UserStrategy(Base):
    """Saved backtest strategy preset owned by a single user (``user_strategies``)."""

    __tablename__ = "user_strategies"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(200), nullable=False)
    description = Column(String(1000), nullable=False, default="", server_default=text("''"))
    strategy_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
