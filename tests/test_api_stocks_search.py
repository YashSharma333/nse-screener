"""Tests for GET /api/stocks/search prefix-first symbol autocomplete."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from api import stocks
from api.main import create_app
from config import settings


@pytest.fixture
def client() -> TestClient:
    stocks.reset_stock_cache()
    return TestClient(create_app())


def _write_symbols(symbols: list[str]) -> None:
    df = pd.DataFrame(
        {
            "symbol": symbols,
            "date": [date(2026, 1, 1)] * len(symbols),
            "series": ["EQ"] * len(symbols),
            "close": [100.0] * len(symbols),
        }
    )
    table = pa.Table.from_pandas(df, preserve_index=False)
    idx = table.schema.get_field_index("date")
    table = table.set_column(
        idx, pa.field("date", pa.date32()), table.column(idx).cast(pa.date32())
    )
    settings.INDICATORS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, settings.INDICATORS_CACHE_PATH)


def test_search_returns_prefix_matches_before_substring_matches(client: TestClient) -> None:
    _write_symbols(["BHAREL", "RELINFRA", "RELIANCE", "UNRELATED", "RELIGARE", "TCS"])
    response = client.get("/api/stocks/search?q=rel&limit=10")
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "REL"
    assert body["symbols"] == ["RELIANCE", "RELIGARE", "RELINFRA", "BHAREL", "UNRELATED"]


def test_search_empty_query_and_validation(client: TestClient) -> None:
    assert client.get("/api/stocks/search?q=").json() == {"query": "", "symbols": []}
    assert client.get("/api/stocks/search?q=REL&limit=100").status_code == 422
    assert client.get("/api/stocks/search?q=REL").status_code == 503
