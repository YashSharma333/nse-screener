"""Unit tests for per-user saved backtest strategy preset routes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from api import user_db
from api.main import create_app
from api.routes.auth import require_user


@pytest.fixture
def strategy_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'user_strategies.db'}", future=True)
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "_engine", engine)
    user_a = user_db.upsert_google_user(
        google_sub="sub-a",
        email="alice@example.com",
        name="Alice",
        avatar_url=None,
        owner_email="owner@example.com",
    )
    user_b = user_db.upsert_google_user(
        google_sub="sub-b",
        email="bob@example.com",
        name="Bob",
        avatar_url=None,
        owner_email="owner@example.com",
    )
    app = create_app()
    yield TestClient(app), app, user_a, user_b
    engine.dispose()


def test_my_strategies_requires_auth(strategy_client) -> None:
    client, _app, _a, _b = strategy_client
    assert client.get("/api/my-strategies").status_code == 401
    assert client.post("/api/my-strategies", json={"name": "X", "strategy": {}}).status_code == 401
    assert client.patch("/api/my-strategies/1", json={"name": "Y"}).status_code == 401
    assert client.post("/api/my-strategies/1/duplicate").status_code == 401
    assert client.delete("/api/my-strategies/1").status_code == 401


def test_strategy_crud_duplicate_and_isolation(strategy_client) -> None:
    client, app, alice, bob = strategy_client

    # Create for Alice
    app.dependency_overrides[require_user] = lambda: alice
    created = client.post(
        "/api/my-strategies",
        json={
            "name": "Breakout v1",
            "description": "Base swing setup",
            "strategy": {"exit": {"target_r": 2.0}},
        },
    )
    assert created.status_code == 201
    item = created.json()
    sid = item["id"]
    assert item["name"] == "Breakout v1"
    assert item["description"] == "Base swing setup"
    assert item["strategy"] == {"exit": {"target_r": 2.0}}

    # List isolated per user
    assert len(client.get("/api/my-strategies").json()) == 1

    app.dependency_overrides[require_user] = lambda: bob
    assert client.get("/api/my-strategies").json() == []
    # Bob cannot modify, duplicate, or delete Alice's strategy
    assert client.patch(f"/api/my-strategies/{sid}", json={"name": "Hack"}).status_code == 404
    assert client.post(f"/api/my-strategies/{sid}/duplicate").status_code == 404
    assert client.delete(f"/api/my-strategies/{sid}").status_code == 404

    # Alice updates her strategy
    app.dependency_overrides[require_user] = lambda: alice
    updated = client.patch(
        f"/api/my-strategies/{sid}",
        json={"name": "Breakout v2", "strategy": {"exit": {"target_r": 3.0}}},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Breakout v2"
    assert updated.json()["strategy"] == {"exit": {"target_r": 3.0}}

    # Alice duplicates her strategy
    dup = client.post(f"/api/my-strategies/{sid}/duplicate")
    assert dup.status_code == 201
    assert dup.json()["id"] != sid
    assert dup.json()["name"] == "Breakout v2 (Copy)"
    assert dup.json()["strategy"] == {"exit": {"target_r": 3.0}}

    # Blank name rejected with 422
    assert (
        client.post(
            "/api/my-strategies",
            json={"name": "   ", "strategy": {}},
        ).status_code
        == 422
    )

    # Alice deletes the original
    assert client.delete(f"/api/my-strategies/{sid}").status_code == 204
    assert client.delete(f"/api/my-strategies/{sid}").status_code == 404
    remaining = client.get("/api/my-strategies").json()
    assert [r["id"] for r in remaining] == [dup.json()["id"]]
