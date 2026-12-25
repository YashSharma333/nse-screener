"""Scoped MySQL access for user-owned tables ONLY (Phase 3, Decisions 19 & 21).

Intentionally defines lightweight SQLAlchemy Core tables without importing ``src.db``, so
``api.main`` physically cannot touch market-data sessions (``nse_app``) or market ORM models.
Connects exclusively with ``MYSQL_WEB_USER`` / ``MYSQL_WEB_PASSWORD`` (``nse_web``), whose MySQL
grants cover only ``users``, ``user_scans``, and ``user_watchlists``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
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
    Column("password_hash", String(255), nullable=True),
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

USER_STRATEGIES_TABLE = Table(
    "user_strategies",
    USER_METADATA,
    Column("id", _ID_TYPE, primary_key=True, autoincrement=True),
    Column("user_id", _ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("description", String(1000), nullable=False, default=""),
    Column("strategy_json", Text, nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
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


def hash_password(password: str) -> str:
    """Hash a password with stdlib scrypt (no external dependency)."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification against a ``hash_password`` digest."""
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(actual, expected)


def create_email_user(
    *,
    email: str,
    password: str,
    name: str,
    owner_email: str,
) -> AuthUser:
    """Create a local email/password user; raises ``ValueError('email_exists')`` on duplicate."""
    normalized_email = email.strip().lower()
    role = "owner" if normalized_email == owner_email.strip().lower() else "user"
    now = _utcnow()
    pw_hash = hash_password(password)
    engine = get_web_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            select(USERS_TABLE).where(USERS_TABLE.c.email == normalized_email)
        ).first()
        if existing is not None:
            raise ValueError("email_exists")
        result = conn.execute(
            insert(USERS_TABLE).values(
                google_sub=f"local:{normalized_email}",
                email=normalized_email,
                name=(name.strip() or normalized_email.split("@")[0])[:200],
                avatar_url=None,
                password_hash=pw_hash,
                role=role,
                created_at=now,
                last_login_at=now,
            )
        )
        new_id = int(result.inserted_primary_key[0])
        created = conn.execute(select(USERS_TABLE).where(USERS_TABLE.c.id == new_id)).one()
        return _to_user(created)


def authenticate_email_user(*, email: str, password: str) -> AuthUser | None:
    """Verify email/password credentials and update ``last_login_at`` on success."""
    normalized_email = email.strip().lower()
    engine = get_web_engine()
    with engine.begin() as conn:
        row = conn.execute(
            select(USERS_TABLE).where(USERS_TABLE.c.email == normalized_email)
        ).first()
        if row is None or not verify_password(password, row.password_hash):
            return None
        conn.execute(
            update(USERS_TABLE).where(USERS_TABLE.c.id == row.id).values(last_login_at=_utcnow())
        )
        updated = conn.execute(select(USERS_TABLE).where(USERS_TABLE.c.id == row.id)).one()
        return _to_user(updated)


def user_run_ids(user_id: int) -> set[str]:
    """Completed backtest ``run_id`` values owned by ``user_id``."""
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(BACKTEST_JOBS_TABLE.c.run_id).where(
                BACKTEST_JOBS_TABLE.c.user_id == user_id,
                BACKTEST_JOBS_TABLE.c.run_id.is_not(None),
            )
        ).scalars()
        return {str(r) for r in rows if r is not None}


def all_assigned_run_ids() -> set[str]:
    """Every ``run_id`` linked to any user's backtest job (unlisted ones are legacy CLI runs)."""
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(BACKTEST_JOBS_TABLE.c.run_id).where(BACKTEST_JOBS_TABLE.c.run_id.is_not(None))
        ).scalars()
        return {str(r) for r in rows if r is not None}


