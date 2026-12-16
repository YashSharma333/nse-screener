"""scripts/smoke_api.py against the real FastAPI app on a small fake cache (no network)."""

from __future__ import annotations

import base64
import contextlib
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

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
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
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
    yield TestClient(create_app())
    # The module caches must not leak the fake cache into the next test.
    meta_routes.reset_meta_cache()
    scanning.reset_scan_cache()
    stocks.reset_stock_cache()


class Gateway:
    """A transport that sends the calls to the test client, like nginx plus uvicorn would.

    With ``login`` set it answers 401 unless the Basic header matches (the nginx part).
    """

    def __init__(
        self,
        client: TestClient,
        login: str | None = None,
        busy: int | str = 0,
        retry_after: str = "7",
    ) -> None:
        self.client = client
        self.login = login
        self.busy = busy  # answer 429 this many times to POST /api/scan first
        self.retry_after = retry_after
        self.log: list[tuple[str, str, dict[str, str]]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, dict[str, str], bytes]:
        self.log.append((method, url, headers))
        path = "/" + url.split("/", 3)[3]
        if self.login is not None:
            wanted = "Basic " + base64.b64encode(self.login.encode()).decode()
            if headers.get("Authorization") != wanted:
                return 401, {}, b"unauthorized"
        if self.busy and path == "/api/scan":
            self.busy -= 1
            return 429, {"Retry-After": self.retry_after}, b'{"detail":"busy"}'
        reply = self.client.request(method, path, content=body, headers=headers)
        return reply.status_code, dict(reply.headers), reply.content


def run(
    argv: list[str],
    env: dict[str, str],
    gateway: smoke_api.Transport,
    sleeps: list[float] | None = None,
) -> int:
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
    code = run(["https://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": USER_PASSWORD}, gateway)
    captured = capsys.readouterr()
    assert code == 0, captured.out
    first = gateway.log[0]
    assert first[1].endswith("/api/health") and "Authorization" not in first[2]
    assert all("Authorization" in headers for _, _, headers in gateway.log[1:])
    assert "s3cret-pass" not in captured.out + captured.err


def test_a_wrong_login_fails(client, capsys) -> None:
    gateway = Gateway(client, login=USER_PASSWORD)
    code = run(["https://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": "tester:wrong"}, gateway)
    assert code == 1
    assert "login missing or wrong" in capsys.readouterr().out


