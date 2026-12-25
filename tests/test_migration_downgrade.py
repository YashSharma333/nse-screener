"""
Unit test verifying safe baseline migration downgrade (F9).
"""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from config.settings import PROJECT_ROOT


def test_baseline_migration_downgrade_is_safe(tmp_path):
    """Verify that downgrade -1 does not drop price data in production."""
    db_file = tmp_path / "test_migration.db"
    sqlalchemy_url = f"sqlite:///{db_file}"

    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    alembic_cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))

    # 1. Upgrade to legacy head 008 before D4 fresh start
    command.upgrade(alembic_cfg, "a3c5e1b7d902")

    engine = create_engine(sqlalchemy_url)
    insp = inspect(engine)
    tables = insp.get_table_names()
    assert "daily_prices" in tables

    # 2. Seed a dummy price record
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_prices (id, symbol, date, close, volume) "
                "VALUES (1, 'TEST', '2024-01-01', 100.0, 1000)"
            )
        )

    # 3. Execute downgrade -1 (and even base)
    command.downgrade(alembic_cfg, "base")

    # 4. Verify daily_prices table still exists and seeded data survived
    insp = inspect(engine)
    tables_after = insp.get_table_names()
    assert "daily_prices" in tables_after

    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM daily_prices")).scalar()
        assert count == 1

    # 5. Re-upgrade to 008
    command.upgrade(alembic_cfg, "a3c5e1b7d902")
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM daily_prices")).scalar()
        assert count == 1


def test_migration_008_creates_and_drops_the_corporate_action_tables(tmp_path):
    """008 adds corporate_actions and symbol_changes; stepping back removes only those."""
    sqlalchemy_url = f"sqlite:///{tmp_path / 'test_008.db'}"
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    alembic_cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))

    # Upgrade to revision 008 (which creates corporate_actions and symbol_changes)
    command.upgrade(alembic_cfg, "a3c5e1b7d902")
    engine = create_engine(sqlalchemy_url)
    insp = inspect(engine)
    assert {"corporate_actions", "symbol_changes"} <= set(insp.get_table_names())
    unique_names = {c["name"] for c in insp.get_unique_constraints("corporate_actions")}
    assert "uq_corporate_actions_key" in unique_names

    command.downgrade(alembic_cfg, "-1")
    tables = set(inspect(engine).get_table_names())
    assert "corporate_actions" not in tables
    assert "symbol_changes" not in tables
    assert "symbol_alias" in tables  # the previous migration is untouched


def _alembic_config(tmp_path, name: str) -> tuple[Config, str]:
    url = f"sqlite:///{tmp_path / name}"
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    return cfg, url


def test_010_drops_legacy_tables_and_keeps_prices(tmp_path):
    """010 removes technical_indicators; the downgrade brings it back; prices are untouched."""
    cfg, url = _alembic_config(tmp_path, "test_010.db")
    command.upgrade(cfg, "094ee0ad95bf")  # 009
    engine = create_engine(url)
    assert "technical_indicators" in inspect(engine).get_table_names()

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_prices (symbol, date, series, close) "
                "VALUES ('TEST', '2024-01-01', 'EQ', 100.0)"
            )
        )

    command.upgrade(cfg, "5e2b8c4d7a10")  # 010
    tables = set(inspect(engine).get_table_names())
    assert not tables & {"stock_master", "symbol_alias", "index_membership", "technical_indicators"}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM daily_prices")).scalar() == 1

    command.downgrade(cfg, "-1")
    assert "technical_indicators" in set(inspect(engine).get_table_names())
    command.upgrade(cfg, "head")  # upgrade -> downgrade -> upgrade works (the CI sequence)


def test_010_cleans_objects_the_old_code_recreated(tmp_path):
    """The real DB had these re-created by init_db(): 010 must remove them, rows included."""
    cfg, url = _alembic_config(tmp_path, "test_010_stale.db")
    command.upgrade(cfg, "094ee0ad95bf")  # 009
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE stock_master (symbol VARCHAR(50) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE symbol_alias (old_symbol VARCHAR(50) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE index_membership (id INTEGER PRIMARY KEY)"))
        conn.execute(text("ALTER TABLE daily_prices ADD COLUMN index_name VARCHAR(50)"))
        conn.execute(text("CREATE INDEX ix_daily_prices_index_name ON daily_prices (index_name)"))

    command.upgrade(cfg, "head")

    insp = inspect(engine)
    assert not set(insp.get_table_names()) & {"stock_master", "symbol_alias", "index_membership"}
    assert "index_name" not in {c["name"] for c in insp.get_columns("daily_prices")}


def test_011_creates_jump_flags_and_the_downgrade_removes_only_it(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_011.db")
    command.upgrade(cfg, "5e2b8c4d7a10")  # 010
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_prices (symbol, date, series, close) "
                "VALUES ('TEST', '2024-01-01', 'EQ', 100.0)"
            )
        )

    command.upgrade(cfg, "37ede384599a")  # 011
    assert "jump_flags" in set(inspect(engine).get_table_names())

    command.downgrade(cfg, "-1")
    assert "jump_flags" not in set(inspect(engine).get_table_names())
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM daily_prices")).scalar() == 1
    command.upgrade(cfg, "head")  # upgrade -> downgrade -> upgrade works (the CI sequence)


def test_012_drops_the_stored_adjusted_columns_and_the_downgrade_adds_them_back_empty(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_012.db")
    command.upgrade(cfg, "37ede384599a")  # 011
    engine = create_engine(url)
    columns = lambda: {c["name"] for c in inspect(engine).get_columns("daily_prices")}  # noqa: E731
    assert {"adj_open", "adj_high", "adj_low", "adj_close", "adj_volume"} <= columns()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_prices (symbol, date, series, close, adj_close) "
                "VALUES ('TEST', '2024-01-01', 'EQ', 100.0, 50.0)"
            )
        )

    command.upgrade(cfg, "cb677f447f7b")  # 012
    assert not {"adj_open", "adj_high", "adj_low", "adj_close", "adj_volume"} & columns()
    with engine.connect() as conn:  # the raw price is untouched
        assert conn.execute(text("SELECT close FROM daily_prices")).scalar() == 100.0

    command.downgrade(cfg, "37ede384599a")  # back to 011
    assert {"adj_open", "adj_high", "adj_low", "adj_close", "adj_volume"} <= columns()
    with engine.connect() as conn:  # added back empty
        assert conn.execute(text("SELECT adj_close FROM daily_prices")).scalar() is None
    command.upgrade(cfg, "cb677f447f7b")  # upgrade -> downgrade -> upgrade works


