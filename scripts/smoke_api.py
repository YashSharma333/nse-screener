"""Smoke test for a running API: python scripts/smoke_api.py BASE_URL [--symbol RELIANCE].

Calls every kind of endpoint once, prints status, bytes and seconds, and exits 1 when any call
answers something unexpected. Standard library only, so it runs anywhere.

The login (when nginx asks for one) comes from the environment only, never from an argument
(arguments show in `ps`):  NSE_BASIC_AUTH=user:password python scripts/smoke_api.py https://...
With a login set, it also checks that /api/health WITHOUT it answers 401.

A 429 (another scan is running, or an nginx rate limit) is retried after Retry-After seconds
(at most 60), up to 6 tries. A 408 (the
scan hit its time limit) is reported as a failure and not retried: a retry would hold the single
scan lock for another full time limit.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import ipaddress
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# (method, url, headers, body) -> (status, headers, body). Replaced in tests.
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]

MAX_TRIES = 6
# Cloudflare in front of the site answers "error 1010" to the default Python-urllib agent.
USER_AGENT = "nse-smoke/1.0"
DEFAULT_RETRY_SECONDS = 5.0
MAX_RETRY_SECONDS = 60.0
TIMEOUT_SECONDS = 200.0  # above the proxy's 150 s, so the proxy's answer is what we see
MADE_UP_SYMBOL = "NOSUCHSTOCKZZ"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the 3xx answer is returned as it is (and counts as a failure)."""

    def redirect_request(
        self, _req: Any, _fp: Any, _code: int, _msg: str, _headers: Any, _newurl: str
    ) -> None:
        return None


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, dict[str, str], bytes]:
    """One HTTP call with urllib; an error status is a normal answer here, not an exception."""
    handlers: list[Any] = [_NoRedirect]
    if is_loopback_host(urllib.parse.urlsplit(url).hostname):
        handlers.append(urllib.request.ProxyHandler({}))  # a proxy must not see local calls
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def is_loopback_host(host: str | None) -> bool:
    """True for localhost, 127.x.x.x and ::1 (where sending a password in clear is acceptable)."""
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass
class Call:
    name: str
    method: str
    path: str
    expect: int = 200
    payload: Any = None
    auth: bool = True
    shape: type | None = None  # the JSON body must be this type (dict or list)


