"""Tests for ui/data.py: the read-only, Streamlit-cached data layer of the scanner page."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st

from config import settings
from src.computation.indicators.resolver import ind
from src.conditions import parse_condition
from src.conditions import scan as scan_module
from src.conditions.scan import ScanTimeLimitError
from src.db.data_service import compute_market_indicators
from ui import data as ui_data

LIBRARY = Path(__file__).resolve().parent.parent / "strategies" / "library"

ABOVE_SMA_50 = parse_condition(
    {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "indicator", "name": "sma", "params": {"length": 50}},
    }
)


@pytest.fixture(autouse=True)
def _fresh_streamlit_cache():
    """Streamlit remembers results between tests; start each test from an empty memory."""
    st.cache_data.clear()
    yield
    st.cache_data.clear()


@pytest.fixture
def cache_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Point the default cache path at a temporary folder; return (parquet, meta) paths."""
    parquet_file = tmp_path / "indicators.parquet"
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", parquet_file)
    return parquet_file, parquet_file.with_suffix(".meta.json")


def _built_cache(
    parquet_file: Path, days: int = 300, row_group_size: int | None = None
) -> pd.DataFrame:
    """A real cache for two stocks written by the real builder function.

    AAA rises every day (close above its SMA 50); BBB falls (close below it).
    ``row_group_size`` splits the file into row groups (so a scan reads several batches).
    """
    rows = [
        {
            "symbol": symbol,
            "date": day.date(),
            "series": "EQ" if symbol == "AAA" else "SM",
            "open": price,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price,
            "volume": 1000.0 + i,
            "market_cap": 5e10,
        }
        for symbol, step in (("AAA", 1.0), ("BBB", -0.1))
        for i, day in enumerate(pd.bdate_range("2025-01-01", periods=days))
        for price in [100.0 + step * i]
    ]
    built = compute_market_indicators(pd.DataFrame(rows))
    built.to_parquet(parquet_file, index=False, row_group_size=row_group_size)
    parquet_file.with_suffix(".meta.json").write_text(
        json.dumps({"db_max_date": built["date"].max().isoformat()})
    )
    return built


def test_cache_invalidation_token_computation(cache_files: tuple[Path, Path]) -> None:
    parquet_file, meta_file = cache_files

    mtime, meta_hash = ui_data.get_cache_invalidation_token()
    assert mtime == 0.0
    assert meta_hash == "missing"

    parquet_file.write_text("fake parquet data")
    meta_file.write_text(json.dumps({"version": 2, "rows": 100}))
    mtime_1, hash_1 = ui_data.get_cache_invalidation_token()
    assert mtime_1 > 0.0
    assert len(hash_1) == 64  # SHA256 length

    meta_file.write_text(json.dumps({"version": 2, "rows": 200}))
    _mtime_2, hash_2 = ui_data.get_cache_invalidation_token()
    assert hash_2 != hash_1


def test_data_date_reads_only_the_meta_file(cache_files: tuple[Path, Path]) -> None:
    parquet_file, meta_file = cache_files
    assert ui_data.get_data_date() is None  # no cache yet

    parquet_file.write_text("not read")
    meta_file.write_text(json.dumps({"db_max_date": "2026-12-07"}))

    assert ui_data.get_data_date() == "2026-12-07"


def test_saved_scans_are_the_library_entry_conditions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "STRATEGY_LIBRARY_DIR", LIBRARY)

    scans = ui_data.saved_scans()

    assert "Swing Volume ATR Trailing" in scans
    assert all(node.kind == "true/false" for node in scans.values())


def test_a_broken_strategy_file_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "broken.json").write_text("{not json")
    monkeypatch.setattr(settings, "STRATEGY_LIBRARY_DIR", tmp_path)

    assert ui_data.saved_scans() == {}


def test_scan_finds_the_matches_of_the_newest_day(cache_files: tuple[Path, Path]) -> None:
    parquet_file, _meta = cache_files
    built = _built_cache(parquet_file)
    names_before = list(built.columns)

    result = ui_data.run_scan(ABOVE_SMA_50)

    assert list(result["rows"]["symbol"]) == ["AAA"]
    assert result["stocks"] == 2
    assert str(result["day"]) == built["date"].max().isoformat()
    assert result["values"] == [ui_data.CHANGE_1D, "SMA(close, 50)"]
    row = result["rows"].iloc[0]
    assert row[ui_data.CHANGE_1D] == pytest.approx((399.0 / 398.0 - 1) * 100)
    assert row["SMA(close, 50)"] == pytest.approx(sum(range(350, 400)) / 50)
    assert list(pd.read_parquet(parquet_file).columns) == names_before  # nothing was written


