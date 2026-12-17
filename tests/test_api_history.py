"""POST /api/history: the stock-by-day grid, status codes, shared lock, result memory, caps."""

from __future__ import annotations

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
from src.conditions.scan import ScanTimeLimitError
from tests.test_api_scan import ABOVE, CLOSE, EITHER, _build_cache, _compare

DAYS = list(pd.bdate_range("2025-01-01", periods=300).date)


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


def _post(client: TestClient, condition: dict[str, Any], **extra: Any) -> Any:
    return client.post("/api/history", json={"condition": condition, **extra})


class _CountingHistory:
    """Replacement for ``history_matches`` that counts calls and may raise."""

    def __init__(self, real: Any, error: Exception | None = None) -> None:
        self.calls = 0
        self.real = real
        self.error = error

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.real(*args, **kwargs)


def test_history_returns_the_grid_for_the_last_days(client: TestClient, cache_file: Path) -> None:
    body = _post(client, EITHER, days=5).json()
    assert body["days"] == [d.isoformat() for d in DAYS[-5:]]
    assert body["counts"] == [2, 2, 2, 2, 2]
    assert body["total_stocks"] == 2
    assert body["truncated"] is False
    assert body["data_date"] == DAYS[-1].isoformat()
    assert body["stocks_scanned"] == 2
    assert body["seconds"] >= 0
    rows = {row["symbol"]: row for row in body["rows"]}
    assert rows["AAA"] == {"symbol": "AAA", "series": "EQ", "days_hit": [0, 1, 2, 3, 4]}
    assert rows["BBB"]["series"] == "SM"


def test_a_rule_that_matches_nothing_keeps_the_day_headers(
    client: TestClient, cache_file: Path
) -> None:
    never = _compare(CLOSE, "<", {"type": "number", "value": 0})
    body = _post(client, never, days=4).json()
    assert len(body["days"]) == 4
    assert body["counts"] == [0, 0, 0, 0]
    assert body["rows"] == []
    assert body["total_stocks"] == 0


def test_missing_days_means_the_default(client: TestClient, cache_file: Path) -> None:
    body = _post(client, EITHER).json()
    assert len(body["days"]) == settings.API_HISTORY_GRID_DAYS_DEFAULT


@pytest.mark.parametrize("days", [0, -1, 121, "x", 1.5])
def test_days_outside_the_range_is_422(client: TestClient, cache_file: Path, days: Any) -> None:
    response = _post(client, EITHER, days=days)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_the_largest_allowed_days_works(client: TestClient, cache_file: Path) -> None:
    body = _post(client, EITHER, days=settings.API_HISTORY_GRID_DAYS_MAX).json()
    assert len(body["days"]) == settings.API_HISTORY_GRID_DAYS_MAX


def test_every_rule_switched_off_is_422(client: TestClient, cache_file: Path) -> None:
    off = {"type": "group", "mode": "all", "children": [_compare(CLOSE, ">", CLOSE, enabled=False)]}
    response = _post(client, off, days=5)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_a_bad_tree_is_422_with_the_engines_message(client: TestClient, cache_file: Path) -> None:
    bad = {"type": "indicator", "name": "no_such_indicator"}
    response = _post(client, bad, days=5)
    assert response.status_code == 422
    assert "no_such_indicator" in response.json()["detail"]


def test_a_bad_body_is_422(client: TestClient) -> None:
    assert client.post("/api/history", json={"condition": "x"}).status_code == 422
    assert client.post("/api/history", json=[1]).status_code == 422


