"""Scoped MySQL access for user-owned tables ONLY (Phase 3, Decisions 19 & 21).

Intentionally defines lightweight SQLAlchemy Core tables without importing ``src.db``, so
``api.main`` physically cannot touch market-data sessions (``nse_app``) or market ORM models.
Connects exclusively with ``MYSQL_WEB_USER`` / ``MYSQL_WEB_PASSWORD`` (``nse_web``), whose MySQL
grants cover only ``users``, ``user_scans``, and ``user_watchlists``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    insert,
    select,
    update,
)

from config import settings

USER_METADATA = MetaData()

_ID_TYPE = BigInteger().with_variant(Integer, "sqlite")

USERS_TABLE = Table(
    "users",
    USER_METADATA,
    Column("id", _ID_TYPE, primary_key=True, autoincrement=True),
    Column("google_sub", String(255), nullable=False, unique=True),
    Column("email", String(255), nullable=False, unique=True),
    Column("name", String(200), nullable=False),
    Column("avatar_url", String(500), nullable=True),
    Column("role", String(20), nullable=False, default="user"),
    Column("created_at", DateTime, nullable=False),
    Column("last_login_at", DateTime, nullable=True),
)

USER_SCANS_TABLE = Table(
    "user_scans",
    USER_METADATA,
    Column("id", _ID_TYPE, primary_key=True, autoincrement=True),
    Column("user_id", _ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("description", String(1000), nullable=False, default=""),
    Column("condition_json", Text, nullable=False),
    Column("series_default", String(50), nullable=False, default="EQ"),
    Column("source_key", String(100), nullable=True),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

USER_WATCHLISTS_TABLE = Table(
    "user_watchlists",
    USER_METADATA,
    Column("id", _ID_TYPE, primary_key=True, autoincrement=True),
    Column("user_id", _ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("symbol", String(20), nullable=False),
    Column("created_at", DateTime, nullable=False),
)

BACKTEST_JOBS_TABLE = Table(
    "backtest_jobs",
    USER_METADATA,
    Column("id", _ID_TYPE, primary_key=True, autoincrement=True),
    Column("user_id", _ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("strategy_json", Text, nullable=False),
    Column("params_json", Text, nullable=False),
    Column("status", String(20), nullable=False, default="queued"),
    Column("run_id", String(12), nullable=True),
    Column("error_message", Text, nullable=True),
    Column("created_at", DateTime, nullable=False),
    Column("started_at", DateTime, nullable=True),
    Column("finished_at", DateTime, nullable=True),
)

_engine: Engine | None = None


@dataclass(frozen=True)
class AuthUser:
    id: int
    google_sub: str
    email: str
    name: str
    avatar_url: str | None
    role: str


@dataclass(frozen=True)
class UserScanRow:
    id: int
    user_id: int
    name: str
    description: str
    condition: dict[str, Any]
    series_default: str
    source_key: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class BacktestJobRow:
    id: int
    user_id: int
    name: str
    strategy: dict[str, Any]
    params: dict[str, Any]
    status: str
    run_id: str | None
    error_message: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: Any) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _build_url() -> str:
    user = quote_plus(os.environ.get("MYSQL_WEB_USER", settings.MYSQL_WEB_USER))
    password = quote_plus(os.environ.get("MYSQL_WEB_PASSWORD", settings.MYSQL_WEB_PASSWORD))
    host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("MYSQL_PORT", "3306")
    db_name = os.environ.get("MYSQL_DB", "nse_screener")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}?charset=utf8mb4"


def get_web_engine() -> Engine:
    """Lazily open the scoped ``nse_web`` SQLAlchemy engine."""
    global _engine
    if _engine is None:
        _engine = create_engine(_build_url(), pool_pre_ping=True, pool_recycle=300, future=True)
    return _engine


def reset_web_engine() -> None:
    """Dispose the cached engine (used by tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None


def _to_user(row: Any) -> AuthUser:
    return AuthUser(
        id=int(row.id),
        google_sub=str(row.google_sub),
        email=str(row.email),
        name=str(row.name),
        avatar_url=str(row.avatar_url) if row.avatar_url is not None else None,
        role=str(row.role),
    )


def _to_scan(row: Any) -> UserScanRow:
    return UserScanRow(
        id=int(row.id),
        user_id=int(row.user_id),
        name=str(row.name),
        description=str(row.description),
        condition=json.loads(str(row.condition_json)),
        series_default=str(row.series_default),
        source_key=str(row.source_key) if row.source_key is not None else None,
        created_at=_iso(row.created_at),
        updated_at=_iso(row.updated_at),
    )


def upsert_google_user(
    *,
    google_sub: str,
    email: str,
    name: str,
    avatar_url: str | None,
    owner_email: str,
) -> AuthUser:
    """Find or create a user by immutable ``google_sub`` (binding any pre-seeded owner row)."""
    normalized_email = email.strip().lower()
    role = "owner" if normalized_email == owner_email.strip().lower() else "user"
    now = _utcnow()
    engine = get_web_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            select(USERS_TABLE).where(USERS_TABLE.c.google_sub == google_sub)
        ).first()
        if existing is None:
            # Bind a pending row created by scripts/seed_owner_scans.py before first Google login.
            pending = conn.execute(
                select(USERS_TABLE).where(
                    USERS_TABLE.c.email == normalized_email,
                    USERS_TABLE.c.google_sub == f"pending:{normalized_email}",
                )
            ).first()
            existing = pending
        if existing is not None:
            conn.execute(
                update(USERS_TABLE)
                .where(USERS_TABLE.c.id == existing.id)
                .values(
                    google_sub=google_sub,
                    email=normalized_email,
                    name=name[:200],
                    avatar_url=avatar_url[:500] if avatar_url else None,
                    role=role,
                    last_login_at=now,
                )
            )
            updated = conn.execute(select(USERS_TABLE).where(USERS_TABLE.c.id == existing.id)).one()
            return _to_user(updated)

        result = conn.execute(
            insert(USERS_TABLE).values(
                google_sub=google_sub,
                email=normalized_email,
                name=name[:200],
                avatar_url=avatar_url[:500] if avatar_url else None,
                role=role,
                created_at=now,
                last_login_at=now,
            )
        )
        new_id = int(result.inserted_primary_key[0])
        created = conn.execute(select(USERS_TABLE).where(USERS_TABLE.c.id == new_id)).one()
        return _to_user(created)


