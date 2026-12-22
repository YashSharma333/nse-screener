"""Offline tests for the single-job backtest queue worker (Phase 7B)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.backtest import worker
from src.db.models import BacktestJob, Base, User
from tests.test_backtest_candidates import SIGNAL_ON_10, SPIKE, stock, strategy, write_prices
from tests.test_backtest_results import EMPTY


def _session() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add(
        User(
            google_sub="sub-worker-1",
            email="worker@example.com",
            name="Worker Test",
            role="user",
        )
    )
    db.flush()
    return db


def test_in_quiet_window_boundaries() -> None:
    assert not worker.in_quiet_window(datetime(2026, 12, 22, 17, 54, tzinfo=UTC))
    assert worker.in_quiet_window(datetime(2026, 12, 22, 17, 55, tzinfo=UTC))
    assert worker.in_quiet_window(datetime(2026, 12, 22, 18, 30, tzinfo=UTC))
    assert not worker.in_quiet_window(datetime(2026, 12, 22, 19, 0, tzinfo=UTC))


def test_worker_pauses_in_quiet_window() -> None:
    db = _session()
    user = db.query(User).one()
    db.add(
        BacktestJob(
            user_id=user.id,
            name="Queued Run",
            strategy_json=strategy(SIGNAL_ON_10).to_json(),
            params_json=json.dumps({"capital": 100000.0}),
            status="queued",
        )
    )
    db.flush()
    quiet_now = datetime(2026, 12, 22, 18, 10, tzinfo=UTC)
    assert worker.process_next_job(db, now=quiet_now) is None
    assert db.query(BacktestJob).one().status == "queued"


def test_worker_runs_one_job_and_records_completion(tmp_path: Path, monkeypatch) -> None:
    write_prices([stock("AAA", SPIKE)])
    monkeypatch.setattr("src.backtest.results.load_dividends", lambda: EMPTY)
    monkeypatch.setattr("src.backtest.results.code_version", lambda: "abc1234")
    db = _session()
    user = db.query(User).one()
    job = BacktestJob(
        user_id=user.id,
        name="My Swing Run",
        strategy_json=strategy(SIGNAL_ON_10).to_json(),
        params_json=json.dumps({"capital": 100000.0, "include_dividends": False}),
        status="queued",
    )
    db.add(job)
    db.flush()

    daytime = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    processed = worker.process_next_job(db, now=daytime, backtests_dir=tmp_path)
    assert processed == job.id
    assert job.status == "completed"
    assert job.run_id is not None and len(job.run_id) == 12
    assert (tmp_path / job.run_id / "run.json").is_file()


def test_worker_marks_invalid_strategy_as_failed() -> None:
    db = _session()
    user = db.query(User).one()
    job = BacktestJob(
        user_id=user.id,
        name="Broken Run",
        strategy_json='{"bad": true}',
        params_json="{}",
        status="queued",
    )
    db.add(job)
    db.flush()

    daytime = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    processed = worker.process_next_job(db, now=daytime)
    assert processed == job.id
    assert job.status == "failed"
    assert job.error_message is not None