def test_013_drops_dead_columns_and_symbol_indexes_and_the_downgrade_restores_them(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_013.db")
    command.upgrade(cfg, "cb677f447f7b")  # 012
    engine = create_engine(url)

    def columns(table: str) -> set[str]:
        return {c["name"] for c in inspect(engine).get_columns(table)}

    def indexes(table: str) -> set[str]:
        return {i["name"] for i in inspect(engine).get_indexes(table)}

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_prices (symbol, date, series, close) "
                "VALUES ('T', '2024-01-02', 'EQ', 100)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO adj_factors (id, symbol, date, factor, ratio_kind, detected_at) "
                "VALUES (1, 'T', '2024-01-02', 0.5, 'material', '2024-01-02 00:00:00')"
            )
        )
        conn.execute(text("INSERT INTO securities (symbol, status) VALUES ('T', 'active')"))

    command.upgrade(cfg, "e1f2a3b4c5d6")  # 013
    assert not {"first_seen", "last_seen"} & columns("securities")
    assert "ratio_kind" not in columns("adj_factors")
    assert "ix_daily_prices_symbol" not in indexes("daily_prices")
    assert "ix_adj_factors_symbol" not in indexes("adj_factors")
    with engine.connect() as conn:  # rows survive
        assert conn.execute(text("SELECT close FROM daily_prices")).scalar() == 100
        assert conn.execute(text("SELECT factor FROM adj_factors")).scalar() == 0.5

    command.downgrade(cfg, "cb677f447f7b")  # back to 012
    assert {"first_seen", "last_seen"} <= columns("securities")
    assert "ix_daily_prices_symbol" in indexes("daily_prices")
    with engine.connect() as conn:  # every stored event was material, so it comes back so
        assert conn.execute(text("SELECT ratio_kind FROM adj_factors")).scalar() == "material"
    command.upgrade(cfg, "e1f2a3b4c5d6")  # upgrade -> downgrade -> upgrade works


def test_015_creates_backtest_jobs_and_downgrade_drops_it(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_015.db")
    command.upgrade(cfg, "a1b2c3d4e5f6")  # 014
    engine = create_engine(url)
    assert "backtest_jobs" not in inspect(engine).get_table_names()

    command.upgrade(cfg, "b2c3d4e5f6a7")  # 015
    assert "backtest_jobs" in inspect(engine).get_table_names()
    cols = {c["name"] for c in inspect(engine).get_columns("backtest_jobs")}
    assert {
        "id",
        "user_id",
        "name",
        "strategy_json",
        "params_json",
        "status",
        "run_id",
        "error_message",
        "created_at",
        "started_at",
        "finished_at",
    } <= cols

    command.downgrade(cfg, "a1b2c3d4e5f6")
    assert "backtest_jobs" not in inspect(engine).get_table_names()
    command.upgrade(cfg, "b2c3d4e5f6a7")
    assert "backtest_jobs" in inspect(engine).get_table_names()


def test_016_adds_password_hash_and_downgrade_drops_it(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_016.db")
    command.upgrade(cfg, "b2c3d4e5f6a7")  # 015
    engine = create_engine(url)
    assert "password_hash" not in {c["name"] for c in inspect(engine).get_columns("users")}

    command.upgrade(cfg, "c3d4e5f6a7b8")  # 016
    assert "password_hash" in {c["name"] for c in inspect(engine).get_columns("users")}

    command.downgrade(cfg, "b2c3d4e5f6a7")
    assert "password_hash" not in {c["name"] for c in inspect(engine).get_columns("users")}
    command.upgrade(cfg, "c3d4e5f6a7b8")
    assert "password_hash" in {c["name"] for c in inspect(engine).get_columns("users")}


def test_017_creates_and_drops_user_strategies(tmp_path):
    cfg, url = _alembic_config(tmp_path, "test_017.db")
    command.upgrade(cfg, "c3d4e5f6a7b8")  # 016
    engine = create_engine(url)
    assert "user_strategies" not in inspect(engine).get_table_names()

    command.upgrade(cfg, "d4e5f6a7b8c9")  # 017
    assert "user_strategies" in inspect(engine).get_table_names()
    cols = {c["name"] for c in inspect(engine).get_columns("user_strategies")}
    assert {
        "id",
        "user_id",
        "name",
        "description",
        "strategy_json",
        "created_at",
        "updated_at",
    } <= cols

    command.downgrade(cfg, "c3d4e5f6a7b8")
    assert "user_strategies" not in inspect(engine).get_table_names()
    command.upgrade(cfg, "d4e5f6a7b8c9")
    assert "user_strategies" in inspect(engine).get_table_names()