def get_user_by_id(user_id: int) -> AuthUser | None:
    engine = get_web_engine()
    with engine.connect() as conn:
        row = conn.execute(select(USERS_TABLE).where(USERS_TABLE.c.id == user_id)).first()
        return _to_user(row) if row is not None else None


def list_user_scans(user_id: int) -> list[UserScanRow]:
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(USER_SCANS_TABLE)
            .where(USER_SCANS_TABLE.c.user_id == user_id)
            .order_by(USER_SCANS_TABLE.c.updated_at.desc(), USER_SCANS_TABLE.c.id.desc())
        ).all()
        return [_to_scan(r) for r in rows]


def create_user_scan(
    *,
    user_id: int,
    name: str,
    description: str,
    condition: dict[str, Any],
    series_default: str = "EQ",
    source_key: str | None = None,
) -> UserScanRow:
    now = _utcnow()
    engine = get_web_engine()
    with engine.begin() as conn:
        result = conn.execute(
            insert(USER_SCANS_TABLE).values(
                user_id=user_id,
                name=name[:200],
                description=description[:1000],
                condition_json=json.dumps(condition, sort_keys=True),
                series_default=series_default[:50] or "EQ",
                source_key=source_key[:100] if source_key else None,
                created_at=now,
                updated_at=now,
            )
        )
        new_id = int(result.inserted_primary_key[0])
        row = conn.execute(select(USER_SCANS_TABLE).where(USER_SCANS_TABLE.c.id == new_id)).one()
        return _to_scan(row)


def update_user_scan(
    *,
    user_id: int,
    scan_id: int,
    name: str | None = None,
    description: str | None = None,
    condition: dict[str, Any] | None = None,
    series_default: str | None = None,
) -> UserScanRow | None:
    values: dict[str, Any] = {}
    if name is not None:
        values["name"] = name[:200]
    if description is not None:
        values["description"] = description[:1000]
    if condition is not None:
        values["condition_json"] = json.dumps(condition, sort_keys=True)
    if series_default is not None:
        values["series_default"] = series_default[:50] or "EQ"

    engine = get_web_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            select(USER_SCANS_TABLE).where(
                USER_SCANS_TABLE.c.id == scan_id, USER_SCANS_TABLE.c.user_id == user_id
            )
        ).first()
        if existing is None:
            return None
        if values:
            values["updated_at"] = _utcnow()
            conn.execute(
                update(USER_SCANS_TABLE)
                .where(USER_SCANS_TABLE.c.id == scan_id, USER_SCANS_TABLE.c.user_id == user_id)
                .values(**values)
            )
        updated = conn.execute(
            select(USER_SCANS_TABLE).where(USER_SCANS_TABLE.c.id == scan_id)
        ).one()
        return _to_scan(updated)


def delete_user_scan(*, user_id: int, scan_id: int) -> bool:
    engine = get_web_engine()
    with engine.begin() as conn:
        result = conn.execute(
            delete(USER_SCANS_TABLE).where(
                USER_SCANS_TABLE.c.id == scan_id, USER_SCANS_TABLE.c.user_id == user_id
            )
        )
        return (result.rowcount or 0) > 0


