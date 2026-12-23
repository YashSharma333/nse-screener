"""Tests for POST /api/pair-trading (Phase 7C)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from tests.test_pairs import _write_cache


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_pair_trading_returns_503_without_cache(client: TestClient) -> None:
    response = client.post("/api/pair-trading", json={})
    assert response.status_code == 503


def test_pair_trading_validates_inputs(client: TestClient) -> None:
    assert client.post("/api/pair-trading", json={"universe_size": 999}).status_code == 422
    assert client.post("/api/pair-trading", json={"lookback_days": 5}).status_code == 422
    assert client.post("/api/pair-trading", json={"symbol_a": "AAA"}).status_code == 422
    assert client.post("/api/pair-trading", json={"min_correlation": 2.0}).status_code == 422


def test_pair_trading_returns_ranked_pairs_and_band_series(client: TestClient) -> None:
    rng = np.random.default_rng(11)
    n = 70
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(n)]
    b = 100.0 + np.cumsum(rng.normal(0.0, 1.0, size=n))
    a = 2.0 * b + rng.normal(0.0, 0.4, size=n)
    _write_cache(
        [
            pd.DataFrame(
                {
                    "symbol": "AAA",
                    "date": days,
                    "series": "EQ",
                    "close": a,
                    "volume": 5000.0,
                    "market_cap": 3e11,
                }
            ),
            pd.DataFrame(
                {
                    "symbol": "BBB",
                    "date": days,
                    "series": "EQ",
                    "close": b,
                    "volume": 5000.0,
                    "market_cap": 2e11,
                }
            ),
        ]
    )
    response = client.post(
        "/api/pair-trading",
        json={
            "lookback_days": 60,
            "universe_size": 20,
            "min_correlation": 0.5,
            "symbol_a": "AAA",
            "symbol_b": "BBB",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["universe_size"] == 2
    assert len(body["pairs"]) == 1
    pair = body["pairs"][0]
    assert pair["symbol_a"] == "AAA"
    assert pair["symbol_b"] == "BBB"
    assert pair["hedge_ratio"] == pytest.approx(2.0, abs=0.2)
    assert len(body["band_series"]) == 60
