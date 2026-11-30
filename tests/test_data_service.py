"""Unit tests for the Data Service layer and Parquet indicator caching."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.computation.indicators import INDICATORS_SCHEMA_VERSION
from src.db.data_service import (
    load_indicator_snapshot,
    load_raw_market_data,
    save_indicator_parquet_cache,
)


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "RELIANCE",
                "date": date(2024, 1, 10),
                "close": 2500.0,
                "rsi_14": 55.0,
                "golden_cross": False,
            },
            {
                "symbol": "RELIANCE",
                "date": date(2024, 1, 11),
                "close": 2520.0,
                "rsi_14": 57.0,
                "golden_cross": True,
            },
            {
                "symbol": "TCS",
                "date": date(2024, 1, 11),
                "close": 3800.0,
                "rsi_14": 62.0,
                "golden_cross": False,
            },
        ]
    )


def test_save_and_load_indicator_parquet_cache(tmp_path: Path):
    """Verify atomic write and fast reading of pre-computed indicators parquet cache."""
    cache_file = tmp_path / "processed" / "indicators.parquet"
    df = _sample_df()

    meta_dict = {
        "db_max_date": "2024-01-11",
        "adj_factors_count": 0,
        "adj_factors_max_detected_at": None,
        "benchmark_max_date": "2024-01-11",
        "indicators_schema_version": INDICATORS_SCHEMA_VERSION,
        "row_count": len(df),
    }

    save_indicator_parquet_cache(df, cache_path=cache_file, meta_dict=meta_dict)
    assert cache_file.exists()
    assert cache_file.with_suffix(".meta.json").exists()

    with patch("src.db.data_service.check_connection", return_value=False):
        snapshot, _, _, msg = load_indicator_snapshot(cache_path=cache_file, force_refresh=False)

    assert len(snapshot) == 2
    assert set(snapshot["symbol"]) == {"RELIANCE", "TCS"}
    assert "Parquet Cache" in msg
    rel_row = snapshot[snapshot["symbol"] == "RELIANCE"].iloc[0]
    assert rel_row["date"] == date(2024, 1, 11)
    assert bool(rel_row["golden_cross"]) is True


def test_cache_invalidation_reasons(tmp_path: Path):
    """F7: Test cache invalidation for each metadata mismatch."""
    cache_file = tmp_path / "indicators.parquet"
    meta_file = tmp_path / "indicators.meta.json"
    df = _sample_df()

    base_meta = {
        "db_max_date": "2024-01-11",
        "adj_factors_count": 2,
        "adj_factors_max_detected_at": "2024-01-10T12:00:00",
        "benchmark_max_date": "2024-01-11",
        "indicators_schema_version": INDICATORS_SCHEMA_VERSION,
        "row_count": len(df),
    }

    def _setup_cache(meta_override: dict):
        m = base_meta.copy()
        m.update(meta_override)
        df.to_parquet(cache_file, index=False)
        with meta_file.open("w", encoding="utf-8") as f:
            json.dump(m, f)

    # 1. Schema version changed
    _setup_cache({"indicators_schema_version": INDICATORS_SCHEMA_VERSION - 1})
    with (
        patch("src.db.data_service.check_connection", return_value=True),
        patch("src.db.data_service.get_db_cache_metadata", return_value=base_meta),
        patch(
            "src.db.data_service._build_cache_in_batches",
            return_value=(pd.DataFrame(), 0, "empty"),
        ) as rebuild,
    ):
        _, _, _, msg = load_indicator_snapshot(cache_path=cache_file)
        rebuild.assert_called_once()  # the stale cache really is rebuilt
        # Should not hit cache because schema version is old
        assert "Parquet Cache" not in msg

    # 2. Corporate actions count changed
    _setup_cache({"adj_factors_count": 0})
    with (
        patch("src.db.data_service.check_connection", return_value=True),
        patch("src.db.data_service.get_db_cache_metadata", return_value=base_meta),
        patch(
            "src.db.data_service._build_cache_in_batches",
            return_value=(pd.DataFrame(), 0, "empty"),
        ) as rebuild,
    ):
        _, _, _, msg = load_indicator_snapshot(cache_path=cache_file)
        rebuild.assert_called_once()  # the stale cache really is rebuilt
        assert "Parquet Cache" not in msg

    # 3. Benchmark max date changed
    _setup_cache({"benchmark_max_date": "2024-01-05"})
    with (
        patch("src.db.data_service.check_connection", return_value=True),
        patch("src.db.data_service.get_db_cache_metadata", return_value=base_meta),
        patch(
            "src.db.data_service._build_cache_in_batches",
            return_value=(pd.DataFrame(), 0, "empty"),
        ) as rebuild,
    ):
        _, _, _, msg = load_indicator_snapshot(cache_path=cache_file)
        rebuild.assert_called_once()  # the stale cache really is rebuilt
        assert "Parquet Cache" not in msg

    # 4. DB max date changed
    _setup_cache({"db_max_date": "2024-01-08"})
    with (
        patch("src.db.data_service.check_connection", return_value=True),
        patch("src.db.data_service.get_db_cache_metadata", return_value=base_meta),
        patch(
            "src.db.data_service._build_cache_in_batches",
            return_value=(pd.DataFrame(), 0, "empty"),
        ) as rebuild,
    ):
        _, _, _, msg = load_indicator_snapshot(cache_path=cache_file)
        rebuild.assert_called_once()  # the stale cache really is rebuilt
        assert "Parquet Cache" not in msg

    # 5. Perfect match -> Cache hit!
    _setup_cache({})
    with (
        patch("src.db.data_service.check_connection", return_value=True),
        patch("src.db.data_service.get_db_cache_metadata", return_value=base_meta),
    ):
        _, _, _, msg = load_indicator_snapshot(cache_path=cache_file)
        assert "Parquet Cache" in msg


def test_load_raw_market_data_when_offline_returns_empty_no_demo_data():
    """Verify demo dataset is completely removed; offline DB returns empty dataframe with notice."""
    with patch("src.db.data_service.check_connection", return_value=False):
        df, is_live, msg = load_raw_market_data()

    assert df.empty
    assert is_live is False
    assert "MySQL offline" in msg
    assert "Demo" not in msg


def test_data_service_db_path_with_sqlite(tmp_path: Path):
    """Test get_db_cache_metadata, load_raw_market_data, and live snapshot on SQLite."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.db.data_service import (
        get_db_cache_metadata,
    )
    from src.db.models import Base, BenchmarkPrice, DailyPrice

    db_file = tmp_path / "test_ds.db"
    test_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(test_engine)
    session_factory = sessionmaker(bind=test_engine)

    # Seed daily_prices and benchmark_prices
    with session_factory() as session:
        for i in range(65):
            d = date(2024, 1, 1) + pd.Timedelta(days=i)
            session.add(
                DailyPrice(
                    symbol="TCS",
                    date=d,
                    open=3500.0 + i,
                    high=3550.0 + i,
                    low=3480.0 + i,
                    close=3520.0 + i,
                    prev_close=3510.0 + i,
                    volume=100_000 + i * 10,
                )
            )
            session.add(
                BenchmarkPrice(
                    index_code="NIFTY 500",
                    date=d,
                    close=20050.0 + i,
                    source="NSE_ARCHIVE",
                )
            )
        session.commit()

    with (
        patch("src.db.data_service.engine", test_engine),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        meta = get_db_cache_metadata()
        assert meta["db_max_date"] is not None
        assert meta["benchmark_max_date"] is not None

        raw_df, is_live, _msg = load_raw_market_data()
        assert not raw_df.empty
        assert is_live is True
        assert len(raw_df) == 65


def test_load_raw_market_data_adjusts_from_raw_prices_and_events(tmp_path) -> None:
    """Adjusted prices are computed from raw prices and adj_factors (nothing adjusted is stored)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.db.data_service import load_raw_market_data
    from src.db.models import AdjFactor, Base, DailyPrice

    test_engine = create_engine(f"sqlite:///{tmp_path / 'adj.db'}")
    Base.metadata.create_all(test_engine)
    with sessionmaker(bind=test_engine)() as session:
        for symbol, closes in (("SPLITCO", (200.0, 100.0)), ("PLAIN", (50.0, 51.0))):
            for day, close in zip((date(2024, 5, 1), date(2024, 5, 2)), closes, strict=True):
                session.add(
                    DailyPrice(
                        symbol=symbol, date=day, open=close, high=close, low=close,
                        close=close, prev_close=close, volume=1000,
                    )
                )  # fmt: skip
        session.add(AdjFactor(symbol="SPLITCO", date=date(2024, 5, 2), factor=0.5))
        session.commit()

    with (
        patch("src.db.data_service.engine", test_engine),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        df, _live, _msg = load_raw_market_data()

    by_symbol = {s: g.sort_values("date") for s, g in df.groupby("symbol")}
    assert by_symbol["SPLITCO"]["close"].tolist() == [100.0, 100.0]
    assert by_symbol["SPLITCO"]["volume"].tolist() == [2000.0, 1000.0]
    assert by_symbol["PLAIN"]["close"].tolist() == [50.0, 51.0]


def test_indicator_schema_version_bumped_and_cache_rebuilds(tmp_path: Path) -> None:
    """Schema version is 7; a cache with version 4 is rebuilt (for real, from a small SQLite
    database) and its metadata then carries the new version."""
    assert INDICATORS_SCHEMA_VERSION == 7

    cache_file = tmp_path / "cache" / "indicators.parquet"
    meta_file = cache_file.with_suffix(".meta.json")
    cache_file.parent.mkdir()
    pd.DataFrame([{"symbol": "TCS", "date": date(2024, 1, 1), "close": 3800.0}]).to_parquet(
        cache_file
    )
    meta_file.write_text(
        json.dumps(
            {
                "indicators_schema_version": 4,
                "db_max_date": "2024-01-01",
                "indicator_history_years": 2,
            }
        ),
        encoding="utf-8",
    )

    # check_connection is patched so the test never reaches a real MySQL (issue #149).
    db = _batch_world(tmp_path)
    with (
        patch("src.db.data_service.engine", db),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        _snapshot, _full, _is_live, _msg = load_indicator_snapshot(
            cache_path=cache_file, force_refresh=False
        )

    updated_meta = json.loads(meta_file.read_text(encoding="utf-8"))
    assert updated_meta["indicators_schema_version"] == 7
    assert "AAA" in set(pd.read_parquet(cache_file)["symbol"])  # really rebuilt


def test_cache_keeps_market_cap_and_leaves_it_empty_before_2024_02_01(tmp_path: Path) -> None:
    """Market cap is NULL before 2024-02-01 in the database and must stay empty in the cache.

    Built from a small SQLite database into tmp_path, so the test never reads the real cache.
    """
    import pyarrow.parquet as pq
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.db.data_service import compute_market_indicators
    from src.db.models import Base, DailyPrice

    test_engine = create_engine(f"sqlite:///{tmp_path / 'mcap.db'}")
    Base.metadata.create_all(test_engine)
    days = [date(2024, 1, 22) + pd.Timedelta(days=i) for i in range(20)]
    with sessionmaker(bind=test_engine)() as session:
        for i, day in enumerate(days):
            cap = None if day < date(2024, 2, 1) else 1_000_000.0 + i  # NSE gives none before
            session.add(
                DailyPrice(
                    symbol="TCS", date=day, open=100.0, high=101.0, low=99.0, close=100.0 + i,
                    prev_close=100.0, volume=1000, market_cap=cap,
                )
            )  # fmt: skip
        session.commit()

    with (
        patch("src.db.data_service.engine", test_engine),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        raw, _live, _msg = load_raw_market_data()
    cache_file = tmp_path / "indicators.parquet"
    save_indicator_parquet_cache(
        compute_market_indicators(raw), cache_path=cache_file, meta_dict={}
    )

    assert "market_cap" in pq.read_schema(cache_file).names
    cached = pd.read_parquet(cache_file, columns=["date", "market_cap"])
    before = cached[pd.to_datetime(cached["date"]) < pd.Timestamp("2024-02-01")]
    after = cached[pd.to_datetime(cached["date"]) >= pd.Timestamp("2024-02-01")]
    assert len(before) == 10 and before["market_cap"].isna().all()  # never guessed
    assert len(after) == 10 and after["market_cap"].notna().all()


def test_a_renamed_stock_is_one_series_in_the_indicator_input(tmp_path) -> None:
    """OLDNAME -> NEWNAME (same issuer): the cache input has only NEWNAME with every date, and
    a split filed under the new name also adjusts the old name's rows. Raw rows never change."""
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from src.db.models import AdjFactor, Base, DailyPrice, SymbolChange

    test_engine = create_engine(f"sqlite:///{tmp_path / 'renamed.db'}")
    Base.metadata.create_all(test_engine)
    rows = [
        ("OLDNAME", date(2024, 5, 1), 200.0, "INE123A01011"),
        ("OLDNAME", date(2024, 5, 2), 200.0, "INE123A01011"),
        ("NEWNAME", date(2024, 5, 3), 200.0, "INE123A01029"),  # new ISIN suffix, same issuer
        ("NEWNAME", date(2024, 5, 6), 100.0, "INE123A01029"),  # 2:1 split on 6 May
    ]
    with sessionmaker(bind=test_engine)() as session:
        for symbol, day, close, isin in rows:
            session.add(
                DailyPrice(
                    symbol=symbol, date=day, isin=isin, open=close, high=close, low=close,
                    close=close, prev_close=close, volume=1000,
                )
            )  # fmt: skip
        session.add(
            SymbolChange(
                old_symbol="OLDNAME", new_symbol="NEWNAME", effective_date=date(2024, 5, 3)
            )
        )
        session.add(AdjFactor(symbol="NEWNAME", date=date(2024, 5, 6), factor=0.5))
        session.commit()

    with (
        patch("src.db.data_service.engine", test_engine),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        df, _live, _msg = load_raw_market_data()

    assert list(df["symbol"]) == ["NEWNAME"] * 4
    assert list(df["date"]) == [r[1] for r in rows]
    assert df["close"].tolist() == [100.0, 100.0, 100.0, 100.0]  # the split reaches OLDNAME rows
    with sessionmaker(bind=test_engine)() as session:  # raw rows keep their own names
        stored = session.execute(select(DailyPrice.symbol, DailyPrice.close)).all()
    assert [s for s, _ in stored] == ["OLDNAME", "OLDNAME", "NEWNAME", "NEWNAME"]
    assert [float(c) for _, c in stored] == [200.0, 200.0, 200.0, 100.0]


def test_a_failed_cache_write_raises_and_keeps_the_old_cache(tmp_path: Path, monkeypatch) -> None:
    """Regression (#164): a write error (full disk) used to be logged and swallowed."""
    import pytest

    from src.db.data_service import CacheBuildError

    cache_file = tmp_path / "indicators.parquet"
    save_indicator_parquet_cache(_sample_df(), cache_path=cache_file, meta_dict={"v": "old"})
    old = pd.read_parquet(cache_file)

    def disk_full(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", disk_full)
    with pytest.raises(CacheBuildError, match="No space left"):
        save_indicator_parquet_cache(_sample_df(), cache_path=cache_file, meta_dict={})

    monkeypatch.undo()
    pd.testing.assert_frame_equal(pd.read_parquet(cache_file), old)  # old cache untouched
    assert not list(tmp_path.glob("*.tmp"))  # no half-written file left behind


def test_a_database_error_while_reading_prices_stops_the_build(tmp_path: Path) -> None:
    """Regression (#164): a SQL error used to become an empty table and a 'successful' build."""
    import pytest
    from sqlalchemy import create_engine

    from src.db.data_service import CacheBuildError

    no_tables = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")  # daily_prices missing
    with (
        patch("src.db.data_service.engine", no_tables),
        patch("src.db.data_service.check_connection", return_value=True),
        pytest.raises(CacheBuildError, match="daily_prices"),
    ):
        load_raw_market_data()


def _batch_world(tmp_path: Path):
    """A small database with the cases batching must get right (see the test docstrings)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.db.models import AdjFactor, Base, DailyPrice, SymbolChange

    db = create_engine(f"sqlite:///{tmp_path / 'batches.db'}")
    Base.metadata.create_all(db)
    days = [date(2024, 3, 1) + pd.Timedelta(days=i) for i in range(40)]
    with sessionmaker(bind=db)() as session:

        def add(symbol: str, part: list, isin: str, base: float, volume: int | None = 1000):
            for i, day in enumerate(part):
                close = base + i
                session.add(
                    DailyPrice(
                        symbol=symbol, date=day, isin=isin, open=close, high=close + 1,
                        low=close - 1, close=close, prev_close=close, volume=volume,
                        market_cap=1_000_000 + i,
                    )
                )  # fmt: skip

        add("OLDNAME", days[:20], "INE123A01011", 200.0)  # renamed to NEWNAME on day 20
        add("NEWNAME", days[20:], "INE123A01029", 100.0)  # new ISIN suffix, same issuer
        session.add(
            SymbolChange(old_symbol="OLDNAME", new_symbol="NEWNAME", effective_date=days[20])
        )
        session.add(AdjFactor(symbol="NEWNAME", date=days[30], factor=0.5))  # split after rename
        add("MERGED", days[:15], "INE111B01011", 50.0)  # 'rename' to another issuer: not joined
        add("ACQUIRER", days[15:], "INE999C01011", 70.0)
        session.add(
            SymbolChange(old_symbol="MERGED", new_symbol="ACQUIRER", effective_date=days[15])
        )
        add("NOVOL", days, "INE555D01011", 30.0, volume=None)  # missing volume: double column
        add("AAA", days, "INE000E01011", 10.0)
        session.commit()
    return db


def _build(db, cache_file: Path, batch: int, monkeypatch) -> tuple[pd.DataFrame, pd.DataFrame]:
    from config import settings

    monkeypatch.setattr(settings, "CACHE_BUILD_BATCH_SYMBOLS", batch)
    with (
        patch("src.db.data_service.engine", db),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        snapshot, _full, _live, _msg = load_indicator_snapshot(
            cache_path=cache_file, force_refresh=True, snapshot_only=True
        )
    built = pd.read_parquet(cache_file).sort_values(["symbol", "date"]).reset_index(drop=True)
    return built, snapshot


def test_a_cache_built_in_batches_equals_one_built_in_one_go(tmp_path: Path, monkeypatch) -> None:
    """#166: batching (to save memory) must not change one value of the cache: renames joined,
    an event under the new name adjusting old rows, an unjoined 'rename', a missing volume."""
    db = _batch_world(tmp_path)
    one_go, snap_one = _build(db, tmp_path / "one" / "indicators.parquet", 1000, monkeypatch)
    batched, snap_batched = _build(db, tmp_path / "batched" / "indicators.parquet", 1, monkeypatch)

    pd.testing.assert_frame_equal(batched, one_go)
    pd.testing.assert_frame_equal(
        snap_batched.sort_values("symbol").reset_index(drop=True),
        snap_one.sort_values("symbol").reset_index(drop=True),
    )
    assert set(one_go["symbol"]) == {"AAA", "ACQUIRER", "MERGED", "NEWNAME", "NOVOL"}
    new = one_go[one_go["symbol"] == "NEWNAME"]
    assert len(new) == 40 and new["close"].iloc[0] == 100.0  # 200 x the later 0.5 split
    assert one_go["volume"].dtype == "float64"  # NOVOL's missing volume, like a one-go build


def test_the_cache_build_reads_the_database_in_small_groups(tmp_path: Path, monkeypatch) -> None:
    """#166: never one query for every stock; a renamed stock's names always come together."""
    import src.db.data_service as dsv

    db = _batch_world(tmp_path)
    groups: list[list[str]] = []
    real_read = dsv._read_prices

    def spy(conn, names, start, end):
        groups.append(sorted(names))
        return real_read(conn, names, start, end)

    monkeypatch.setattr(dsv, "_read_prices", spy)
    _build(db, tmp_path / "c" / "indicators.parquet", 2, monkeypatch)

    assert max(len(g) for g in groups) <= 3  # 2 stocks; a renamed one brings its old name
    assert any({"NEWNAME", "OLDNAME"} <= set(group) for group in groups)
    every_name = sorted(name for group in groups for name in group)
    assert every_name == ["AAA", "ACQUIRER", "MERGED", "NEWNAME", "NOVOL", "OLDNAME"]


def test_a_failed_window_lookup_stops_the_build(tmp_path: Path) -> None:
    """#171: the build used to fall back to every date (10 years in one DataFrame)."""
    import pytest
    from sqlalchemy import create_engine

    from src.db.data_service import CacheBuildError

    no_tables = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    with (
        patch("src.db.data_service.engine", no_tables),
        patch("src.db.data_service.check_connection", return_value=True),
        pytest.raises(CacheBuildError, match="window"),
    ):
        load_indicator_snapshot(
            cache_path=tmp_path / "x" / "indicators.parquet", force_refresh=True
        )


def test_the_cache_build_batch_size_setting() -> None:
    from config import settings

    assert settings.CACHE_BUILD_BATCH_SYMBOLS == 50
