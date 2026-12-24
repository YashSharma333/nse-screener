"""GET /api/backtests...: saved backtest runs, read-only (P5, task 7)."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import user_db
from api.main import create_app
from api.routes.auth import require_user
from config import settings
from src.backtest import results
from src.backtest.dividends import Dividends
from src.backtest.results import run_backtest, write_run
from tests.test_backtest_candidates import DAYS, SIGNAL_ON_10, SPIKE, stock, strategy, write_prices

EMPTY = Dividends(rows=pd.DataFrame(columns=["symbol", "ex_date", "amount"]), unparsed=0, ignored=0)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{tmp_path / 'user_bt.db'}")
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "_engine", engine)
    app = create_app()
    fake = user_db.AuthUser(
        id=1,
        google_sub="sub-test",
        email="owner@example.com",
        name="Test Owner",
        avatar_url=None,
        role="owner",
    )
    app.dependency_overrides[require_user] = lambda: fake
    return TestClient(app)


def test_backtests_require_authentication_for_guests() -> None:
    guest = TestClient(create_app())
    for url in (
        "/api/backtests",
        "/api/backtests/abcdef123456",
        "/api/backtests/abcdef123456/trades",
        "/api/backtests/abcdef123456/equity",
    ):
        assert guest.get(url).status_code == 401


@pytest.fixture(autouse=True)
def _prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(results, "code_version", lambda: "abc1234")
    write_prices(
        [
            stock("AAA", SPIKE),
            stock("BBB", [100.0] * 12 + [110.0] + [100.0] * 47, series="SM"),
            stock("CCC", [100.0] * 14 + [110.0] + [100.0] * 45),
        ]
    )


def saved(day: int = 18, **over: Any) -> str:
    """Run a backtest and save it into the sandboxed folder; returns the run id."""
    kwargs = {
        "strategy_id": "test_strategy",
        "dividends": EMPTY,
        "capital": 100000.0,
        "now": datetime(2026, 12, day, tzinfo=UTC),
    }
    kwargs.update(over)
    output = run_backtest(strategy(SIGNAL_ON_10), **kwargs)
    write_run(output)
    return output.run.run_id


def test_the_list_gives_the_runs_newest_first_with_their_numbers(client: TestClient) -> None:
    older = saved(17)
    newer = saved(18, start=DAYS[3])
    runs = client.get("/api/backtests").json()
    assert [r["run_id"] for r in runs] == [newer, older]
    first = runs[0]
    assert first["strategy_name"] == "Test strategy"
    assert first["strategy_id"] == "test_strategy"
    assert first["survivorship_biased"] is True
    assert first["params"]["start"] == DAYS[3].isoformat()
    assert first["summary"]["trades"] == 3
    assert "spec" not in first  # the list is light: the whole record is one request away


def test_no_backtest_folder_lists_nothing(client: TestClient) -> None:
    assert not settings.BACKTESTS_DIR.exists()
    response = client.get("/api/backtests")
    assert response.status_code == 200
    assert response.json() == []


def test_a_broken_run_folder_is_skipped(client: TestClient) -> None:
    good = saved()
    broken = settings.BACKTESTS_DIR / "aaaaaaaaaaaa"
    broken.mkdir()
    (broken / "run.json").write_text("{not json")
    assert [r["run_id"] for r in client.get("/api/backtests").json()] == [good]


def test_one_run_returns_the_whole_record_with_the_cost_rates(client: TestClient) -> None:
    run_id = saved()
    body = client.get(f"/api/backtests/{run_id}").json()
    assert body["run_id"] == run_id
    assert body["cost_rates"]["default_slippage_bps"] == 10.0
    assert body["spec"]["name"] == "Test strategy"
    assert body["params"]["capital"] == 100000.0
    assert body["skipped"]["no_fill"] == 0
    assert body["dividends_unparsed"] == 0
    assert body["code_version"] == "abc1234"
    assert body["summary"]["final_equity"] > 0


def test_trades_come_in_pages_with_the_total(client: TestClient) -> None:
    run_id = saved()
    page = client.get(f"/api/backtests/{run_id}/trades?limit=2").json()
    assert page["total"] == 3
    assert (page["limit"], page["offset"]) == (2, 0)
    assert [t["symbol"] for t in page["trades"]] == ["AAA", "BBB"]  # by entry date
    rest = client.get(f"/api/backtests/{run_id}/trades?limit=2&offset=2").json()
    assert [t["symbol"] for t in rest["trades"]] == ["CCC"]
    trade = page["trades"][0]
    assert set(trade) == {
        "symbol",
        "series",
        "entry_date",
        "exit_date",
        "shares",
        "entry_price",
        "exit_price",
        "exit_reason",
        "gross_pnl",
        "costs",
        "entry_costs",
        "dividends",
        "net_pnl",
        "r_multiple",
        "days_held",
        "initial_stop",
        "partial_shares",
        "partial_exit_date",
        "partial_exit_price",
        "partial_exit_reason",
        "partial_pnl",
        "remaining_pnl",
    }
    assert trade["entry_date"] == DAYS[11].isoformat()


def test_trades_can_be_sorted_and_filtered_by_series(client: TestClient) -> None:
    run_id = saved()
    by_symbol = client.get(f"/api/backtests/{run_id}/trades?sort=symbol&descending=true").json()
    assert [t["symbol"] for t in by_symbol["trades"]] == ["CCC", "BBB", "AAA"]
    only_sm = client.get(f"/api/backtests/{run_id}/trades?series=SM").json()
    assert only_sm["total"] == 1
    assert [t["symbol"] for t in only_sm["trades"]] == ["BBB"]


def test_equity_comes_as_parallel_lists(client: TestClient) -> None:
    run_id = saved()
    body = client.get(f"/api/backtests/{run_id}/equity").json()
    assert body["dates"][0] == DAYS[0].isoformat()
    assert len(body["dates"]) == len(DAYS)
    assert len(body["equity"]) == len(body["cash"]) == len(body["open_positions"]) == len(DAYS)
    assert body["equity"][0] == 100000.0


@pytest.mark.parametrize(
    "run_id", ["000000000000", "../x", "ABCDEF123456", "abc", "0123456789abc", "%2e%2e", ".tmp-x"]
)
def test_an_unknown_or_path_like_id_is_404(client: TestClient, run_id: str) -> None:
    saved()
    for tail in ("", "/trades", "/equity"):
        assert client.get(f"/api/backtests/{run_id}{tail}").status_code == 404


def test_only_a_twelve_character_hex_name_is_served_even_when_the_folder_exists(
    client: TestClient,
) -> None:
    import shutil

    run_id = saved()
    for odd in ("ABCDEF123456", "not-a-run-id", "abcdef12345"):
        shutil.copytree(settings.BACKTESTS_DIR / run_id, settings.BACKTESTS_DIR / odd)
        assert client.get(f"/api/backtests/{odd}").status_code == 404
    assert [r["run_id"] for r in client.get("/api/backtests").json()] == [run_id]


def test_an_incomplete_run_folder_is_404_not_a_crash(client: TestClient) -> None:
    run_id = saved()
    (settings.BACKTESTS_DIR / run_id / "trades.parquet").unlink()
    assert client.get(f"/api/backtests/{run_id}/trades").status_code == 404
    assert client.get(f"/api/backtests/{run_id}").status_code == 200


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=-1", "limit=501", "limit=x", "offset=-1", "sort=evil", "series=XX"],
)
def test_a_bad_query_is_422_with_one_sentence(client: TestClient, query: str) -> None:
    run_id = saved()
    response = client.get(f"/api/backtests/{run_id}/trades?{query}")
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_the_largest_page_is_the_setting(client: TestClient) -> None:
    run_id = saved()
    ok = client.get(f"/api/backtests/{run_id}/trades?limit={settings.API_BACKTEST_TRADES_MAX}")
    assert ok.status_code == 200


def test_the_api_never_writes(client: TestClient) -> None:
    run_id = saved()

    def snapshot() -> list[tuple[str, int, int]]:
        return sorted(
            (str(p.relative_to(settings.BACKTESTS_DIR)), p.stat().st_mtime_ns, p.stat().st_size)
            for p in settings.BACKTESTS_DIR.rglob("*")
        )

    before = snapshot()
    for url in (
        "/api/backtests",
        f"/api/backtests/{run_id}",
        f"/api/backtests/{run_id}/trades",
        f"/api/backtests/{run_id}/equity",
        "/api/backtests/ffffffffffff",
    ):
        client.get(url)
    assert snapshot() == before


def test_the_api_imports_nothing_from_the_backtest_package() -> None:
    """The engine reads MySQL for dividends; the API may not (decision 19)."""
    code = (
        "import sys, api.main\n"
        "bad = [m for m in sys.modules if m.startswith("
        "('src.backtest', 'src.db', 'src.ingestion', 'src.etl'))]\n"
        "print(bad)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(settings.PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-400:]
    assert result.stdout.strip() == "[]"


def test_backtest_jobs_crud_and_cancel(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import create_engine

    from api import user_db

    engine = create_engine(f"sqlite:///{tmp_path / 'jobs.db'}")
    user_db.USER_METADATA.create_all(engine)
    monkeypatch.setattr(user_db, "_engine", engine)
    user = user_db.upsert_google_user(
        google_sub="sub-jobs-1",
        email="trader@example.com",
        name="Trader",
        avatar_url=None,
        owner_email="owner@example.com",
    )
    assert user.id > 0

    # Ensure client auth dependency resolves to this user
    from api.routes.auth import require_user

    client.app.dependency_overrides[require_user] = lambda: user

    payload = {
        "name": "My Swing Test",
        "strategy": {"name": "My Swing", "entry": {"condition": {}}, "exit": {}},
        "capital": 250000,
        "series": ["EQ"],
        "include_stcg": False,
        "include_dividends": True,
    }
    created = client.post("/api/backtests/jobs", json=payload)
    assert created.status_code == 201
    job = created.json()
    assert job["status"] == "queued"
    assert job["name"] == "My Swing Test"
    job_id = job["id"]

    listed = client.get("/api/backtests/jobs").json()
    assert [j["id"] for j in listed] == [job_id]

    fetched = client.get(f"/api/backtests/jobs/{job_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == job_id

    cancelled = client.post(f"/api/backtests/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # Cancelling an already-cancelled job returns 409
    assert client.post(f"/api/backtests/jobs/{job_id}/cancel").status_code == 409
    # Bad series returns 422
    bad = client.post("/api/backtests/jobs", json={**payload, "series": ["ZZ"]})
    assert bad.status_code == 422
    # Missing job returns 404
    assert client.get("/api/backtests/jobs/999999").status_code == 404
