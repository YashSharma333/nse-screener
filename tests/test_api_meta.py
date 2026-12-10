"""API skeleton: /api/health and /api/meta read only the small meta file (never Parquet)."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from api import deps
from api.main import create_app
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
    pass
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


def test_docs_live_under_api(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/api/docs").status_code == 200