def test_history_without_a_cache_is_503(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", tmp_path / "missing.parquet")
    assert _post(client, EITHER, days=5).status_code == 503


def test_history_while_a_scan_runs_is_429_with_retry_after(
    client: TestClient, cache_file: Path
) -> None:
    assert scanning._SCAN_LOCK.acquire(blocking=False)
    try:
        response = _post(client, EITHER, days=5)
    finally:
        scanning._SCAN_LOCK.release()
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "5"
    assert _post(client, EITHER, days=5).status_code == 200  # the lock is free again


def test_over_the_time_limit_is_408_and_not_remembered(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = _CountingHistory(scanning.history_matches, ScanTimeLimitError(60, 61, 10))
    monkeypatch.setattr(scanning, "history_matches", stop)
    for _ in range(2):
        assert _post(client, EITHER, days=5).status_code == 408
    assert stop.calls == 2
    assert not scanning._SCAN_LOCK.locked()


def test_a_repeat_is_answered_from_memory_until_the_cache_changes(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counting = _CountingHistory(scanning.history_matches)
    monkeypatch.setattr(scanning, "history_matches", counting)
    first = _post(client, EITHER, days=5).json()
    assert _post(client, EITHER, days=5).json() == first
    assert counting.calls == 1
    _post(client, EITHER, days=6)  # another day count is another answer
    assert counting.calls == 2
    stat = cache_file.stat()
    os.utime(cache_file, (stat.st_atime, stat.st_mtime + 10))
    _post(client, EITHER, days=5)
    assert counting.calls == 3


def test_a_cached_history_is_served_while_a_scan_runs(client: TestClient, cache_file: Path) -> None:
    assert _post(client, EITHER, days=5).status_code == 200
    assert scanning._SCAN_LOCK.acquire(blocking=False)
    try:
        assert _post(client, EITHER, days=5).status_code == 200
    finally:
        scanning._SCAN_LOCK.release()


def test_a_scan_and_a_history_do_not_share_remembered_answers(
    client: TestClient, cache_file: Path
) -> None:
    assert "series_stocks" in client.post("/api/scan", json={"condition": ABOVE}).json()
    history = _post(client, ABOVE, days=5).json()
    assert "counts" in history
    assert "series_stocks" not in history


def test_rows_are_capped_and_counts_stay_true(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "API_HISTORY_GRID_ROWS_MAX", 1)
    body = _post(client, EITHER, days=3).json()
    assert len(body["rows"]) == 1
    assert body["truncated"] is True
    assert body["total_stocks"] == 2
    assert body["counts"] == [2, 2, 2]


def test_the_series_filter_changes_rows_and_counts(client: TestClient, cache_file: Path) -> None:
    body = _post(client, EITHER, days=3, series=["SM"]).json()
    assert [row["symbol"] for row in body["rows"]] == ["BBB"]
    assert body["counts"] == [1, 1, 1]
    everything = _post(client, EITHER, days=3, series=None).json()
    assert everything["counts"] == [2, 2, 2]


@pytest.mark.parametrize("series", [[], ["XX"], ["EQ", "XX"]])
def test_an_empty_or_unknown_series_is_422(
    client: TestClient, cache_file: Path, series: Any
) -> None:
    assert _post(client, EITHER, days=3, series=series).status_code == 422


def test_too_many_parts_is_422(
    client: TestClient, cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "API_CONDITION_NODES_MAX", 2)
    response = _post(client, EITHER, days=3)
    assert response.status_code == 422


def test_a_rating_rule_without_the_rating_file_says_to_build_it(
    client: TestClient, cache_file: Path
) -> None:
    rule = _compare({"type": "field", "name": "rs_rating"}, ">=", {"type": "number", "value": 90})
    response = _post(client, rule, days=3)
    assert response.status_code == 422
    assert "RS Rating is not built yet" in response.json()["detail"]


def test_an_unexpected_error_frees_the_lock(
    cache_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scanning.reset_scan_cache()
    broken = _CountingHistory(scanning.history_matches, RuntimeError("boom"))
    monkeypatch.setattr(scanning, "history_matches", broken)
    quiet = TestClient(create_app(), raise_server_exceptions=False)
    assert _post(quiet, EITHER, days=3).status_code == 500
    assert not scanning._SCAN_LOCK.locked()


def test_the_api_imports_no_database_layer_and_never_calls_git() -> None:
    """Decision 19: readers stay read-only. A fresh process, because import order matters."""
    import subprocess
    import sys

    code = (
        "import sys, api.main\n"
        "bad = [m for m in sys.modules if m.startswith(('src.db', 'src.ingestion', 'src.etl'))]\n"
        "print(bad)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=settings.PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-400:]
    assert result.stdout.strip() == "[]"
