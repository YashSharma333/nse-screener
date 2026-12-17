"""The ten-year price file for backtests (P5, task 2): build, read, and the indicators from it."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import run_pipeline
from config import settings
from src.backtest.prices import BacktestPricesMissingError, iter_price_batches, prices_token
from src.computation import cache_reader
from src.conditions import evaluate, parse_condition
from src.db.data_service import CacheBuildError, build_backtest_prices, compute_market_indicators
from src.db.models import Base, DailyPrice

# Three calendar years: far more than the two the indicator cache keeps.
DAYS = [date(2023, 1, 2) + timedelta(days=i) for i in range(1100) if (i % 7) < 5]
SYMBOLS = ["AAA", "BBB", "CCC"]


@pytest.fixture
def sqlite_db(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'prices.db'}")
    Base.metadata.create_all(engine)
    rng = np.random.default_rng(3)
    rows = []
    for number, symbol in enumerate(SYMBOLS):
        close = 100.0 + number * 20 + np.cumsum(rng.normal(0.05, 1.2, len(DAYS)))
        for day, price in zip(DAYS, close, strict=True):
            rows.append(
                DailyPrice(
                    symbol=symbol,
                    date=day,
                    series="EQ",
                    open=price - 0.2,
                    high=price + 1.0,
                    low=price - 1.0,
                    close=price,
                    volume=1000.0,
                )
            )
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add_all(rows)
        session.commit()
    return engine


@pytest.fixture
def built(sqlite_db, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(settings, "CACHE_BUILD_BATCH_SYMBOLS", 2)  # two batches of stocks
    with (
        patch("src.db.data_service.engine", sqlite_db),
        patch("src.db.data_service.check_connection", return_value=True),
    ):
        return build_backtest_prices()


def test_the_file_has_every_day_not_only_the_cache_window(built: Path) -> None:
    table = pq.read_table(built).to_pandas()
    assert built == settings.BACKTEST_PRICES_PATH
    assert table["date"].min() == DAYS[0]
    assert table["date"].max() == DAYS[-1]
    assert len(table) == len(DAYS) * len(SYMBOLS)


def test_the_columns_are_the_base_columns_and_no_indicators(built: Path) -> None:
    names = pq.read_schema(built).names
    assert names == list(settings.CACHE_BASE_COLUMNS)
    assert not any(name.startswith(("sma_", "ema_", "rsi_")) for name in names)


def test_the_meta_file_says_what_the_file_is(built: Path) -> None:
    meta = json.loads(built.with_suffix(".meta.json").read_text())
    assert meta["kind"] == "backtest_prices"
    assert meta["indicator_history_years"] is None
    assert meta["db_max_date"] == str(DAYS[-1])
    assert meta["row_count"] == len(DAYS) * len(SYMBOLS)


def test_batches_hold_whole_stocks_in_order(built: Path) -> None:
    batches = list(iter_price_batches(columns=["symbol", "date", "close"]))
    seen = [symbol for batch in batches for symbol in batch["symbol"].unique()]
    assert seen == SYMBOLS  # sorted, none split across two batches
    for batch in batches:
        for _, stock in batch.groupby("symbol"):
            assert len(stock) == len(DAYS)
            assert list(stock["date"]) == sorted(stock["date"])


def test_a_symbol_filter_reads_only_those_stocks(built: Path) -> None:
    got = {s for batch in iter_price_batches(symbols=["BBB"]) for s in batch["symbol"].unique()}
    assert got == {"BBB"}


def test_without_a_file_the_reader_says_what_to_run(tmp_path: Path) -> None:
    assert not settings.BACKTEST_PRICES_PATH.exists()
    with pytest.raises(BacktestPricesMissingError, match=r"run_pipeline\.py --backtest-prices"):
        list(iter_price_batches())
    with pytest.raises(BacktestPricesMissingError):
        prices_token()


def test_the_token_changes_when_the_file_is_rebuilt(built: Path) -> None:
    first = prices_token()
    assert str(DAYS[-1]) in first
    stat = built.stat()
    import os

    os.utime(built, (stat.st_atime, stat.st_mtime + 10))
    assert prices_token() != first


def test_an_empty_database_stops_the_build_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    Base.metadata.create_all(engine)
    with (
        patch("src.db.data_service.engine", engine),
        patch("src.db.data_service.check_connection", return_value=True),
        pytest.raises(CacheBuildError, match=r"empty|No price rows"),
    ):
        build_backtest_prices()
    assert not settings.BACKTEST_PRICES_PATH.exists()


def test_a_base_columns_table_gives_the_same_signals_as_the_cache_table(built: Path) -> None:
    """The engine computes indicators from the price file; the cache stores some of them.
    The two must agree, or a backtest would not match the scanner."""
    condition = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                {
                    "type": "compare",
                    "op": ">",
                    "left": {"type": "indicator", "name": "ema", "params": {"length": 20}},
                    "right": {"type": "indicator", "name": "sma", "params": {"length": 50}},
                },
                {
                    "type": "compare",
                    "op": ">",
                    "left": {"type": "field", "name": "close", "days_ago": 0},
                    "right": {"type": "indicator", "name": "sma", "params": {"length": 200}},
                },
                {
                    "type": "compare",
                    "op": ">",
                    "left": {"type": "indicator", "name": "rsi", "params": {"length": 14}},
                    "right": {"type": "number", "value": 50},
                },
                {
                    "type": "compare",
                    "op": ">=",
                    "left": {"type": "field", "name": "close", "days_ago": 0},
                    "right": {
                        "type": "window",
                        "stat": "max",
                        "length": 252,
                        "source": {"type": "field", "name": "high"},
                        "days_ago": 1,
                    },
                },
            ],
        }
    )
    base = pd.concat(list(iter_price_batches()), ignore_index=True)
    stored = compute_market_indicators(base)  # the cache table: base plus stored indicator columns
    assert any(name.startswith("sma_") for name in stored.columns)
    from_base = evaluate(condition, base[list(settings.CACHE_BASE_COLUMNS)])
    from_stored = evaluate(condition, stored)
    assert from_base.sum() > 0  # the check has something to compare
    pd.testing.assert_series_equal(from_base, from_stored, check_names=False)


def test_iter_stock_batches_accepts_another_file(built: Path) -> None:
    batches = list(cache_reader.iter_stock_batches(columns=["close"], cache_path=built))
    assert sum(len(b) for b in batches) == len(DAYS) * len(SYMBOLS)


def test_the_flag_builds_the_file_after_refreshing_the_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(run_pipeline, "setup_logging", lambda: None)
    monkeypatch.setattr(
        "src.etl.adjust.refresh_adjustment_events", lambda **kw: calls.append("events")
    )
    monkeypatch.setattr(
        "src.db.data_service.build_backtest_prices", lambda: calls.append("build") or Path("x")
    )
    run_pipeline.main(["--backtest-prices"])
    assert calls == ["events", "build"]


def test_the_flag_exits_1_when_the_build_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_pipeline, "setup_logging", lambda: None)
    monkeypatch.setattr("src.etl.adjust.refresh_adjustment_events", lambda **kw: 0)

    def fail() -> Path:
        raise CacheBuildError("boom")

    monkeypatch.setattr("src.db.data_service.build_backtest_prices", fail)
    with pytest.raises(SystemExit) as stopped:
        run_pipeline.main(["--backtest-prices"])
    assert stopped.value.code == 1
