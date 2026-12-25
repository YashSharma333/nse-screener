"""Tests for server-synced per-user watchlist API routes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from api import user_db
from api.main import create_app
from api.routes.auth import require_user


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'web.db'}", future=True)
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "_engine", engine)
    user = user_db.upsert_google_user(
        google_sub="sub-1",
        email="u1@example.com",
        name="User One",
        avatar_url=None,
        owner_email="owner@example.com",
    )
    app = create_app()
    yield TestClient(app), user, app
    engine.dispose()


def test_watchlist_requires_login(client) -> None:
    http, _user, _app = client
    assert http.get("/api/watchlist").status_code == 401
    assert http.post("/api/watchlist", json={"symbol": "TCS"}).status_code == 401
    assert http.delete("/api/watchlist/TCS").status_code == 401


def test_watchlist_add_list_remove_idempotent(client) -> None:
    http, user, app = client
    app.dependency_overrides[require_user] = lambda: user

    assert http.get("/api/watchlist").json() == {"symbols": []}
    assert http.post("/api/watchlist", json={"symbol": "tcs"}).json() == {"symbols": ["TCS"]}
    # adding duplicate is idempotent
    assert http.post("/api/watchlist", json={"symbol": "TCS"}).json() == {"symbols": ["TCS"]}
    assert http.post("/api/watchlist", json={"symbol": "INFY"}).json() == {
        "symbols": ["INFY", "TCS"]
    }
    assert http.delete("/api/watchlist/tcs").json() == {"symbols": ["INFY"]}
    # deleting absent symbol is idempotent
    assert http.delete("/api/watchlist/NOPE").json() == {"symbols": ["INFY"]}


def test_watchlist_rejects_invalid_symbol(client) -> None:
    http, user, app = client
    app.dependency_overrides[require_user] = lambda: user
    assert http.post("/api/watchlist", json={"symbol": "BAD SYMBOL!"}).status_code == 422
    assert http.delete("/api/watchlist/bad!").status_code == 422
