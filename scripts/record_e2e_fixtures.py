"""Record real API answers for the browser tests into web/e2e/fixtures/.

Needs the dev requirements (it imports the API tests' helpers, so pytest must be installed).
Run from the repo root after any API change or a change to ``strategies/library``:
``python -m scripts.record_e2e_fixtures``. ``tests/test_e2e_fixtures.py`` fails when the
committed files differ from a fresh recording, so the Playwright specs cannot drift from the API.

The answers come from the real app (``TestClient``) on the same fake two-stock cache the API
tests build (``tests.test_api_scan._build_cache``), in a temporary folder: the real cache,
``data/`` and ``reports/`` are never read or written.

Values that would differ between runs or machines are fixed, and only these:
- ``seconds`` of every scan answer is set to ``FIXED_SECONDS`` (it is a stopwatch reading);
- "today" is pinned to the day after the fake data, so /api/health says ``stale: false``;
- every float is rounded to ``DECIMALS`` places, so a last-digit difference between numpy or
  pandas versions cannot change a file.
Files hold sorted keys, two-space indent and a final newline. A status text such as the 422
phrase (which Python 3.13 renamed) is never recorded: only bodies of 200 answers are written.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

from fastapi.testclient import TestClient

from api import deps, scanning
from api.main import create_app
from api.routes import meta as meta_routes
from api.stocks import reset_stock_cache
from config import settings
from config.settings import PROJECT_ROOT

# One definition of the fake cache and of the two-series condition, not copies.
from tests.test_api_scan import EITHER, _build_cache

DEFAULT_OUT = PROJECT_ROOT / "web" / "e2e" / "fixtures"
FIXED_SECONDS = 0.5
DECIMALS = 6
SYMBOL = "AAA"
# The hover chart on the results table asks for this many days of a stock.
PREVIEW_DAYS = 63


def _clean(value: Any) -> Any:
    """Round floats (recursively) so the files do not depend on the last digit of a float."""
    if isinstance(value, float):
        return round(value, DECIMALS)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value


def _write(out: Path, name: str, body: Any) -> Path:
    path = out / f"{name}.json"
    path.write_text(json.dumps(_clean(body), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _reset_caches() -> None:
    meta_routes.reset_meta_cache()
    scanning.reset_scan_cache()
    reset_stock_cache()


@contextmanager
def _fake_world(folder: Path) -> Iterator[TestClient]:
    """The real app on a fake cache in ``folder``; settings are put back on exit."""
    cache = folder / "indicators.parquet"
    _build_cache(cache)
    last_day = dt.date.fromisoformat(
        json.loads(cache.with_suffix(".meta.json").read_text(encoding="utf-8"))["db_max_date"]
    )
    with (
        mock.patch.object(settings, "INDICATORS_CACHE_PATH", cache),
        mock.patch.object(deps, "today", return_value=last_day + dt.timedelta(days=1)),
    ):
        _reset_caches()
        try:
            yield TestClient(create_app())
        finally:
            _reset_caches()  # nothing of the fake cache stays in memory for the next caller


def _get(client: TestClient, url: str) -> Any:
    response = client.get(url)
    assert response.status_code == 200, (url, response.status_code, response.text)
    return response.json()


def _post(client: TestClient, url: str, body: dict[str, Any]) -> Any:
    response = client.post(url, json=body)
    assert response.status_code == 200, (url, response.status_code, response.text)
    return response.json()


def record(out: Path = DEFAULT_OUT) -> list[Path]:
    """Write every fixture into ``out`` (created if missing); returns the files written."""
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, _fake_world(Path(folder)) as client:
        scans = _get(client, "/api/scans")
        # The first library rule matches neither fake stock, so the scan answer comes from EITHER:
        # AAA (EQ) and BBB (SM) both pass, which lets a spec change the Series chip.
        condition = scans[0]["condition"]
        scan = _post(client, "/api/scan", {"condition": EITHER})
        scan["seconds"] = FIXED_SECONDS
        return [
            _write(out, "health", _get(client, "/api/health")),
            _write(out, "meta", _get(client, "/api/meta")),
            _write(out, "scans", scans),
            _write(out, "catalog", _get(client, "/api/catalog")),
            _write(out, "scan", scan),
            _write(out, "stock_AAA", _get(client, f"/api/stocks/{SYMBOL}")),
            _write(
                out, "stock_AAA_days63", _get(client, f"/api/stocks/{SYMBOL}?days={PREVIEW_DAYS}")
            ),
            _write(
                out,
                "explain",
                _post(client, "/api/explain", {"symbol": SYMBOL, "condition": condition}),
            ),
            _write(out, "check", _post(client, "/api/conditions/check", {"condition": condition})),
        ]


def main() -> int:
    for path in record():
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
