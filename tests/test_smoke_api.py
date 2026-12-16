"""scripts/smoke_api.py against the real FastAPI app on a small fake cache (no network)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import scanning, stocks
from api.main import create_app
from api.routes import meta as meta_routes
from config import settings
from scripts import smoke_api
from src.db.data_service import compute_market_indicators

USER_PASSWORD = "tester:s3cret-pass"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    rows = [
        {
            "symbol": "AAA",
            "date": day.date(),
            "series": "EQ",
            "open": price,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price,
            "volume": 1000.0 + i,
            "market_cap": 5e10,
        }
        for i, day in enumerate(pd.bdate_range("2025-01-01", periods=300))
        for price in [100.0 + i]
    ]
    built = compute_market_indicators(pd.DataFrame(rows))
    cache = tmp_path / "indicators.parquet"
    built.to_parquet(cache, index=False)
    cache.with_suffix(".meta.json").write_text(
        json.dumps({"db_max_date": built["date"].max().isoformat()})
    )
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", cache)
    meta_routes.reset_meta_cache()
    scanning.reset_scan_cache()
    stocks.reset_stock_cache()
    return TestClient(create_app())


class Gateway:
    """A transport that sends the calls to the test client, like nginx plus uvicorn would.

    With ``login`` set it answers 401 unless the Basic header matches (the nginx part).
    """

    def __init__(self, client: TestClient, login: str | None = None, busy: int = 0) -> None:
        self.client = client
        self.login = login
        self.busy = busy  # answer 429 this many times to POST /api/scan first
        self.log: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, method, url, headers, body):
        self.log.append((method, url, headers))
        path = "/" + url.split("/", 3)[3]
        if self.login is not None:
            wanted = "Basic " + base64.b64encode(self.login.encode()).decode()
            if headers.get("Authorization") != wanted:
                return 401, {}, b"unauthorized"
        if self.busy and path == "/api/scan":
            self.busy -= 1
            return 429, {"Retry-After": "7"}, b'{"detail":"busy"}'
        reply = self.client.request(method, path, content=body, headers=headers)
        return reply.status_code, dict(reply.headers), reply.content


def run(argv, env, gateway, sleeps=None):
    waits = sleeps if sleeps is not None else []
    return smoke_api.main(argv, env=env, transport=gateway, sleep=waits.append)


def test_all_calls_pass_without_a_login(client, capsys) -> None:
    gateway = Gateway(client)
    code = run(["http://x.test", "--symbol", "AAA"], {}, gateway)
    out = capsys.readouterr().out
    assert code == 0, out
    paths = [url.split("x.test")[1] for _, url, _ in gateway.log]
    assert paths == [
        "/api/health",
        "/api/meta",
        "/api/scans",
        "/api/catalog",
        "/api/conditions/check",
        "/api/scan",
        "/api/explain",
        "/api/stocks/AAA",
        "/api/stocks/NOSUCHSTOCKZZ",
    ]
    assert "all calls answered as expected" in out
    assert "bytes" in out and " s" in out


def test_login_comes_from_the_environment_and_is_checked_against_a_call_without_it(
    client, capsys
) -> None:
    gateway = Gateway(client, login=USER_PASSWORD)
    code = run(["http://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": USER_PASSWORD}, gateway)
    captured = capsys.readouterr()
    assert code == 0, captured.out
    first = gateway.log[0]
    assert first[1].endswith("/api/health") and "Authorization" not in first[2]
    assert all("Authorization" in headers for _, _, headers in gateway.log[1:])
    assert "s3cret-pass" not in captured.out + captured.err


def test_a_wrong_login_fails(client, capsys) -> None:
    gateway = Gateway(client, login=USER_PASSWORD)
    code = run(["http://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": "tester:wrong"}, gateway)
    assert code == 1
    assert "login missing or wrong" in capsys.readouterr().out


def test_a_server_that_does_not_ask_for_the_login_fails_the_401_check(client) -> None:
    code = run(
        ["http://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": USER_PASSWORD}, Gateway(client)
    )
    assert code == 1


def test_429_waits_retry_after_and_tries_again(client) -> None:
    waits: list[float] = []
    gateway = Gateway(client, busy=2)
    code = run(["http://x.test", "--symbol", "AAA"], {}, gateway, waits)
    assert code == 0
    assert waits == [7.0, 7.0]


def test_429_gives_up_after_six_tries(client, capsys) -> None:
    waits: list[float] = []
    gateway = Gateway(client, busy=99)
    code = run(["http://x.test", "--symbol", "AAA"], {}, gateway, waits)
    assert code == 1
    assert len(waits) == 5  # six tries, five waits
    assert sum(1 for m, u, _ in gateway.log if u.endswith("/api/scan")) == 6


def test_408_is_a_reported_failure_and_not_retried(client, capsys) -> None:
    def transport(method, url, headers, body):
        if url.endswith("/api/scan"):
            return 408, {}, b'{"detail":"time limit"}'
        return Gateway(client)(method, url, headers, body)

    code = run(["http://x.test", "--symbol", "AAA"], {}, transport)
    assert code == 1
    assert "time limit" in capsys.readouterr().out


def test_an_unknown_symbol_is_a_failure_when_it_is_not_a_404(client) -> None:
    code = run(["http://x.test", "--symbol", "ZZZ"], {}, Gateway(client))
    assert code == 1  # /api/stocks/ZZZ is a 404 where 200 is wanted


def test_bad_arguments_exit_before_any_call(client) -> None:
    gateway = Gateway(client)
    with pytest.raises(SystemExit):
        run(["ftp://x"], {}, gateway)
    with pytest.raises(SystemExit):
        run(["http://x.test"], {"NSE_BASIC_AUTH": "no-colon"}, gateway)
    assert gateway.log == []