def test_a_server_that_does_not_ask_for_the_login_fails_the_401_check(client, capsys) -> None:
    code = run(
        ["https://x.test", "--symbol", "AAA"], {"NSE_BASIC_AUTH": USER_PASSWORD}, Gateway(client)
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
    scan_calls: list[str] = []
    inner = Gateway(client)

    def transport(
        method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, dict[str, str], bytes]:
        if url.endswith("/api/scan"):
            scan_calls.append(url)
            return 408, {}, b'{"detail":"time limit"}'
        return inner(method, url, headers, body)

    code = run(["http://x.test", "--symbol", "AAA"], {}, transport)
    assert code == 1
    assert len(scan_calls) == 1
    assert "time limit" in capsys.readouterr().out


def test_an_unknown_symbol_is_a_failure_when_it_is_not_a_404(client) -> None:
    code = run(["http://x.test", "--symbol", "ZZZ"], {}, Gateway(client))
    assert code == 1  # /api/stocks/ZZZ is a 404 where 200 is wanted


def test_bad_arguments_exit_before_any_call(client) -> None:
    gateway = Gateway(client)
    for argv, env in (
        (["ftp://x"], {}),
        (["http://x.test"], {"NSE_BASIC_AUTH": "no-colon"}),
        (["http://example.com"], {"NSE_BASIC_AUTH": USER_PASSWORD}),  # a login in clear text
    ):
        with pytest.raises(SystemExit) as stop:
            run(argv, env, gateway)
        assert stop.value.code == 2
    assert gateway.log == []


@pytest.mark.parametrize(
    "base",
    [
        "https://scanner.example.com",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://[::1]:8000",
    ],
)
def test_a_login_is_allowed_over_https_or_on_this_machine(client, base: str) -> None:
    assert (
        run(
            [base, "--symbol", "AAA"],
            {"NSE_BASIC_AUTH": USER_PASSWORD},
            Gateway(client, USER_PASSWORD),
        )
        == 0
    )


@pytest.mark.parametrize(
    ("header", "expected"),
    [("9999", 60.0), ("inf", 5.0), ("nan", 5.0), ("soon", 5.0), ("-3", 0.0), ("2.5", 2.5)],
)
def test_retry_after_is_capped_and_bad_values_are_ignored(
    client, header: str, expected: float
) -> None:
    waits: list[float] = []
    run(
        ["http://x.test", "--symbol", "AAA"], {}, Gateway(client, busy=1, retry_after=header), waits
    )
    assert waits == [expected]


def good(path: str) -> bytes:
    return json.dumps({"/api/health": {"ok": True}}.get(path, {})).encode()


def scripted(**answers: bytes) -> smoke_api.Transport:
    """A transport whose defaults are a healthy API; ``answers`` replaces one body by key.

    Keys are the path with "/" and "-" written as "_": ``api_health``, ``api_scans``...
    """
    good = {
        "/api/health": b'{"ok": true}',
        "/api/meta": b"{}",
        "/api/scans": b'[{"id": "x", "condition": {"type": "group"}}]',
        "/api/catalog": b"{}",
        "/api/conditions/check": b'{"ok": true}',
    }
    good.update({"/" + key.replace("_", "/"): value for key, value in answers.items()})

    def transport(
        method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, dict[str, str], bytes]:
        path = "/" + url.split("/", 3)[3]
        if path.endswith("NOSUCHSTOCKZZ"):
            return 404, {}, b"{}"
        return 200, {}, good.get(path, b"{}")

    return transport


def test_the_scripted_defaults_are_a_healthy_api(capsys) -> None:
    assert run(["http://x.test"], {}, scripted()) == 0, capsys.readouterr().err


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"api_health": b"[]"}, "GET /api/health: expected a JSON dict, got list"),
        ({"api_meta": b"[]"}, "GET /api/meta: expected a JSON dict, got list"),
        ({"api_catalog": b'"text"'}, "GET /api/catalog: expected a JSON dict, got str"),
        ({"api_scans": b'{"a": 1}'}, "GET /api/scans: expected a JSON list, got dict"),
        ({"api_scans": b"[1]"}, "GET /api/scans: the first scan has no condition"),
        ({"api_scans": b'[{"id": "x"}]'}, "GET /api/scans: the first scan has no condition"),
        ({"api_scans": b"[]"}, "GET /api/scans: the strategy library is empty"),
        ({"api_health": b"not json"}, "GET /api/health: the body is not JSON"),
        (
            {"api_conditions_check": b'{"ok": false}'},
            "POST /api/conditions/check: the library condition is not ok",
        ),
    ],
)
def test_odd_shapes_are_recorded_failures_not_tracebacks(
    capsys, answers: dict[str, bytes], message: str
) -> None:
    assert run(["http://x.test"], {}, scripted(**answers)) == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert "1 problem(s)" in err  # exactly this one, nothing else broke
    assert f"  {message}" in err


def test_a_call_that_raises_is_a_recorded_failure(capsys) -> None:
    def broken(*_: Any) -> Any:
        raise ConnectionResetError("reset by peer")

    assert run(["http://x.test"], {}, broken) == 1
    err = capsys.readouterr().err
    assert "got 0, wanted 200" in err and "reset by peer" in err


# --- the real urllib transport against a real server on this machine ---


class Recorder:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str | None]] = []  # (path, Authorization header)


@pytest.fixture(autouse=True)
def no_proxy_for_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy set in the developer's shell must not stand between the tests and 127.0.0.1."""
    for name in (
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")


@pytest.fixture
def serve() -> Iterator[Callable[..., tuple[str, Recorder]]]:
    """Start a throwaway server; ``serve(handler_fn)`` returns (base_url, recorder)."""
    servers: list[ThreadingHTTPServer] = []

    def start(respond: Callable[[BaseHTTPRequestHandler, Recorder], None]) -> tuple[str, Recorder]:
        recorder = Recorder()

        class Handler(BaseHTTPRequestHandler):
            def _go(self) -> None:
                recorder.requests.append((self.path, self.headers.get("Authorization")))
                respond(self, recorder)

            do_GET = do_POST = _go  # noqa: N815

            def log_message(self, *args: Any) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}", recorder

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def reply(
    handler: BaseHTTPRequestHandler, status: int, body: bytes = b"{}", **headers: str
) -> None:
    handler.send_response(status)
    handler.send_header("Content-Length", str(len(body)))
    for key, value in headers.items():
        handler.send_header(key.replace("_", "-"), value)
    handler.end_headers()
    handler.wfile.write(body)


