"""GET /api/stocks/{symbol} and POST /api/explain: bars, indicators, facts, limits, memory."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import stocks
from api.main import create_app
from config import settings
from src.computation import cache_reader
from src.db.data_service import compute_market_indicators

DAYS = 300


def _build_cache(parquet_file: Path) -> None:
    """A real cache for two stocks: AAA (EQ) rises by 1 a day, BBB (SM) falls by 0.1."""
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
        for symbol, step in (("AAA", 1.0), ("BBB", -0.1), ("M&M", 0.5))
        for i, day in enumerate(pd.bdate_range("2025-01-01", periods=DAYS))
        for price in [100.0 + step * i]
    ]
    built = compute_market_indicators(pd.DataFrame(rows))
    built.to_parquet(parquet_file, index=False)
    parquet_file.with_suffix(".meta.json").write_text(
        json.dumps({"db_max_date": built["date"].max().isoformat()})
    )


@pytest.fixture
def cache_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    parquet_file = tmp_path / "indicators.parquet"
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", parquet_file)
    _build_cache(parquet_file)
    return parquet_file


@pytest.fixture
def client() -> TestClient:
    stocks.reset_stock_cache()
    return TestClient(create_app())


def _get(client: TestClient, symbol: str = "AAA", **params: Any) -> Any:
    return client.get(f"/api/stocks/{symbol}", params=params)


def test_stock_bars_and_facts(client: TestClient, cache_file: Path) -> None:
    response = _get(client, days=250)

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AAA"
    assert body["series"] == "EQ"
    bars = body["bars"]
    assert len(bars) == 250
    assert bars[-1] == {
        "date": pd.bdate_range("2025-01-01", periods=DAYS)[-1].date().isoformat(),
        "open": 399.0,
        "high": 400.0,
        "low": 398.0,
        "close": 399.0,
        "volume": 1000.0 + 299,
    }
    assert [b["date"] for b in bars] == sorted(b["date"] for b in bars)
    assert set(body["indicators"]) == {"sma_50", "sma_200", "ema_20"}
    for series in body["indicators"].values():
        assert len(series) == len(bars)
    assert body["indicators"]["sma_50"][-1] == pytest.approx(sum(range(350, 400)) / 50)
    facts = body["facts"]
    # Same numbers the old detail view showed, worked out by hand from the fake prices.
    assert facts["high_52w"] == pytest.approx(398.0 + 1.0)  # highs to yesterday: 298 -> 399
    assert facts["low_52w"] == pytest.approx(100.0 + 47 - 1.0)  # lows of the 252 days to yesterday
    assert facts["avg_volume_20"] == pytest.approx(sum(1000.0 + i for i in range(280, 300)) / 20)
    assert facts["change_1d"] == pytest.approx((399.0 / 398.0 - 1.0) * 100.0)
    assert facts["market_cap_crore"] == pytest.approx(5e10 / settings.RUPEES_PER_CRORE)
    assert 0 <= facts["rsi_14"] <= 100


def test_stock_days_limits_bars(client: TestClient, cache_file: Path) -> None:
    assert len(_get(client, days=63).json()["bars"]) == 63
    assert len(_get(client, days=1).json()["bars"]) == 1
    assert len(_get(client).json()["bars"]) == 250  # the default window


def test_indicators_are_null_where_not_defined(client: TestClient, cache_file: Path) -> None:
    body = _get(client, days=DAYS).json()

    assert body["indicators"]["sma_200"][0] is None
    assert body["indicators"]["sma_200"][-1] is not None
    json.dumps(body, allow_nan=False)  # no NaN or inf anywhere


@pytest.mark.parametrize("symbol", ["aaa", " aaa ", "m&m"])
def test_lowercase_symbol_works(client: TestClient, cache_file: Path, symbol: str) -> None:
    response = _get(client, symbol)

    assert response.status_code == 200
    assert response.json()["symbol"] == symbol.strip().upper()


def test_unknown_symbol_404(client: TestClient, cache_file: Path) -> None:
    response = _get(client, "NOPE")

    assert response.status_code == 404
    assert response.json() == {"detail": "Unknown symbol"}


@pytest.mark.parametrize("days", [0, -1, settings.API_HISTORY_DAYS_MAX + 1, "abc"])
def test_days_out_of_range_422(client: TestClient, cache_file: Path, days: Any) -> None:
    response = _get(client, days=days)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("symbol", ["A" * 40, "AA%20A", "A.B", "A%3BB", "A%2FB"])
def test_odd_symbols_are_422_and_never_reach_the_cache(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch, symbol: str
) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the cache must not be read")

    monkeypatch.setattr(cache_reader, "load_with_indicators", fail)
    response = _get(client, symbol)

    assert response.status_code in (404, 422)
    if "/" not in symbol and "%2F" not in symbol:
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)


def test_stock_without_cache_is_503(client: TestClient, tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", tmp_path / "missing.parquet")

    response = _get(client)

    assert response.status_code == 503
    assert "No data" in response.json()["detail"]


def test_other_days_do_not_reload_the_stock(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Any] = []
    real = cache_reader.load_with_indicators

    def counting(specs: Any, symbols: Any = None, dates: Any = None) -> Any:
        calls.append(symbols)
        return real(specs, symbols=symbols, dates=dates)

    monkeypatch.setattr(cache_reader, "load_with_indicators", counting)

    _get(client, days=63)
    _get(client, days=250)

    assert calls == [["AAA"]]


def test_stock_cache_holds_at_most_the_set_number_of_stocks(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "API_STOCK_CACHE_ENTRIES", 2)

    for symbol in ("AAA", "BBB", "M&M"):
        _get(client, symbol)

    assert len(stocks._DETAILS) == 2


def test_a_new_cache_token_reloads(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Any] = []
    real = cache_reader.load_with_indicators
    monkeypatch.setattr(
        cache_reader,
        "load_with_indicators",
        lambda specs, symbols=None, dates=None: (calls.append(1), real(specs, symbols=symbols))[1],
    )
    _get(client)
    monkeypatch.setattr(stocks.deps, "cache_token", lambda: (1.0, "other"))
    _get(client)

    assert len(calls) == 2


# --- explain ---------------------------------------------------------------------------------

CLOSE = {"type": "field", "name": "close"}
SMA_50 = {"type": "indicator", "name": "sma", "params": {"length": 50}}


def _compare(op: str, **extra: Any) -> dict[str, Any]:
    return {"type": "compare", "op": op, "left": CLOSE, "right": SMA_50, **extra}


def _explain(client: TestClient, symbol: str, condition: Any) -> Any:
    return client.post("/api/explain", json={"symbol": symbol, "condition": condition})


def test_explain_lines_by_path(client: TestClient, cache_file: Path) -> None:
    tree = {
        "type": "group",
        "mode": "all",
        "children": [_compare(">"), _compare("<", enabled=False)],
    }

    response = _explain(client, "aaa", tree)

    assert response.status_code == 200
    lines = response.json()["lines"]
    assert [line["path"] for line in lines] == ["", "0", "1"]
    by_path = {line["path"]: line for line in lines}
    assert by_path["0"]["passed"] is True
    assert by_path["0"]["left"] == pytest.approx(399.0)
    assert by_path["0"]["right"] == pytest.approx(sum(range(350, 400)) / 50)
    assert by_path["1"]["on"] is False
    assert by_path["1"]["passed"] is None


def test_explain_unknown_symbol_404(client: TestClient, cache_file: Path) -> None:
    response = _explain(client, "NOPE", _compare(">"))

    assert response.status_code == 404
    assert response.json() == {"detail": "Unknown symbol"}


def test_explain_bad_tree_422_with_a_string(client: TestClient, cache_file: Path) -> None:
    response = _explain(client, "AAA", {"type": "nonsense"})

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_explain_all_rules_off_422(client: TestClient, cache_file: Path) -> None:
    response = _explain(client, "AAA", _compare(">", enabled=False))

    assert response.status_code == 422
    assert response.json() == {"detail": "Every rule is switched off"}


def test_explain_bad_symbol_or_body_422_with_a_string(client: TestClient, cache_file: Path) -> None:
    assert _explain(client, "A B", _compare(">")).status_code == 422
    response = client.post("/api/explain", json={"symbol": "AAA"})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_explain_without_cache_is_503(client: TestClient, tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", tmp_path / "missing.parquet")

    assert _explain(client, "AAA", _compare(">")).status_code == 503


def test_explain_values_are_json_safe(client: TestClient, cache_file: Path) -> None:
    tree = {"type": "compare", "op": ">", "left": CLOSE, "right": {"type": "number", "value": 1}}
    response = _explain(client, "BBB", tree)

    json.dumps(response.json(), allow_nan=False)
    assert not math.isnan(response.json()["lines"][0]["left"])


def test_explain_does_not_ask_for_the_detail_indicator_columns(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explain reads the history for the rule's own numbers, not the stock page's lines."""
    tree = {"type": "group", "mode": "all", "children": [_compare(">")]}
    expected = _explain(client, "AAA", tree).json()
    asked: list[list[Any]] = []
    real = cache_reader.load_with_indicators

    def spy(specs: Any, **kwargs: Any) -> pd.DataFrame:
        asked.append(list(specs))
        return real(specs, **kwargs)

    monkeypatch.setattr(stocks.deps.cache_reader, "load_with_indicators", spy)

    response = _explain(client, "AAA", tree)

    assert asked == [[]]
    assert response.json() == expected


def test_cold_loads_run_at_most_api_stock_loads_max_at_once(
    cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Waiting loads queue behind the limit; none is rejected and all finish."""
    import threading
    import time

    running = 0
    peak = 0
    lock = threading.Lock()
    real = cache_reader.load_with_indicators

    def slow(specs: Any, **kwargs: Any) -> pd.DataFrame:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.2)
        with lock:
            running -= 1
        return real(specs, **kwargs)

    monkeypatch.setattr(stocks.deps.cache_reader, "load_with_indicators", slow)
    results: list[int] = []
    threads = [
        threading.Thread(target=lambda s=s: results.append(len(stocks.load_history(s))))
        for s in ("AAA", "BBB", "AAA", "BBB", "M&M", "AAA")
    ]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 6
    assert peak == settings.API_STOCK_LOADS_MAX
