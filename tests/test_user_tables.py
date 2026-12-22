"""Tests for Phase 2 user tables, migration 014, public starter scans, and owner seeding."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import settings
from scripts.seed_owner_scans import seed_owner_scans
from src.db.models import Base, User, UserScan, UserWatchlist
from src.strategies.library import read_library
from src.strategies.spec import StrategySpec


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(settings.PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_migration_014_upgrade_downgrade_upgrade_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "mig014.db"
    url = f"sqlite:///{db_file}"
    cfg = _alembic_config(url)

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"users", "user_scans", "user_watchlists"}.issubset(tables)
    finally:
        engine.dispose()

    command.downgrade(cfg, "e1f2a3b4c5d6")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert not ({"users", "user_scans", "user_watchlists"} & tables)
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"users", "user_scans", "user_watchlists"}.issubset(tables)
    finally:
        engine.dispose()


def test_user_models_constraints_and_seed_idempotency() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        # Dry run writes nothing
        inserted, skipped = seed_owner_scans(session, email="owner@example.com", dry_run=True)
        assert sorted(inserted) == [
            "rsi_momentum_trail",
            "swing_momentum_2r",
            "swing_volume_atr_trail",
        ]
        assert skipped == []
        assert session.execute(select(User)).all() == []

        # First real seed creates owner and inserts all 3 private scans
        inserted, skipped = seed_owner_scans(session, email="Owner@Example.com")
        session.commit()
        assert len(inserted) == 3
        assert skipped == []
        owner = session.execute(select(User).where(User.email == "owner@example.com")).scalar_one()
        assert owner.role == "owner"
        assert owner.google_sub == "pending:owner@example.com"

        # Rename one seeded scan; re-running must skip and preserve the user's edit
        scan = session.execute(
            select(UserScan).where(UserScan.source_key == "swing_momentum_2r")
        ).scalar_one()
        scan.name = "My Edited Momentum"
        parsed = json.loads(scan.condition_json)
        assert parsed["type"] == "group"
        session.commit()

        inserted2, skipped2 = seed_owner_scans(session, email="owner@example.com")
        assert inserted2 == []
        assert len(skipped2) == 3
        session.refresh(scan)
        assert scan.name == "My Edited Momentum"

        # Watchlist unique (user_id, symbol) constraint
        session.add(UserWatchlist(user_id=owner.id, symbol="TCS"))
        session.commit()
        session.add(UserWatchlist(user_id=owner.id, symbol="TCS"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    engine.dispose()


def test_public_starter_scans_are_valid_and_separate_from_private_library() -> None:
    public_entries = dict(read_library(settings.STRATEGY_PUBLIC_DIR))
    private_entries = dict(read_library(settings.STRATEGY_LIBRARY_DIR))

    assert sorted(public_entries) == [
        "golden_cross",
        "near_52w_high",
        "rsi_oversold_bounce",
        "volume_surge",
    ]
    assert set(public_entries).isdisjoint(private_entries)
    for stem, spec in public_entries.items():
        assert isinstance(spec, StrategySpec), stem
        assert spec.author == "public"
