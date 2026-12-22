"""Single-job backtest queue worker (Phase 7B).

Polls ``backtest_jobs`` one queued job at a time (FIFO), pausing automatically during the nightly
data-update window (``BACKTEST_QUIET_START_UTC`` to ``BACKTEST_QUIET_END_UTC``) so the 1 GB RAM VM
never runs a backtest concurrently with ``nightly_update.sh``.

Usage:
    python -m src.backtest.worker --once   # process at most one queued job and exit
    python -m src.backtest.worker          # poll continuously
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.backtest.prices import BacktestPricesMissingError
from src.backtest.results import run_backtest, write_run
from src.common.db import use_session
from src.conditions.nodes import ConditionError
from src.db.models import BacktestJob
from src.strategies.spec import StrategySpec

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def in_quiet_window(now: datetime | None = None) -> bool:
    """True when ``now`` (UTC) falls inside the nightly update quiet window."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    minutes = current.hour * 60 + current.minute
    start_h, start_m = settings.BACKTEST_QUIET_START_UTC
    end_h, end_m = settings.BACKTEST_QUIET_END_UTC
    start = start_h * 60 + start_m
    end = end_h * 60 + end_m
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def _slug(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")
    return cleaned[:48] or "custom_strategy"


def process_next_job(
    session: Session | None = None,
    *,
    now: datetime | None = None,
    backtests_dir: Path | None = None,
) -> int | None:
    """Claim and run the oldest ``queued`` job if outside the quiet window.

    Returns the processed job's ``id``, or ``None`` if paused or no job is queued.
    """
    if in_quiet_window(now):
        logger.info("Inside nightly quiet window; skipping backtest job poll")
        return None

    with use_session(session) as db:
        job = db.execute(
            select(BacktestJob)
            .where(BacktestJob.status == "queued")
            .order_by(BacktestJob.created_at.asc(), BacktestJob.id.asc())
            .limit(1)
        ).scalar_one_or_none()
        if job is None:
            return None

        job.status = "running"
        job.started_at = _utcnow()
        job_id = int(job.id)
        if session is None:
            db.commit()

        try:
            spec = StrategySpec.model_validate_json(job.strategy_json)
            params = json.loads(job.params_json)
            series_raw = params.get("series")
            series = tuple(str(s) for s in series_raw) if series_raw else None
            output = run_backtest(
                spec,
                strategy_id=_slug(job.name),
                start=_parse_date(params.get("start")),
                end=_parse_date(params.get("end")),
                capital=params.get("capital"),
                series=series,
                include_stcg=bool(params.get("include_stcg", False)),
                include_dividends=bool(params.get("include_dividends", True)),
            )
            write_run(output, backtests_dir=backtests_dir)
            job.status = "completed"
            job.run_id = output.run.run_id
            job.error_message = None
        except (
            ValueError,
            ValidationError,
            ConditionError,
            RuntimeError,
            BacktestPricesMissingError,
        ) as exc:
            logger.warning("Backtest job %s failed: %s", job_id, exc)
            job.status = "failed"
            job.error_message = str(exc)[:2000]
        finally:
            job.finished_at = _utcnow()
            if session is None:
                db.commit()
        return job_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.backtest.worker", description=__doc__)
    parser.add_argument("--once", action="store_true", help="process at most one job and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.once:
        processed = process_next_job()
        logger.info("Processed job: %s", processed)
        return 0

    while True:
        processed = process_next_job()
        if processed is None:
            time.sleep(settings.BACKTEST_WORKER_POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
