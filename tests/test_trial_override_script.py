"""scripts/trial_override.py: the read-only command around src/etl/override_trial.py.

The trial itself is tested in test_override_trial.py. Here: the command reads the last loaded
day, falls back to the ex-day check when NSE's 52-week file is missing, turns --ratio into a
factor, prints text or JSON and returns exit code 0 only when the trial passed.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date

import pytest

from scripts import trial_override
from src.etl.override_trial import TrialCheck, TrialResult
from src.ingestion import nse_files

LAST_DAY = date(2026, 11, 27)


def _result(passed: bool, action: str = "apply", factor: float | None = 0.5) -> TrialResult:
    checks = (
        TrialCheck("ex-day move", passed, "-48.0%", "+4.0%"),
        TrialCheck("NSE 52-week days", None, "n/a", "n/a"),
    )
    return TrialResult("ABC", date(2026, 6, 1), action, factor, checks, passed)


@pytest.fixture
def fake_world(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Replace the database, the calendar, NSE's file and the trial; record what the trial got."""
    seen: dict = {}

    @contextmanager
    def fake_db():
        yield "SESSION"

    def fake_trial(session, symbol, event_date, action, factor, official, last_day):
        seen.update(symbol=symbol, factor=factor, official=official, last_day=last_day)
        return _result(passed=seen.get("pass", True), action=action, factor=factor)

    def no_file(day):
        raise nse_files.FetchFailed(f"no file for {day}")

    monkeypatch.setattr(trial_override, "get_db", fake_db)
    monkeypatch.setattr(trial_override, "get_trading_dates", lambda s: [date(2026, 1, 1), LAST_DAY])
    monkeypatch.setattr(trial_override.week52, "fetch_week52", no_file)
    monkeypatch.setattr(trial_override, "trial_override", fake_trial)
    return seen


def test_format_result_shows_one_line_per_check_and_the_verdict() -> None:
    text = trial_override.format_result(_result(passed=True))
    assert text.splitlines()[0] == "ABC on 2026-06-01: factor 0.5"
    assert "PASS  ex-day move: now -48.0% -> with this +4.0%" in text
    assert "n/a   NSE 52-week days" in text
    assert text.endswith("Result: PASSED")
    ignore = trial_override.format_result(_result(passed=False, action="ignore", factor=None))
    assert ignore.startswith("ABC on 2026-06-01: no event")
    assert ignore.endswith("Result: NOT PASSED")


def test_missing_52_week_file_still_runs_the_ex_day_check(fake_world, capsys, caplog) -> None:
    code = trial_override.main(["abc", "2026-06-01", "apply", "--factor", "0.5"])

    assert code == 0
    assert fake_world == {"symbol": "ABC", "factor": 0.5, "official": None, "last_day": LAST_DAY}
    assert "No NSE 52-week file for 2026-11-27" in caplog.text
    assert "Result: PASSED" in capsys.readouterr().out


def test_ratio_becomes_a_factor_and_json_is_printed(fake_world, capsys) -> None:
    code = trial_override.main(
        ["ABC", "2026-06-01", "apply", "--ratio", "split", "1", "5", "--json"]
    )

    assert code == 0
    assert fake_world["factor"] == pytest.approx(0.2)
    printed = json.loads(capsys.readouterr().out)
    assert printed["passed"] is True


def test_a_failed_trial_gives_exit_code_1(fake_world) -> None:
    fake_world["pass"] = False
    assert trial_override.main(["ABC", "2026-06-01", "ignore"]) == 1
