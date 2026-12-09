"""The scanner page (ui/Dashboard.py) run end to end with Streamlit's AppTest, offline."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from config import settings
from ui.components import condition_panel
from ui.components.results_view import MARKET_CAP_CRORE, apply_universe, results_table
from ui.components.stock_detail import latest_facts

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAGE = str(PROJECT_ROOT / "ui" / "Dashboard.py")
DAYS = list(pd.bdate_range("2025-01-01", periods=60).date)


@pytest.fixture(autouse=True)
def _fresh_streamlit_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Three stocks: UP rises (EQ), DOWN falls (EQ), SME rises (SM)."""
    rows = [
        {
            "symbol": symbol,
            "date": day,
            "series": series,
            "open": price,
            "high": price + 1,
            "low": price - 1,
            "close": price,
            "volume": 1000.0,
            "market_cap": cap,
        }
        for symbol, series, step, cap in (
            ("UP", "EQ", 1.0, 2e10),
            ("DOWN", "EQ", -0.5, 2e10),
            ("SME", "SM", 1.0, 1e9),
        )
        for i, day in enumerate(DAYS)
        for price in [100.0 + step * i]
    ]
    path = tmp_path / "indicators.parquet"
    pd.DataFrame(rows).to_parquet(path, index=False)
    path.with_suffix(".meta.json").write_text(json.dumps({"db_max_date": str(DAYS[-1])}))
    library = tmp_path / "library"
    library.mkdir()
    (library / "trend.json").write_text(
        json.dumps(
            {
                "name": "Close above SMA 20",
                "description": "test scan",
                "entry": {
                    "condition": {
                        "type": "group",
                        "mode": "all",
                        "children": [
                            {
                                "type": "compare",
                                "op": ">",
                                "left": {"type": "field", "name": "close"},
                                "right": {
                                    "type": "indicator",
                                    "name": "sma",
                                    "params": {"length": 20},
                                },
                            },
                            {
                                "type": "compare",
                                "op": ">",
                                "left": {"type": "field", "name": "volume"},
                                "right": {"type": "number", "value": 100},
                            },
                        ],
                    }
                },
                "exit": {"stop_loss_type": "percentage", "stop_loss_value": 5.0},
            }
        )
    )
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "STRATEGY_LIBRARY_DIR", library)
    return path


