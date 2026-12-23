"""Tests for the on-demand rs_line indicator and catalog exposure (Phase 7C)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from config import settings
from src.computation.indicators.calculator import rs_line
from src.computation.indicators.resolver import describe_indicators
from src.conditions import evaluate, parse_condition
from src.conditions.describe import uses_index


def _sample_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(10)]
    stocks = pd.DataFrame(
        {
            "symbol": ["AAA"] * 10,
            "date": days,
            "close": [100.0 + i * 2.0 for i in range(10)],
        }
    )
    benchmarks = pd.DataFrame(
        {
            "index_code": ["NIFTY 500"] * 10,
            "date": days,
            "close": [200.0 + i * 1.0 for i in range(10)],
        }
    )
    return stocks, benchmarks


def test_rs_line_is_in_catalog_and_not_precomputed() -> None:
    items = {item["name"]: item for item in describe_indicators()}
    assert "rs_line" in items
    assert items["rs_line"]["summary"] == "RS Line"
    param_names = [p["name"] for p in items["rs_line"]["parameters"]]
    assert param_names == ["source", "index"]
    assert "benchmark_close" not in param_names
    assert all(spec.name != "rs_line" for spec in settings.PRECOMPUTED_INDICATORS)


def test_rs_line_function_ratio_and_zero_guard() -> None:
    df = pd.DataFrame({"close": [100.0, 200.0, 300.0]})
    bench = pd.Series([50.0, 0.0, np.nan])
    result = rs_line(df, benchmark_close=bench)
    assert result.iloc[0] == pytest.approx(2.0)
    assert pd.isna(result.iloc[1])
    assert pd.isna(result.iloc[2])
    assert rs_line(df).isna().all()


def test_rs_line_works_in_condition_engine_and_triggers_benchmark_load() -> None:
    stocks, benchmarks = _sample_tables()
    node = parse_condition(
        {
            "type": "compare",
            "op": ">",
            "left": {"type": "indicator", "name": "rs_line", "params": {"index": "NIFTY 500"}},
            "right": {
                "type": "indicator",
                "name": "rs_line",
                "days_ago": 1,
                "params": {"index": "NIFTY 500"},
            },
        }
    )
    assert uses_index(node) is True
    passed = evaluate(node, stocks, benchmarks)
    assert passed.iloc[0] == False  # noqa: E712 — no previous day
    assert bool(passed.iloc[1:].all()) is True


def test_rs_line_has_no_lookahead() -> None:
    stocks, benchmarks = _sample_tables()
    node = parse_condition(
        {
            "type": "compare",
            "op": ">",
            "left": {"type": "indicator", "name": "rs_line"},
            "right": {"type": "number", "value": 0.52},
        }
    )
    first = evaluate(node, stocks, benchmarks).iloc[:6].tolist()
    mutated_bench = benchmarks.copy()
    mutated_bench.loc[6:, "close"] = 99999.0
    second = evaluate(node, stocks, mutated_bench).iloc[:6].tolist()
    assert second == first


def test_catalog_populates_dynamic_index_choices_for_rs_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api import catalog

    fake_benchmarks = pd.DataFrame(
        {
            "index_code": ["NIFTY 50", "NIFTY 500", "NIFTY MIDCAP 100", "NIFTY SMALLCAP 100"],
            "date": [date(2026, 1, 1)] * 4,
            "close": [22000.0, 20000.0, 50000.0, 15000.0],
        }
    )
    monkeypatch.setattr(catalog.cache_reader, "read_benchmarks", lambda: fake_benchmarks)
    built = catalog.build_catalog()
    rs_item = next(item for item in built["indicators"] if item["name"] == "rs_line")
    index_param = next(p for p in rs_item["parameters"] if p["name"] == "index")
    assert index_param["choices"] == [
        "NIFTY 50",
        "NIFTY 500",
        "NIFTY MIDCAP 100",
        "NIFTY SMALLCAP 100",
    ]
    assert index_param["default"] == settings.BENCHMARK_INDEX_CODE


def test_rs_line_supports_user_selected_index() -> None:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    stocks = pd.DataFrame({"symbol": ["AAA"] * 4, "date": days, "close": [100.0] * 4})
    benchmarks = pd.DataFrame(
        {
            "index_code": ["NIFTY 50"] * 4 + ["NIFTY SMALLCAP 100"] * 4,
            "date": days * 2,
            "close": [200.0] * 4 + [50.0] * 4,
        }
    )
    # 100 / 200 = 0.5 vs NIFTY 50; 100 / 50 = 2.0 vs NIFTY SMALLCAP 100
    vs_50 = parse_condition(
        {
            "type": "compare",
            "op": ">",
            "left": {"type": "indicator", "name": "rs_line", "params": {"index": "NIFTY 50"}},
            "right": {"type": "number", "value": 1.0},
        }
    )
    vs_small = parse_condition(
        {
            "type": "compare",
            "op": ">",
            "left": {
                "type": "indicator",
                "name": "rs_line",
                "params": {"index": "NIFTY SMALLCAP 100"},
            },
            "right": {"type": "number", "value": 1.0},
        }
    )
    assert not bool(evaluate(vs_50, stocks, benchmarks).any())
    assert bool(evaluate(vs_small, stocks, benchmarks).all())
