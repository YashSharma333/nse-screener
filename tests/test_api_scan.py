"""POST /api/scan: rows of every series, counts, status codes, one-at-a-time lock, result memory."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import scanning
from api.main import create_app
from api.routes import meta as meta_routes
from config import settings
from src.conditions import parse_condition
from src.conditions.scan import ScanResult, ScanTimeLimitError
from src.db.data_service import compute_market_indicators


def _build_cache(parquet_file: Path, days: int = 300) -> None:
    """A real cache for two stocks: AAA (EQ) rises, BBB (SM) falls."""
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
    meta_routes.reset_meta_cache()
    scanning.reset_scan_cache()
    return TestClient(create_app())


def _compare(left: dict[str, Any], op: str, right: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"type": "compare", "op": op, "left": left, "right": right, **extra}


CLOSE = {"type": "field", "name": "close"}
SMA_50 = {"type": "indicator", "name": "sma", "params": {"length": 50}}
# Above SMA 50 (AAA only) OR below it (BBB only): both series match, paths "", "0", "1".
EITHER = {
    "type": "group",
    "mode": "any",
    "children": [_compare(CLOSE, ">", SMA_50), _compare(CLOSE, "<", SMA_50)],
}
ABOVE = {"type": "group", "mode": "all", "children": [_compare(CLOSE, ">", SMA_50)]}


def _post(client: TestClient, condition: dict[str, Any]) -> Any:
    return client.post("/api/scan", json={"condition": condition})


def test_scan_returns_all_series_and_counts(client: TestClient, cache_file: Path) -> None:
    body = _post(client, EITHER).json()
    assert {row["series"] for row in body["rows"]} == {"EQ", "SM"}
    assert body["series_stocks"] == {"EQ": 1, "SM": 1}
    assert body["stocks_scanned"] == 2
    assert {"", "0", "1"} <= set(body["part_counts"])
    assert body["part_counts"]["0"] == {"EQ": 1, "SM": 0}
    assert body["part_counts"][""] == {"EQ": 1, "SM": 1}
    assert body["day"] == pd.bdate_range("2025-01-01", periods=300)[-1].date().isoformat()
    assert body["seconds"] >= 0


def test_scan_change_and_mcap_columns(client: TestClient, cache_file: Path) -> None:
    body = _post(client, ABOVE).json()
    assert [row["symbol"] for row in body["rows"]] == ["AAA"]
    row = body["rows"][0]
    assert row["close"] == pytest.approx(399.0)
    assert row["change_1d"] == pytest.approx(100 * 1 / 398)
    assert row["market_cap_crore"] == pytest.approx(5e10 / settings.RUPEES_PER_CRORE)
    assert body["value_columns"] == list(row["values"])
    assert len(body["value_columns"]) == 1  # the compared SMA; "% 1D" has its own field


def test_switched_off_compare_adds_no_value_column(client: TestClient, cache_file: Path) -> None:
    tree = {
        "type": "group",
        "mode": "all",
        "children": [
            _compare(CLOSE, ">", SMA_50),
            _compare(
                CLOSE,
                ">",
                {"type": "indicator", "name": "ema", "params": {"length": 20}},
                enabled=False,
            ),
        ],
    }
    assert len(_post(client, tree).json()["value_columns"]) == 1


def test_values_are_json_safe_when_a_number_is_nan(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["AAA"],
            "series": ["EQ"],
            "close": [math.nan],
            "market_cap": [math.inf],
            scanning._CHANGE_1D_NAME: [math.nan],
            "x": [1.5],
        }
    )
    fake = ScanResult(rows=frame, stocks_scanned=1, value_columns=["x", scanning._CHANGE_1D_NAME])
    monkeypatch.setattr(scanning, "scan", lambda *a, **k: fake)
    row = _post(client, ABOVE).json()["rows"][0]
    assert row == {
        "symbol": "AAA",
        "series": "EQ",
        "close": None,
        "change_1d": None,
        "market_cap_crore": None,
        "values": {"x": 1.5},
    }


def test_scan_all_rules_off_is_422(client: TestClient, cache_file: Path) -> None:
    off = {**ABOVE, "children": [{**ABOVE["children"][0], "enabled": False}]}
    response = _post(client, off)
    assert response.status_code == 422
    assert response.json() == {"detail": "Every rule is switched off"}


def test_scan_invalid_tree_is_422(client: TestClient, cache_file: Path) -> None:
    bad = _compare(CLOSE, ">", {"type": "indicator", "name": "no_such_indicator", "params": {}})
    response = _post(client, bad)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert "no_such_indicator" in response.json()["detail"]


def test_scan_without_cache_is_503(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", tmp_path / "missing.parquet")
    assert _post(client, ABOVE).status_code == 503


def test_second_scan_while_busy_is_429(client: TestClient, cache_file: Path) -> None:
    assert scanning._SCAN_LOCK.acquire(blocking=False)
    try:
        response = _post(client, ABOVE)
    finally:
        scanning._SCAN_LOCK.release()
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "5"
    assert response.json() == {"detail": "Another scan is running. Try again in a few seconds."}
    assert _post(client, ABOVE).status_code == 200  # the lock is free again


def test_a_cached_answer_is_served_while_a_scan_runs(client: TestClient, cache_file: Path) -> None:
    assert _post(client, ABOVE).status_code == 200
    assert scanning._SCAN_LOCK.acquire(blocking=False)
    try:
        assert _post(client, ABOVE).status_code == 200
    finally:
        scanning._SCAN_LOCK.release()


class _CountingScan:
    """Replacement for ``scan`` that counts calls and may raise."""

    def __init__(self, real: Any, error: Exception | None = None) -> None:
        self.calls = 0
        self.real = real
        self.error = error

    def __call__(self, *args: Any, **kwargs: Any) -> ScanResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.real(*args, **kwargs)


def test_time_limit_is_408_and_not_cached(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = _CountingScan(scanning.scan, ScanTimeLimitError(60, 61, 10))
    monkeypatch.setattr(scanning, "scan", stop)
    for _ in range(2):
        response = _post(client, ABOVE)
        assert response.status_code == 408
        assert "This scan was stopped after" in response.json()["detail"]
    assert stop.calls == 2
    assert not scanning._SCAN_LOCK.locked()


def test_same_condition_cached_until_cache_changes(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counting = _CountingScan(scanning.scan)
    monkeypatch.setattr(scanning, "scan", counting)
    first = _post(client, ABOVE).json()
    assert _post(client, ABOVE).json() == first
    assert counting.calls == 1
    stat = cache_file.stat()
    os.utime(cache_file, (stat.st_atime, stat.st_mtime + 10))
    _post(client, ABOVE)
    assert counting.calls == 2


def test_label_change_is_a_cache_hit_and_a_rule_change_is_not(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counting = _CountingScan(scanning.scan)
    monkeypatch.setattr(scanning, "scan", counting)
    _post(client, ABOVE)
    labelled = {**ABOVE, "label": "Trend", "children": [{**ABOVE["children"][0], "note": "n"}]}
    _post(client, labelled)
    assert counting.calls == 1
    changed = {**ABOVE, "children": [_compare(CLOSE, ">", {"type": "number", "value": 1})]}
    _post(client, changed)
    assert counting.calls == 2


def test_the_memory_keeps_at_most_scan_cache_entries(
    cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scanning.reset_scan_cache()
    monkeypatch.setattr(settings, "SCAN_CACHE_ENTRIES", 2)
    counting = _CountingScan(scanning.scan)
    monkeypatch.setattr(scanning, "scan", counting)
    trees = [
        parse_condition(_compare(CLOSE, ">", {"type": "number", "value": n})) for n in (1, 2, 3)
    ]
    for tree in trees:
        scanning.run_scan(tree)
    assert len(scanning._RESULTS) == 2
    scanning.run_scan(trees[0])  # the oldest was dropped, so it scans again
    assert counting.calls == 4


def test_an_unexpected_error_frees_the_lock_and_is_a_500(
    cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta_routes.reset_meta_cache()
    scanning.reset_scan_cache()
    broken = _CountingScan(scanning.scan, RuntimeError("boom"))
    monkeypatch.setattr(scanning, "scan", broken)
    quiet = TestClient(create_app(), raise_server_exceptions=False)

    assert _post(quiet, ABOVE).status_code == 500
    assert not scanning._SCAN_LOCK.locked()

    monkeypatch.setattr(scanning, "scan", _CountingScan(scanning.scan.real))
    assert _post(quiet, ABOVE).status_code == 200  # not 429: nothing holds the lock


@pytest.mark.parametrize("body", [[1, 2], "text", {}, {"condition": "x"}, {"condition": None}])
def test_a_bad_scan_body_is_a_422_with_a_text_detail(client: TestClient, body: Any) -> None:
    response = client.post("/api/scan", json=body)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    assert detail == "The body must be an object with a 'condition' that is an object"