class Smoke:
    """Runs the calls, keeps the failures, prints one line per call."""

    def __init__(
        self,
        base_url: str,
        credentials: str | None,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
        out: Callable[[str], None] = print,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.credentials = credentials
        self.transport = transport
        self.sleep = sleep
        self.out = out
        self.failures: list[str] = []

    def _headers(self, auth: bool, has_body: bool) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if has_body:
            headers["Content-Type"] = "application/json"
        if auth and self.credentials:
            token = base64.b64encode(self.credentials.encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        return headers

    def call(self, spec: Call) -> Any:
        """Make one call (retrying a 429); return the parsed JSON body, or None on failure."""
        body = json.dumps(spec.payload).encode() if spec.payload is not None else None
        headers = self._headers(spec.auth, body is not None)
        label = f"{spec.method} {spec.path}"
        status, raw, seconds = 0, b"", 0.0
        reason = ""
        for attempt in range(1, MAX_TRIES + 1):
            started = time.monotonic()
            try:
                status, reply_headers, raw = self.transport(
                    spec.method, self.base + spec.path, headers, body
                )
            except (OSError, http.client.HTTPException) as error:  # URLError, timeout, reset...
                status, raw, reply_headers = 0, b"", {}
                reason = f"{type(error).__name__}: {getattr(error, 'reason', error)}"
            seconds = time.monotonic() - started
            if status != 429 or attempt == MAX_TRIES:
                break
            wait = _retry_seconds(reply_headers)
            self.out(f"  {spec.name}: 429 busy, waiting {wait:g} s (try {attempt} of {MAX_TRIES})")
            self.sleep(wait)
        ok = status == spec.expect
        note = "" if ok else f"  UNEXPECTED (wanted {spec.expect}){_hint(status)}"
        if status == 0:
            note += f" no answer ({reason})"
        self.out(f"{label:<34} {status:>3}  {len(raw):>9} bytes  {seconds:7.2f} s{note}")
        if not ok:
            detail = f" ({reason})" if status == 0 else ""
            self.failures.append(f"{label}: got {status}, wanted {spec.expect}{detail}")
            return None
        if spec.expect >= 300:  # an expected error answer: nothing to read
            return None
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            self.fail(f"{label}: the body is not JSON")
            return None
        if spec.shape is not None and not isinstance(data, spec.shape):
            self.fail(f"{label}: expected a JSON {spec.shape.__name__}, got {type(data).__name__}")
            return None
        return data

    def fail(self, message: str) -> None:
        self.failures.append(message)
        self.out(f"FAIL {message}")


def _retry_seconds(headers: Mapping[str, str]) -> float:
    for key, value in headers.items():
        if key.lower() == "retry-after":
            try:
                seconds = float(value)
            except ValueError:
                break
            if math.isfinite(seconds):
                return min(max(0.0, seconds), MAX_RETRY_SECONDS)
            break
    return DEFAULT_RETRY_SECONDS


def _hint(status: int) -> str:
    return {
        401: " (login missing or wrong)",
        408: " (the scan hit its time limit)",
        503: " (the API has no cache to read, or a proxy is overloaded or rate limiting)",
    }.get(status, "")


def run_smoke(smoke: Smoke, symbol: str) -> None:
    """The whole list of calls, in order; later ones need the library scan from /api/scans."""
    if smoke.credentials:
        smoke.call(Call("health, no login", "GET", "/api/health", expect=401, auth=False))
    smoke.call(Call("health", "GET", "/api/health", shape=dict))
    smoke.call(Call("meta", "GET", "/api/meta", shape=dict))
    scans = smoke.call(Call("scans", "GET", "/api/scans", shape=list))
    smoke.call(Call("catalog", "GET", "/api/catalog", shape=dict))
    if not scans:
        if scans is not None:
            smoke.fail("GET /api/scans: the strategy library is empty")
        smoke.out("skipping the calls that need a library scan")
    elif not isinstance(scans[0], dict) or not isinstance(scans[0].get("condition"), dict):
        smoke.fail("GET /api/scans: the first scan has no condition")
    else:
        condition = scans[0]["condition"]
        smoke.out(f"using the library scan {scans[0].get('id')!r}")
        checked = smoke.call(
            Call(
                "check",
                "POST",
                "/api/conditions/check",
                payload={"condition": condition},
                shape=dict,
            )
        )
        if isinstance(checked, dict) and checked.get("ok") is not True:
            smoke.fail(f"POST /api/conditions/check: the library condition is not ok: {checked}")
        found = smoke.call(
            Call("scan", "POST", "/api/scan", payload={"condition": condition}, shape=dict)
        )
        if isinstance(found, dict):
            smoke.out(
                f"  scan of {found.get('stocks_scanned', '?')} stocks matched "
                f"{len(found.get('rows', []))} rows in {round(found.get('seconds', 0), 1)} s"
            )
        smoke.call(
            Call(
                "explain",
                "POST",
                "/api/explain",
                payload={"symbol": symbol, "condition": condition},
            )
        )
    smoke.call(Call("stock", "GET", f"/api/stocks/{symbol}"))
    smoke.call(Call("made-up symbol", "GET", f"/api/stocks/{MADE_UP_SYMBOL}", expect=404))


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    transport: Transport = urllib_transport,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description="Smoke test for a running NSE screener API.")
    parser.add_argument("base_url", help="for example http://127.0.0.1:8000")
    parser.add_argument("--symbol", default="RELIANCE", help="a stock that is in the cache")
    args = parser.parse_args(argv)
    if not args.base_url.startswith(("http://", "https://")):
        parser.error("BASE_URL must start with http:// or https://")
    try:
        parts = urllib.parse.urlsplit(args.base_url)
        parts.port  # noqa: B018  (reading it raises ValueError for a bad or out-of-range port)
    except (ValueError, OverflowError):
        parser.error("BASE_URL is not a valid address (check the host and port)")
    if not parts.hostname:
        parser.error("BASE_URL has no host name")
    credentials = (env if env is not None else os.environ).get("NSE_BASIC_AUTH") or None
    if credentials is not None and ":" not in credentials:
        parser.error("NSE_BASIC_AUTH must look like user:password (the value is not shown)")
    if credentials is not None and parts.scheme != "https" and not is_loopback_host(parts.hostname):
        parser.error("with NSE_BASIC_AUTH set, BASE_URL must be https:// or on this machine")

    smoke = Smoke(args.base_url, credentials, transport, sleep)
    run_smoke(smoke, args.symbol.strip().upper())
    if smoke.failures:
        print(f"\n{len(smoke.failures)} problem(s):", file=sys.stderr)
        for line in smoke.failures:
            print(f"  {line}", file=sys.stderr)
        return 1
    print("\nall calls answered as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
