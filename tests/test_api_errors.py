"""Error bodies of the API: one shape ({"detail": text}), declared in OpenAPI, never a list."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import create_app

# The error codes each route can send (2xx not listed). A new route must be added here.
ERROR_CODES = {
    ("get", "/api/auth/google"): {"422", "503"},
    ("get", "/api/auth/google/callback"): {"401", "422", "503"},
    ("get", "/api/auth/me"): {"401"},
    ("post", "/api/auth/register"): {"409", "422", "503"},
    ("post", "/api/auth/login"): {"401", "422", "503"},
    ("post", "/api/auth/logout"): set(),
    ("get", "/api/admin/overview"): {"401", "403"},
    ("get", "/api/health"): set(),
    ("get", "/api/meta"): {"503"},
    ("post", "/api/scan"): {"408", "422", "429", "503"},
    ("post", "/api/history"): {"408", "422", "429", "503"},
    ("post", "/api/pair-trading"): {"422", "503"},
    ("get", "/api/backtests"): {"401", "422"},
    ("get", "/api/backtests/jobs"): {"401"},
    ("post", "/api/backtests/jobs"): {"401", "422"},
    ("get", "/api/backtests/jobs/{job_id}"): {"401", "404", "422"},
    ("post", "/api/backtests/jobs/{job_id}/cancel"): {"401", "404", "409", "422"},
    ("get", "/api/backtests/{run_id}"): {"401", "404", "422"},
    ("get", "/api/backtests/{run_id}/trades"): {"401", "404", "422"},
    ("get", "/api/backtests/{run_id}/equity"): {"401", "404", "422"},
    ("get", "/api/scans"): set(),
    ("post", "/api/scans"): {"401", "422"},
    ("patch", "/api/scans/{scan_id}"): {"401", "404", "422"},
    ("delete", "/api/scans/{scan_id}"): {"401", "404", "422"},
    ("get", "/api/my-scans"): {"401"},
    ("post", "/api/scans/import"): {"401", "422"},
    ("get", "/api/watchlist"): {"401"},
    ("post", "/api/watchlist"): {"401", "422"},
    ("delete", "/api/watchlist/{symbol}"): {"401", "422"},
    ("get", "/api/my-strategies"): {"401"},
    ("post", "/api/my-strategies"): {"401", "422"},
    ("patch", "/api/my-strategies/{strategy_id}"): {"401", "404", "422"},
    ("post", "/api/my-strategies/{strategy_id}/duplicate"): {"401", "404", "422"},
    ("delete", "/api/my-strategies/{strategy_id}"): {"401", "404", "422"},
    ("get", "/api/catalog"): set(),
    ("post", "/api/conditions/check"): set(),
    ("get", "/api/stocks/search"): {"422", "503"},
    ("get", "/api/stocks/{symbol}"): {"404", "422", "503"},
    ("post", "/api/explain"): {"404", "422", "503"},
}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), raise_server_exceptions=False)


def test_openapi_declares_exactly_the_error_codes_each_route_sends(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]

    declared = {
        (method, path): {code for code in operation["responses"] if not code.startswith("2")}
        for path, methods in paths.items()
        for method, operation in methods.items()
    }

    assert declared == ERROR_CODES


def test_every_declared_error_uses_the_error_response_model(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]

    for methods in paths.values():
        for operation in methods.values():
            for code, response in operation["responses"].items():
                if not code.startswith("2"):
                    schema = response["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorResponse"}


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("get", "/api/stocks/AAA?days=abc", None),
        ("get", "/api/stocks/AAA?days=0", None),
        ("post", "/api/scan", [1, 2]),
        ("post", "/api/explain", {"symbol": "AAA"}),
        ("post", "/api/explain", [1]),
    ],
)
def test_every_422_is_one_readable_string(
    client: TestClient, method: str, url: str, body: Any
) -> None:
    response = client.request(method, url, json=body)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_invalid_json_is_a_readable_string(client: TestClient) -> None:
    response = client.post(
        "/api/scan", content=b"{not json", headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("body", [{}, [1, 2], "text", None])
def test_check_with_a_malformed_body_is_200_ok_false(client: TestClient, body: Any) -> None:
    response = client.post("/api/conditions/check", json=body)

    assert response.status_code == 200
    answer = response.json()
    assert answer["ok"] is False
    assert answer["lines"] == []
    assert answer["errors"][0]["path"] == ""
    assert isinstance(answer["errors"][0]["message"], str)


def test_check_with_invalid_json_is_200_ok_false(client: TestClient) -> None:
    response = client.post(
        "/api/conditions/check",
        content=b"{not json",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False


def test_an_unexpected_error_is_json_without_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.routes import meta

    def boom() -> None:
        raise RuntimeError("secret /home/nse path")

    monkeypatch.setattr(meta.deps, "cache_token", boom)

    response = client.get("/api/meta")

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Something went wrong on the server."}
