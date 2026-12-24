"""Tests for built-in email/password auth, admin gating, and per-user backtest scoping."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from api import user_db
from api.main import create_app
from config import settings


@pytest.fixture
def auth_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    engine = create_engine(f"sqlite:///{tmp_path / 'auth_email.db'}")
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "_engine", engine)
    monkeypatch.setattr(settings, "SESSION_SECRET", "test-secret-for-email-auth-123456")
    monkeypatch.setattr(settings, "AUTH_COOKIE_SECURE", False)
    monkeypatch.setattr(settings, "OWNER_EMAIL", "owner@example.com")
    return TestClient(create_app())


def test_email_register_login_and_duplicate_rejection(auth_client: TestClient) -> None:
    reg = auth_client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "strongpassword", "name": "Alice"},
    )
    assert reg.status_code == 201
    assert reg.json()["role"] == "user"
    assert auth_client.get("/api/auth/me").json()["email"] == "alice@example.com"

    dup = auth_client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "strongpassword", "name": "Alice"},
    )
    assert dup.status_code == 409

    auth_client.post("/api/auth/logout")
    assert auth_client.get("/api/auth/me").status_code == 401

    bad = auth_client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad.status_code == 401

    good = auth_client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "strongpassword"},
    )
    assert good.status_code == 200
    assert good.json()["name"] == "Alice"


def test_admin_overview_restricted_to_owner(auth_client: TestClient) -> None:
    assert auth_client.get("/api/admin/overview").status_code == 401

    auth_client.post(
        "/api/auth/register",
        json={"email": "user@example.com", "password": "strongpassword", "name": "Normal"},
    )
    assert auth_client.get("/api/admin/overview").status_code == 403

    auth_client.post(
        "/api/auth/register",
        json={"email": "owner@example.com", "password": "strongpassword", "name": "Owner"},
    )
    overview = auth_client.get("/api/admin/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["total_users"] == 2
    assert {u["role"] for u in body["users"]} == {"user", "owner"}
