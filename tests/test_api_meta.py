"""API skeleton: /api/health and /api/meta read only the small meta file (never Parquet)."""

from __future__ import annotations

import datetime as dt
import json

import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from api import deps
from api.main import create_app
from api.routes import meta as meta_routes
from config import settings


@pytest.fixture
def fake_cache() -> None:
    """A cache file plus its meta file; the API never opens the Parquet, so the bytes are fake."""
    cache_path = settings.INDICATORS_CACHE_PATH
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("not read by the API")
    cache_path.with_suffix(".meta.json").write_text(json.dumps({"db_max_date": "2026-12-09"}))


@pytest.fixture
def client() -> TestClient:
    meta_routes.reset_meta_cache()
    return TestClient(create_app())


def _today_is(monkeypatch: pytest.MonkeyPatch, day: dt.date) -> None:
    monkeypatch.setattr(deps, "today", lambda: day)


def test_health_ok(client: TestClient, fake_cache: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _today_is(monkeypatch, dt.date(2026, 12, 10))
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "data_date": "2026-12-09", "stale": False}


@pytest.mark.parametrize(
    ("today", "stale"),
    [(dt.date(2026, 12, 13), False), (dt.date(2026, 12, 14), True)],
    ids=["four days old", "five days old"],
)
def test_health_is_stale_after_api_stale_days(
    client: TestClient,
    fake_cache: None,
    monkeypatch: pytest.MonkeyPatch,
    today: dt.date,
    stale: bool,
) -> None:
    _today_is(monkeypatch, today)
    assert client.get("/api/health").json()["stale"] is stale


def test_meta_lists_series_and_defaults(client: TestClient, fake_cache: None) -> None:
    body = client.get("/api/meta").json()
    assert body["data_date"] == "2026-12-09"
    assert [s["code"] for s in body["series"]] == ["EQ", "BE", "BZ", "SM", "ST"]
    assert body["series"][0] == {"code": "EQ", "label": "Equity"}
    assert body["default_series"] == ["EQ"]
    assert body["time_limit_seconds"] == 120
    assert body["value_columns_max"] == settings.SCAN_VALUE_COLUMNS_MAX


def test_health_and_meta_read_no_parquet(
    client: TestClient, fake_cache: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_args, **_kwargs):
        raise AssertionError("health and meta must not read Parquet")

    monkeypatch.setattr(pq.ParquetFile, "read_row_group", explode)
    monkeypatch.setattr(pq, "read_table", explode)
    monkeypatch.setattr(ds, "dataset", explode)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/meta").status_code == 200


def test_meta_without_cache_is_503_and_health_still_200(client: TestClient) -> None:
    response = client.get("/api/meta")
    assert response.status_code == 503
    assert response.json() == {"detail": "No data yet: the nightly update has not built the cache."}
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["data_date"] is None
    assert health.json()["ok"] is True


def test_meta_is_remembered_until_the_cache_token_changes(
    client: TestClient, fake_cache: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[int] = []
    real = deps.cache_reader.read_data_date

    def counting() -> str | None:
        reads.append(1)
        return real()

    monkeypatch.setattr(deps.cache_reader, "read_data_date", counting)
    client.get("/api/meta")
    client.get("/api/meta")
    assert len(reads) == 1  # the second answer came from memory

    meta_path = settings.INDICATORS_CACHE_PATH.with_suffix(".meta.json")
    meta_path.write_text(json.dumps({"db_max_date": "2026-12-10"}))
    assert client.get("/api/meta").json()["data_date"] == "2026-12-10"
    assert len(reads) == 2


def test_docs_live_under_api(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/api/docs").status_code == 200


@pytest.mark.parametrize("bad_date", [20261209, ["2026-12-09"], {"a": 1}], ids=str)
def test_health_stays_200_when_the_meta_date_is_not_a_string(
    client: TestClient, bad_date: object
) -> None:
    cache_path = settings.INDICATORS_CACHE_PATH
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("not read by the API")
    cache_path.with_suffix(".meta.json").write_text(json.dumps({"db_max_date": bad_date}))
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "data_date": None, "stale": True}


def test_is_stale_tolerates_a_non_string_date() -> None:
    assert deps.is_stale(20261209) is True  # type: ignore[arg-type]