def import_user_scans(user_id: int, items: list[dict[str, Any]]) -> tuple[int, int]:
    """Idempotently import browser-local scans using ``source_key`` when provided."""
    engine = get_web_engine()
    now = _utcnow()
    imported = 0
    skipped = 0
    with engine.begin() as conn:
        existing_keys = {
            str(k)
            for k in conn.execute(
                select(USER_SCANS_TABLE.c.source_key).where(USER_SCANS_TABLE.c.user_id == user_id)
            ).scalars()
            if k is not None
        }
        for item in items:
            raw_key = item.get("source_key")
            key = f"local:{str(raw_key)[:90]}" if raw_key else None
            if key is not None and key in existing_keys:
                skipped += 1
                continue
            conn.execute(
                insert(USER_SCANS_TABLE).values(
                    user_id=user_id,
                    name=str(item["name"])[:200],
                    description=str(item.get("description", ""))[:1000],
                    condition_json=json.dumps(item["condition"], sort_keys=True),
                    series_default=str(item.get("series_default", "EQ"))[:50] or "EQ",
                    source_key=key,
                    created_at=now,
                    updated_at=now,
                )
            )
            if key is not None:
                existing_keys.add(key)
            imported += 1
    return (imported, skipped)


def _to_job(row: Any) -> BacktestJobRow:
    return BacktestJobRow(
        id=int(row.id),
        user_id=int(row.user_id),
        name=str(row.name),
        strategy=json.loads(str(row.strategy_json)),
        params=json.loads(str(row.params_json)),
        status=str(row.status),
        run_id=str(row.run_id) if row.run_id is not None else None,
        error_message=str(row.error_message) if row.error_message is not None else None,
        created_at=_iso(row.created_at),
        started_at=_iso(row.started_at) if row.started_at is not None else None,
        finished_at=_iso(row.finished_at) if row.finished_at is not None else None,
    )


def list_backtest_jobs(user_id: int) -> list[BacktestJobRow]:
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(BACKTEST_JOBS_TABLE)
            .where(BACKTEST_JOBS_TABLE.c.user_id == user_id)
            .order_by(BACKTEST_JOBS_TABLE.c.created_at.desc(), BACKTEST_JOBS_TABLE.c.id.desc())
        ).all()
        return [_to_job(r) for r in rows]


def get_backtest_job(*, user_id: int, job_id: int) -> BacktestJobRow | None:
    engine = get_web_engine()
    with engine.connect() as conn:
        row = conn.execute(
            select(BACKTEST_JOBS_TABLE).where(
                BACKTEST_JOBS_TABLE.c.id == job_id,
                BACKTEST_JOBS_TABLE.c.user_id == user_id,
            )
        ).first()
        return _to_job(row) if row is not None else None


def create_backtest_job(
    *,
    user_id: int,
    name: str,
    strategy: dict[str, Any],
    params: dict[str, Any],
) -> BacktestJobRow:
    now = _utcnow()
    engine = get_web_engine()
    with engine.begin() as conn:
        result = conn.execute(
            insert(BACKTEST_JOBS_TABLE).values(
                user_id=user_id,
                name=name[:200],
                strategy_json=json.dumps(strategy, sort_keys=True),
                params_json=json.dumps(params, sort_keys=True),
                status="queued",
                created_at=now,
            )
        )
        new_id = int(result.inserted_primary_key[0])
        row = conn.execute(
            select(BACKTEST_JOBS_TABLE).where(BACKTEST_JOBS_TABLE.c.id == new_id)
        ).one()
        return _to_job(row)


def cancel_backtest_job(*, user_id: int, job_id: int) -> BacktestJobRow | None:
    """Cancel a queued job owned by ``user_id``. Returns None if missing or not cancellable."""
    engine = get_web_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            select(BACKTEST_JOBS_TABLE).where(
                BACKTEST_JOBS_TABLE.c.id == job_id,
                BACKTEST_JOBS_TABLE.c.user_id == user_id,
            )
        ).first()
        if existing is None or str(existing.status) != "queued":
            return None
        conn.execute(
            update(BACKTEST_JOBS_TABLE)
            .where(BACKTEST_JOBS_TABLE.c.id == job_id, BACKTEST_JOBS_TABLE.c.user_id == user_id)
            .values(status="cancelled", finished_at=_utcnow())
        )
        updated = conn.execute(
            select(BACKTEST_JOBS_TABLE).where(BACKTEST_JOBS_TABLE.c.id == job_id)
        ).one()
        return _to_job(updated)