def admin_overview() -> dict[str, Any]:
    """Aggregate users, scan counts, and job counts for the owner-only admin panel."""
    engine = get_web_engine()
    with engine.connect() as conn:
        users = conn.execute(select(USERS_TABLE).order_by(USERS_TABLE.c.id.asc())).all()
        scan_rows = conn.execute(select(USER_SCANS_TABLE.c.user_id)).scalars().all()
        job_rows = conn.execute(
            select(BACKTEST_JOBS_TABLE).order_by(
                BACKTEST_JOBS_TABLE.c.created_at.desc(), BACKTEST_JOBS_TABLE.c.id.desc()
            )
        ).all()
    scan_counts: dict[int, int] = {}
    for uid in scan_rows:
        scan_counts[int(uid)] = scan_counts.get(int(uid), 0) + 1
    job_counts: dict[int, int] = {}
    for job in job_rows:
        uid = int(job.user_id)
        job_counts[uid] = job_counts.get(uid, 0) + 1
    return {
        "total_users": len(users),
        "total_scans": len(scan_rows),
        "total_jobs": len(job_rows),
        "users": [
            {
                "id": int(u.id),
                "email": str(u.email),
                "name": str(u.name),
                "role": str(u.role),
                "created_at": _iso(u.created_at),
                "last_login_at": _iso(u.last_login_at) if u.last_login_at is not None else None,
                "scan_count": scan_counts.get(int(u.id), 0),
                "job_count": job_counts.get(int(u.id), 0),
            }
            for u in users
        ],
    }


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


@dataclass(frozen=True)
class UserStrategyRow:
    id: int
    user_id: int
    name: str
    description: str
    strategy: dict[str, Any]
    created_at: str
    updated_at: str


def _to_strategy(row: Any) -> UserStrategyRow:
    return UserStrategyRow(
        id=int(row.id),
        user_id=int(row.user_id),
        name=str(row.name),
        description=str(row.description),
        strategy=json.loads(str(row.strategy_json)),
        created_at=row.created_at.isoformat()
        if hasattr(row.created_at, "isoformat")
        else str(row.created_at),
        updated_at=row.updated_at.isoformat()
        if hasattr(row.updated_at, "isoformat")
        else str(row.updated_at),
    )


def list_user_strategies(user_id: int) -> list[UserStrategyRow]:
    """Return saved backtest strategy presets owned by ``user_id``, newest first."""
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(USER_STRATEGIES_TABLE)
            .where(USER_STRATEGIES_TABLE.c.user_id == user_id)
            .order_by(USER_STRATEGIES_TABLE.c.updated_at.desc(), USER_STRATEGIES_TABLE.c.id.desc())
        ).all()
        return [_to_strategy(r) for r in rows]


def get_user_strategy(user_id: int, strategy_id: int) -> UserStrategyRow | None:
    """Return a single strategy preset if owned by ``user_id``, else ``None``."""
    engine = get_web_engine()
    with engine.connect() as conn:
        row = conn.execute(
            select(USER_STRATEGIES_TABLE).where(
                USER_STRATEGIES_TABLE.c.id == strategy_id,
                USER_STRATEGIES_TABLE.c.user_id == user_id,
            )
        ).first()
        return _to_strategy(row) if row is not None else None


def create_user_strategy(
    user_id: int,
    *,
    name: str,
    description: str,
    strategy: dict[str, Any],
) -> UserStrategyRow:
    """Persist a new strategy preset for ``user_id`` and return the created row."""
    now = _utcnow()
    engine = get_web_engine()
    with engine.begin() as conn:
        res = conn.execute(
            insert(USER_STRATEGIES_TABLE).values(
                user_id=user_id,
                name=name.strip(),
                description=description.strip(),
                strategy_json=json.dumps(strategy),
                created_at=now,
                updated_at=now,
            )
        )
        new_id = int(res.inserted_primary_key[0])
        row = conn.execute(
            select(USER_STRATEGIES_TABLE).where(USER_STRATEGIES_TABLE.c.id == new_id)
        ).one()
        return _to_strategy(row)