def _run(at: AppTest | None = None) -> AppTest:
    at = at or AppTest.from_file(PAGE, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    return at


def test_opening_the_page_reads_no_parquet(cache, monkeypatch: pytest.MonkeyPatch) -> None:
    """Before Run scan the page reads only the meta file (low memory by design)."""
    import pyarrow.parquet as pq

    def refuse(*_args, **_kwargs):
        raise AssertionError("the page read the cache before a scan was asked for")

    monkeypatch.setattr(pq.ParquetFile, "read_row_group", refuse)
    monkeypatch.setattr(pq, "read_table", refuse)

    at = _run()

    assert any("No scan yet" in sub.value for sub in at.subheader)
    assert at.selectbox(key="scan_choice").value == "Close above SMA 20"
    assert len(at.checkbox) == 2  # one tick box per part


def test_run_scan_shows_only_the_matching_eq_stocks(cache) -> None:
    at = _run()
    at.button[0].click()  # the form's Run scan button
    at = _run(at)

    table = at.dataframe[0].value
    assert list(table["Symbol"]) == ["UP"]  # DOWN fails, SME is not in the default EQ series
    assert {"Close", "% 1D", "SMA(close, 20)", MARKET_CAP_CRORE} <= set(table.columns)
    assert any("1 matches" in sub.value for sub in at.subheader)


def test_unticking_a_part_and_adding_a_series_changes_the_scan(cache) -> None:
    at = _run()
    at.checkbox[0].uncheck()  # drop "close > SMA 20": only "volume > 100" is left
    at.multiselect[0].set_value(["EQ", "SM"])
    at.button[0].click()
    at = _run(at)

    assert sorted(at.dataframe[0].value["Symbol"]) == ["DOWN", "SME", "UP"]


def test_page_has_no_button_that_loads_or_rebuilds_data(cache) -> None:
    """The UI is read-only: no Sync or Update button exists (CL-06)."""
    at = _run()
    labels = [b.label for b in at.button]
    assert not any("Sync" in label or "Update" in label for label in labels), labels


def test_a_bad_custom_condition_shows_the_error_and_scans_nothing(cache) -> None:
    at = _run()
    at.selectbox(key="scan_choice").set_value(condition_panel.CUSTOM)
    at = _run(at)
    at.text_area[0].input('{"type": "compare", "op": ">"}')
    at.button[0].click()
    at = _run(at)

    assert any("Invalid condition" in error.value for error in at.error)
    assert any("No scan yet" in sub.value for sub in at.subheader)


def test_a_scan_stopped_at_the_time_limit_shows_why_and_can_run_again(
    cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One row group per stock and one row group per batch: three batches, checked between.
    pd.read_parquet(cache).to_parquet(cache, index=False, row_group_size=60)
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_MIN_SECONDS", 0)
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", 0)
    at = _run()
    at.button[0].click()
    at = _run(at)

    assert any("This scan was stopped after" in warning.value for warning in at.warning)
    assert any("Simplify the condition" in warning.value for warning in at.warning)
    assert not at.dataframe
    assert not at.error

    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", 120)
    at.button[0].click()
    at = _run(at)
    assert list(at.dataframe[0].value["Symbol"]) == ["UP"]  # nothing stopped was remembered


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
def test_universe_filter_uses_crores_and_keeps_unknown_caps_at_zero() -> None:
    rows = pd.DataFrame(
        {
            "symbol": ["A", "B", "C"],
            "series": ["EQ", "EQ", "SM"],
            "market_cap": [600 * settings.RUPEES_PER_CRORE, None, 1e12],
        }
    )

    assert list(apply_universe(rows, ("EQ",), 0)["symbol"]) == ["A", "B"]
    assert list(apply_universe(rows, ("EQ",), 500)["symbol"]) == ["A"]
    assert list(apply_universe(rows, (), 0)["symbol"]) == ["A", "B", "C"]


def test_results_table_shows_market_cap_in_crores() -> None:
    rows = pd.DataFrame(
        {
            "symbol": ["B", "A"],
            "series": ["EQ", "EQ"],
            "close": [1.0, 2.0],
            "market_cap": [3e10, None],
            "% 1D": [1.0, -1.0],
        }
    )
    table = results_table(rows, ["% 1D"])

    assert list(table.columns) == ["Symbol", "Series", "Close", "% 1D", MARKET_CAP_CRORE]
    assert list(table["Symbol"]) == ["A", "B"]
    assert table.loc[1, MARKET_CAP_CRORE] == 3000


def test_latest_facts_show_dashes_for_unknown_values() -> None:
    history = pd.DataFrame(
        {
            "symbol": ["X", "X"],
            "date": DAYS[:2],
            "close": [100.0, 110.0],
            "volume": [10.0, 20.0],
            "market_cap": [None, 5e10],
        }
    )
    facts = dict(latest_facts(history))

    assert facts["Close"] == "₹110.00"
    assert facts["% 1D"] == "+10.00%"
    assert facts["RSI 14"] == "—"
    assert facts["Market cap"] == "₹5,000 cr"


def test_a_saved_at_least_two_group_keeps_its_mode(cache) -> None:
    """The match switch offers every group mode, so a saved "at least two" is not turned into
    "all"; with one part left it says why instead of scanning."""
    library = settings.STRATEGY_LIBRARY_DIR
    spec = json.loads((library / "trend.json").read_text())
    spec["entry"]["condition"]["mode"] = "any_2"
    (library / "trend.json").write_text(json.dumps(spec))

    at = _run()
    assert at.radio[0].value == "any_2"

    at.checkbox[0].uncheck()
    at.button[0].click()
    at = _run(at)
    assert any("at least 2 children" in error.value for error in at.error)