def test_scan_is_remembered_until_the_cache_file_changes(
    cache_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    parquet_file, meta_file = cache_files
    _built_cache(parquet_file)
    calls: list[int] = []
    real_scan = scan_module.scan

    def counting_scan(*args, **kwargs):
        calls.append(1)
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(ui_data, "scan", counting_scan)

    ui_data.run_scan(ABOVE_SMA_50)
    ui_data.run_scan(ABOVE_SMA_50)
    assert len(calls) == 1  # the second call is remembered: it never expires on a timer

    meta_file.write_text(meta_file.read_text().replace("}", ', "rows": 1}'))
    ui_data.run_scan(ABOVE_SMA_50)
    assert len(calls) == 2  # a new cache file means a new answer


def test_the_default_time_limit_leaves_room_for_slow_scans() -> None:
    """Saved scans take 6-14 s on the server and up to about 25 s under load."""
    assert settings.SCAN_TIME_LIMIT_SECONDS == 120
    assert settings.SCAN_TIME_LIMIT_MIN_SECONDS == 60
    assert settings.SCAN_TIME_LIMIT_SECONDS >= settings.SCAN_TIME_LIMIT_MIN_SECONDS


@pytest.mark.parametrize(
    ("setting", "used"), [(75, 75.0), (30, 60.0)], ids=["as set", "never below the minimum"]
)
def test_the_time_limit_setting_is_read_when_the_scan_runs(
    cache_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, setting: int, used: float
) -> None:
    parquet_file, _meta = cache_files
    _built_cache(parquet_file)
    limits: list[float | None] = []
    real_scan = scan_module.scan

    def recording_scan(*args, **kwargs):
        limits.append(kwargs.get("time_limit_seconds"))
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(ui_data, "scan", recording_scan)
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", setting)  # after import

    ui_data.run_scan(ABOVE_SMA_50)

    assert limits == [used]


def test_a_stopped_scan_says_so_and_is_never_remembered(
    cache_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    parquet_file, _meta = cache_files
    _built_cache(parquet_file, row_group_size=200)  # two stocks over three row groups
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)  # one row group per batch
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_MIN_SECONDS", 0)
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", 0)
    calls: list[int] = []
    real_scan = scan_module.scan

    def counting_scan(*args, **kwargs):
        calls.append(1)
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(ui_data, "scan", counting_scan)

    for _ in range(2):
        with pytest.raises(ScanTimeLimitError, match="This scan was stopped after"):
            ui_data.run_scan(ABOVE_SMA_50)
    assert len(calls) == 2  # the stopped scan was not remembered: it ran again

    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", 120)
    result = ui_data.run_scan(ABOVE_SMA_50)
    assert list(result["rows"]["symbol"]) == ["AAA"]
    assert len(calls) == 3


def test_the_library_scans_finish_well_inside_the_default_limit(
    cache_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every saved scan runs through the page with the default limit and is not stopped.

    The real cache takes 6-14 s per saved scan (bench.py in the PR); this proves the page path
    passes the default limit and that the saved scans finish far inside it."""
    parquet_file, _meta = cache_files
    _built_cache(parquet_file, row_group_size=200)
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    monkeypatch.setattr(settings, "STRATEGY_LIBRARY_DIR", LIBRARY)
    limits: list[float | None] = []
    real_scan = scan_module.scan

    def recording_scan(*args, **kwargs):
        limits.append(kwargs.get("time_limit_seconds"))
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(ui_data, "scan", recording_scan)
    scans = ui_data.saved_scans()

    for condition in scans.values():
        result = ui_data.run_scan(condition)
        assert result["stocks"] == 2
        assert result["seconds"] < settings.SCAN_TIME_LIMIT_SECONDS / 10

    assert len(scans) >= 3
    assert limits == [120.0] * len(scans)


def test_scan_without_a_cache_is_empty(cache_files: tuple[Path, Path]) -> None:
    result = ui_data.run_scan(ABOVE_SMA_50)

    assert result["rows"].empty
    assert result["day"] is None


def test_stock_history_covers_only_that_stock_with_the_detail_columns(
    cache_files: tuple[Path, Path],
) -> None:
    parquet_file, _meta = cache_files
    _built_cache(parquet_file)

    history = ui_data.get_stock_history("BBB")

    assert set(history["symbol"]) == {"BBB"}
    assert {spec.column for spec in ui_data.DETAIL_INDICATORS} <= set(history.columns)
    lines = ui_data.explain_match(ABOVE_SMA_50, history)
    assert lines == [
        {
            "text": "close > SMA(close, 50)",
            "passed": False,
            "left": pytest.approx(100.0 - 0.1 * 299),
            "right": pytest.approx(sum(100.0 - 0.1 * i for i in range(250, 300)) / 50),
        }
    ]


def test_symbol_indicators_come_from_the_cache_and_cover_only_that_symbol(
    cache_files: tuple[Path, Path],
) -> None:
    parquet_file, _meta = cache_files
    _built_cache(parquet_file)

    result = ui_data.get_symbol_indicators("BBB", (ind("rsi", length=9), ind("sma", length=50)))

    assert set(result["symbol"]) == {"BBB"}
    assert {"rsi_close_9", "sma_close_50"} <= set(result.columns)


def test_empty_cache_page_shows_the_command_and_has_no_button() -> None:
    """An empty page only tells the user what to run; it starts nothing (CL-06/CL-07)."""
    from streamlit.testing.v1 import AppTest

    from config.settings import PROJECT_ROOT

    at = AppTest.from_file(str(PROJECT_ROOT / "ui" / "Dashboard.py"), default_timeout=10)
    at.run()

    assert not at.exception
    assert any(
        "scripts/run_app.sh" in info.value and "python run_pipeline.py --update" in info.value
        for info in at.info
    )
    assert len(at.button) == 0