def test_real_transport_sends_the_login_except_on_the_401_check(serve) -> None:
    wanted = "Basic " + base64.b64encode(USER_PASSWORD.encode()).decode()

    def respond(handler: BaseHTTPRequestHandler, _: Recorder) -> None:
        if handler.headers.get("Authorization") != wanted:
            reply(handler, 401)
        else:
            reply(handler, 200, b'{"ok": true}')

    base, recorder = serve(respond)
    smoke = smoke_api.Smoke(base, USER_PASSWORD, out=lambda _: None)
    smoke.call(smoke_api.Call("no login", "GET", "/api/health", expect=401, auth=False))
    smoke.call(smoke_api.Call("health", "GET", "/api/health", shape=dict))
    assert smoke.failures == []
    assert recorder.requests[0][1] is None
    assert recorder.requests[1][1] == wanted


def test_real_transport_does_not_follow_a_redirect_with_the_login(serve) -> None:
    elsewhere, other = serve(lambda h, _: reply(h, 200))
    base, _ = serve(lambda h, _: reply(h, 302, b"", Location=elsewhere + "/steal"))
    smoke = smoke_api.Smoke(base, USER_PASSWORD, out=lambda _: None)
    smoke.call(smoke_api.Call("health", "GET", "/api/health"))
    assert other.requests == []  # nothing was sent to the other place
    assert smoke.failures == ["GET /api/health: got 302, wanted 200"]


def test_real_transport_refused_connection_is_a_failure_line() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]  # nobody listens here once the socket is closed
    lines: list[str] = []
    smoke = smoke_api.Smoke(f"http://127.0.0.1:{port}", None, out=lines.append)
    smoke.call(smoke_api.Call("health", "GET", "/api/health"))
    assert len(smoke.failures) == 1 and "got 0, wanted 200" in smoke.failures[0]
    assert any("no answer" in line for line in lines)


def test_real_transport_timeout_is_a_failure_line(serve, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smoke_api, "TIMEOUT_SECONDS", 0.2)

    def slow(handler: BaseHTTPRequestHandler, _: Recorder) -> None:
        time.sleep(1.0)
        with contextlib.suppress(OSError):  # the client has gone
            reply(handler, 200)

    base, _ = serve(slow)
    smoke = smoke_api.Smoke(base, None, out=lambda _: None)
    smoke.call(smoke_api.Call("health", "GET", "/api/health"))
    assert len(smoke.failures) == 1 and "got 0, wanted 200" in smoke.failures[0]
    assert "timed out" in smoke.failures[0].lower() or "Timeout" in smoke.failures[0]


def test_real_transport_ignores_a_proxy_for_loopback(
    serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("no_proxy")
    monkeypatch.delenv("NO_PROXY")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")  # nothing listens there
    base, recorder = serve(lambda h, _: reply(h, 200, b"{}"))
    smoke = smoke_api.Smoke(base, None, out=lambda _: None)
    smoke.call(smoke_api.Call("health", "GET", "/api/health"))
    assert smoke.failures == []
    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    "base", ["http://host:abc", "http://127.0.0.1:99999", "http://", "https://:80"]
)
def test_a_bad_address_exits_2_before_any_call(client, base: str, capsys) -> None:
    gateway = Gateway(client)
    with pytest.raises(SystemExit) as stop:
        run([base], {}, gateway)
    assert stop.value.code == 2
    assert gateway.log == []
    assert "Traceback" not in capsys.readouterr().err


def test_every_call_sends_its_own_user_agent(client) -> None:
    # Cloudflare answers "error 1010" to urllib's default agent, so the smoke test names itself.
    gateway = Gateway(client)
    assert run(["http://127.0.0.1:8000", "--symbol", "AAA"], {}, gateway) == 0
    agents = {headers.get("User-Agent") for _, _, headers in gateway.log}
    assert agents == {smoke_api.USER_AGENT}
    assert not smoke_api.USER_AGENT.startswith("Python-urllib")
