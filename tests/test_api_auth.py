"""Offline tests for Phase 3 Google OAuth 2.0, session cookies, and private user scan gating."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from api import user_db
from api.main import create_app
from api.routes import auth as auth_routes
from config import settings

SIMPLE_RULE = {
    "type": "group",
    "mode": "all",
    "children": [
        {
            "type": "compare",
            "op": ">",
            "left": {"type": "field", "name": "close"},
            "right": {"type": "number", "value": 100},
        }
    ],
}


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "get_web_engine", lambda: engine)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(settings, "SESSION_SECRET", "test-session-secret-32-bytes-long")
    monkeypatch.setattr(settings, "OWNER_EMAIL", "owner@example.com")
    monkeypatch.setattr(settings, "AUTH_COOKIE_SECURE", False)
    return TestClient(create_app())


def test_guests_cannot_access_auth_me_backtests_or_scan_writes(auth_client: TestClient) -> None:
    assert auth_client.get("/api/auth/me").status_code == 401
    assert auth_client.get("/api/my-scans").status_code == 401
    assert (
        auth_client.post("/api/scans", json={"name": "X", "condition": SIMPLE_RULE}).status_code
        == 401
    )
    assert auth_client.patch("/api/scans/1", json={"name": "Y"}).status_code == 401
    assert auth_client.delete("/api/scans/1").status_code == 401
    assert auth_client.post("/api/scans/import", json={"scans": []}).status_code == 401
    assert auth_client.get("/api/backtests").status_code == 401
    # Public starter scans stay readable for guests
    assert auth_client.get("/api/scans").status_code == 200


def _sign_in(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    sub: str,
    email: str,
    name: str,
    next_path: str = "/dashboard",
) -> None:
    monkeypatch.setattr(
        auth_routes,
        "_exchange_code",
        lambda code, verifier, redirect_uri: {"id_token": "fake-id-token"},
    )
    monkeypatch.setattr(
        auth_routes,
        "_verify_google_id_token",
        lambda token: {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/a.png",
        },
    )
    start = client.get(f"/api/auth/google?next={next_path}", follow_redirects=False)
    assert start.status_code == 302
    params = parse_qs(urlparse(start.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    state = params["state"][0]

    callback = client.get(
        f"/api/auth/google/callback?code=ok&state={state}", follow_redirects=False
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == (
        "/dashboard" if next_path.startswith("//") else next_path
    )
    assert "httponly" in callback.headers["set-cookie"].lower()


def test_google_oauth_pkce_binds_seeded_owner_and_blocks_bad_state(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pre-create pending owner row like scripts/seed_owner_scans.py does
    with user_db.get_web_engine().begin() as conn:
        conn.execute(
            insert(user_db.USERS_TABLE).values(
                google_sub="pending:owner@example.com",
                email="owner@example.com",
                name="owner",
                role="owner",
                created_at=user_db._utcnow(),
            )
        )

    bad = auth_client.get("/api/auth/google/callback?code=ok&state=wrong", follow_redirects=False)
    assert bad.status_code == 401

    _sign_in(
        auth_client,
        monkeypatch,
        sub="google-sub-owner",
        email="owner@example.com",
        name="Owner User",
        next_path="//evil.example.com",  # open-redirect must fall back to /dashboard
    )
    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "owner"
    assert me.json()["email"] == "owner@example.com"

    out = auth_client.post("/api/auth/logout")
    assert out.status_code == 200
    assert auth_client.get("/api/auth/me").status_code == 401


def test_user_scan_crud_isolation_and_local_import(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sign_in(auth_client, monkeypatch, sub="sub-a", email="a@example.com", name="User A")
    created = auth_client.post(
        "/api/scans",
        json={"name": "Alpha", "description": "desc", "condition": SIMPLE_RULE},
    )
    assert created.status_code == 201
    scan_id = created.json()["id"]
    assert len(auth_client.get("/api/my-scans").json()) == 1

    # Import is idempotent by source_key
    imp1 = auth_client.post(
        "/api/scans/import",
        json={"scans": [{"source_key": "ls-1", "name": "Local 1", "condition": SIMPLE_RULE}]},
    )
    assert imp1.json() == {"imported": 1, "skipped": 0}
    imp2 = auth_client.post(
        "/api/scans/import",
        json={"scans": [{"source_key": "ls-1", "name": "Local 1", "condition": SIMPLE_RULE}]},
    )
    assert imp2.json() == {"imported": 0, "skipped": 1}

    # Update & delete own scan
    updated = auth_client.patch(f"/api/scans/{scan_id}", json={"name": "Alpha v2"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Alpha v2"

    # Switch to User B: cannot see, modify, or delete User A's scan
    auth_client.post("/api/auth/logout")
    _sign_in(auth_client, monkeypatch, sub="sub-b", email="b@example.com", name="User B")
    assert auth_client.get("/api/my-scans").json() == []
    assert auth_client.patch(f"/api/scans/{scan_id}", json={"name": "Hacked"}).status_code == 404
    assert auth_client.delete(f"/api/scans/{scan_id}").status_code == 404
