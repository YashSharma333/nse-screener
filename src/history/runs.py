"""Run records: everything needed to reproduce one scan, saved as one small JSON file.

A record holds the rules, the data date, the code version and the settings a scan used, plus its
numbers (stocks scanned, matches, seconds). The ``run_id`` is made from the inputs only (rules, data
date, code version, indicator schema, window and cache token), so the same inputs always give the
same id and a rebuilt cache gives a new one. Files live in
``settings.RUNS_DIR``; only the command line writes them, never the API (decision 19: readers never
write real data).
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from config import settings
from src.computation import cache_reader
from src.computation.indicators import INDICATORS_SCHEMA_VERSION
from src.conditions.key import condition_key
from src.conditions.nodes import Node, condition_to_dict
from src.conditions.scan import ScanResult

logger = logging.getLogger("src.history.runs")


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    condition: dict[str, Any]
    condition_id: str
    data_date: str
    indicators_schema_version: int
    code_version: str
    settings: dict[str, Any]
    stocks_scanned: int
    matches: int
    seconds: float
    started_at: str
    days: int | None = None  # the window of a history run (None: a one-day scan)
    cache_token: str = ""  # which cache the run read: changes when the cache is rebuilt


def condition_id(condition: Node) -> str:
    """16 hex characters naming a condition (labels and notes do not change it)."""
    return hashlib.sha256(condition_key(condition).encode()).hexdigest()[:16]


def git_short_sha() -> str:
    """The short commit id of the code that ran, or ``"unknown"`` (no git, not a checkout)."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=settings.PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and sha.isalnum() else "unknown"


def code_version() -> str:
    return git_short_sha()


def _settings_used() -> dict[str, Any]:
    """The tunables that can change a scan's answer."""
    return {
        "SCAN_TIME_LIMIT_SECONDS": settings.SCAN_TIME_LIMIT_SECONDS,
        "SCAN_HISTORY_TOLERANCE": settings.SCAN_HISTORY_TOLERANCE,
        "RS_RATING_WEIGHTS": [list(pair) for pair in settings.RS_RATING_WEIGHTS],
        "RS_RATING_MIN_STOCKS": settings.RS_RATING_MIN_STOCKS,
    }


def make_run(
    condition: Node,
    result: ScanResult,
    *,
    data_date: date | None = None,
    now: datetime | None = None,
    days: int | None = None,
) -> RunRecord:
    """The record of one scan. ``data_date`` defaults to the scan's day, else the cache's newest."""
    day = data_date or result.day or cache_reader.latest_day()
    data_text = day.isoformat() if day is not None else "unknown"
    version = code_version()
    key = condition_key(condition)
    mtime, fingerprint = cache_reader.cache_token()
    token = f"{mtime}:{fingerprint}"
    # The cache token is part of the id: a rebuilt cache (a new split, a new RS Rating file) can
    # change old days' matches, and the record must not look the same as before.
    run_id = hashlib.sha256(
        "|".join(
            [key, data_text, version, str(INDICATORS_SCHEMA_VERSION), str(days), token]
        ).encode()
    ).hexdigest()[:16]
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return RunRecord(
        run_id=run_id,
        condition=condition_to_dict(condition),
        condition_id=condition_id(condition),
        data_date=data_text,
        indicators_schema_version=INDICATORS_SCHEMA_VERSION,
        code_version=version,
        settings=_settings_used(),
        stocks_scanned=result.stocks_scanned,
        matches=len(result.rows),
        seconds=result.seconds,
        started_at=moment.isoformat(),
        days=days,
        cache_token=token,
    )


def write_run(record: RunRecord, runs_dir: Path | None = None) -> Path:
    """Save ``record`` as ``<runs_dir>/<run_id>.json`` (temp file, then rename)."""
    folder = runs_dir or settings.RUNS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{record.run_id}.json"
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(asdict(record), indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)
    return path


def read_run(run_id: str, runs_dir: Path | None = None) -> RunRecord:
    path = (runs_dir or settings.RUNS_DIR) / f"{run_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"no run record {run_id!r} in {path.parent}")
    return RunRecord(**json.loads(path.read_text(encoding="utf-8")))


def list_runs(runs_dir: Path | None = None) -> list[RunRecord]:
    """Every readable record, newest first. A broken file is skipped with a warning."""
    folder = runs_dir or settings.RUNS_DIR
    if not folder.exists():
        return []
    records = []
    for path in sorted(folder.glob("*.json")):
        try:
            records.append(RunRecord(**json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Skipping run record %s: %s", path.name, exc)
    return sorted(records, key=lambda r: r.started_at, reverse=True)