def update_user_strategy(
    user_id: int,
    strategy_id: int,
    *,
    name: str | None = None,
    description: str | None = None,
    strategy: dict[str, Any] | None = None,
) -> UserStrategyRow | None:
    """Update fields on a strategy preset owned by ``user_id``; returns ``None`` if not found."""
    values: dict[str, Any] = {"updated_at": _utcnow()}
    if name is not None:
        values["name"] = name.strip()
    if description is not None:
        values["description"] = description.strip()
    if strategy is not None:
        values["strategy_json"] = json.dumps(strategy)
    engine = get_web_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            select(USER_STRATEGIES_TABLE.c.id).where(
                USER_STRATEGIES_TABLE.c.id == strategy_id,
                USER_STRATEGIES_TABLE.c.user_id == user_id,
            )
        ).first()
        if existing is None:
            return None
        conn.execute(
            update(USER_STRATEGIES_TABLE)
            .where(
                USER_STRATEGIES_TABLE.c.id == strategy_id,
                USER_STRATEGIES_TABLE.c.user_id == user_id,
            )
            .values(**values)
        )
        row = conn.execute(
            select(USER_STRATEGIES_TABLE).where(USER_STRATEGIES_TABLE.c.id == strategy_id)
        ).one()
        return _to_strategy(row)


def duplicate_user_strategy(
    user_id: int,
    strategy_id: int,
    *,
    name: str | None = None,
) -> UserStrategyRow | None:
    """Clone a strategy preset owned by ``user_id``; returns ``None`` if source is missing."""
    source = get_user_strategy(user_id, strategy_id)
    if source is None:
        return None
    copy_name = name.strip() if name is not None and name.strip() else f"{source.name} (Copy)"
    return create_user_strategy(
        user_id,
        name=copy_name[:200],
        description=source.description,
        strategy=source.strategy,
    )


def delete_user_strategy(user_id: int, strategy_id: int) -> bool:
    """Delete a strategy preset owned by ``user_id``. Returns ``True`` if a row was deleted."""
    engine = get_web_engine()
    with engine.begin() as conn:
        res = conn.execute(
            delete(USER_STRATEGIES_TABLE).where(
                USER_STRATEGIES_TABLE.c.id == strategy_id,
                USER_STRATEGIES_TABLE.c.user_id == user_id,
            )
        )
        return (res.rowcount or 0) > 0


def list_watchlist_symbols(user_id: int) -> list[str]:
    """Return starred symbols for ``user_id`` ordered alphabetically."""
    engine = get_web_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(USER_WATCHLISTS_TABLE.c.symbol)
            .where(USER_WATCHLISTS_TABLE.c.user_id == user_id)
            .order_by(USER_WATCHLISTS_TABLE.c.symbol.asc())
        ).all()
        return [str(r[0]) for r in rows]


def add_watchlist_symbol(user_id: int, symbol: str) -> list[str]:
    """Idempotently add ``symbol`` to ``user_id``'s watchlist and return the sorted list."""
    clean = symbol.strip().upper()
    engine = get_web_engine()
    with engine.begin() as conn:
        exists = conn.execute(
            select(USER_WATCHLISTS_TABLE.c.id).where(
                USER_WATCHLISTS_TABLE.c.user_id == user_id,
                USER_WATCHLISTS_TABLE.c.symbol == clean,
            )
        ).first()
        if exists is None:
            conn.execute(
                insert(USER_WATCHLISTS_TABLE).values(
                    user_id=user_id,
                    symbol=clean,
                    created_at=_utcnow(),
                )
            )
    return list_watchlist_symbols(user_id)


def remove_watchlist_symbol(user_id: int, symbol: str) -> list[str]:
    """Idempotently remove ``symbol`` from ``user_id``'s watchlist and return the sorted list."""
    clean = symbol.strip().upper()
    engine = get_web_engine()
    with engine.begin() as conn:
        conn.execute(
            delete(USER_WATCHLISTS_TABLE).where(
                USER_WATCHLISTS_TABLE.c.user_id == user_id,
                USER_WATCHLISTS_TABLE.c.symbol == clean,
            )
        )
    return list_watchlist_symbols(user_id)
