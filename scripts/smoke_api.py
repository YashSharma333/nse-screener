"""Smoke test for a running API: python scripts/smoke_api.py BASE_URL [--symbol RELIANCE].

Calls every kind of endpoint once, prints status, bytes and seconds, and exits 1 when any call
answers something unexpected. Standard library only, so it runs anywhere.

The login (when nginx asks for one) comes from the environment only, never from an argument
(arguments show in `ps`):  NSE_BASIC_AUTH=user:password python scripts/smoke_api.py https://...
With a login set, it also checks that /api/health WITHOUT it answers 401.

A 429 (another scan is running) is retried after Retry-After seconds, up to 6 tries. A 408 (the
scan hit its time limit) is reported as a failure and not retried: a retry would hold the single
scan lock for another full time limit.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# (method, url, headers, body) -> (status, headers, body). Replaced in tests.
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]

MAX_TRIES = 6
DEFAULT_RETRY_SECONDS = 5.0
TIMEOUT_SECONDS = 200.0  # above the proxy's 150 s, so the proxy's answer is what we see
MADE_UP_SYMBOL = "NOSUCHSTOCKZZ"


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, dict[str, str], bytes]:
    """One HTTP call with urllib; an error status is a normal answer here, not an exception."""
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


@dataclass
class Call:
    name: str
    method: str
    path: str
    expect: int = 200
    payload: Any = None
    auth: bool = True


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
        headers = {"Accept": "application/json"}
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
        status, raw, seconds = 0, b"", 0.0
        for attempt in range(1, MAX_TRIES + 1):
            started = time.monotonic()
            status, reply_headers, raw = self.transport(
                spec.method, self.base + spec.path, headers, body
            )
            seconds = time.monotonic() - started
            if status != 429 or attempt == MAX_TRIES:
                break
            wait = _retry_seconds(reply_headers)
            self.out(f"  {spec.name}: 429 busy, waiting {wait:g} s (try {attempt} of {MAX_TRIES})")
            self.sleep(wait)
        ok = status == spec.expect
        note = "" if ok else f"  UNEXPECTED (wanted {spec.expect}){_hint(status)}"
        label = f"{spec.method} {spec.path}"
        self.out(f"{label:<34} {status:>3}  {len(raw):>9} bytes  {seconds:7.2f} s{note}")
        if not ok:
            self.failures.append(f"{label}: got {status}, wanted {spec.expect}")
            return None
        if spec.expect >= 300:  # an expected error answer: nothing to read
            return None
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            self.failures.append(f"{label}: the body is not JSON")
            self.out("  the body is not JSON")
            return None

    def fail(self, message: str) -> None:
        self.failures.append(message)
        self.out(f"FAIL {message}")


def _retry_seconds(headers: Mapping[str, str]) -> float:
    for key, value in headers.items():
        if key.lower() == "retry-after":
            try:
                return max(0.0, float(value))
            except ValueError:
                break
    return DEFAULT_RETRY_SECONDS


def _hint(status: int) -> str:
    return {
        401: " (login missing or wrong)",
        408: " (the scan hit its time limit)",
        503: " (the API has no cache to read)",
    }.get(status, "")


def run_smoke(smoke: Smoke, symbol: str) -> None:
    """The whole list of calls, in order; later ones need the library scan from /api/scans."""
    if smoke.credentials:
        smoke.call(Call("health, no login", "GET", "/api/health", expect=401, auth=False))
    smoke.call(Call("health", "GET", "/api/health"))
    smoke.call(Call("meta", "GET", "/api/meta"))
    scans = smoke.call(Call("scans", "GET", "/api/scans"))
    smoke.call(Call("catalog", "GET", "/api/catalog"))
    if not scans:
        if scans is not None:
            smoke.fail("GET /api/scans: the strategy library is empty")
        smoke.out("skipping the calls that need a library scan")
    else:
        condition = scans[0]["condition"]
        smoke.out(f"using the library scan {scans[0].get('id')!r}")
        checked = smoke.call(
            Call("check", "POST", "/api/conditions/check", payload={"condition": condition})
        )
        if checked is not None and checked.get("ok") is not True:
            smoke.fail(f"POST /api/conditions/check: the library condition is not ok: {checked}")
        found = smoke.call(Call("scan", "POST", "/api/scan", payload={"condition": condition}))
        if found is not None:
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
    credentials = (env if env is not None else os.environ).get("NSE_BASIC_AUTH") or None
    if credentials is not None and ":" not in credentials:
        parser.error("NSE_BASIC_AUTH must look like user:password (the value is not shown)")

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
