"""Run records: the exact rules, data date and settings of a scan, saved as one JSON file."""

from __future__ import annotations

import json
from dataclasses import fields
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from config import settings
from src.conditions import parse_condition
from src.conditions.nodes import condition_to_dict
from src.conditions.scan import ScanResult
from src.history import runs
from src.history.runs import RunRecord, list_runs, make_run, read_run, write_run

CONDITION = parse_condition(
    {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": 100},
        "note": "price above 100",
    }
)
OTHER = parse_condition(
    {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": 200},
    }
)
DAY = date(2026, 12, 16)
NOW = datetime(2026, 12, 17, 9, 30, 15, tzinfo=UTC)


def _result(matches: int = 7) -> ScanResult:
    rows = pd.DataFrame({"symbol": [f"S{i}" for i in range(matches)], "date": [DAY] * matches})
    return ScanResult(rows=rows, stocks_scanned=3415, seconds=8.5, day=DAY)


@pytest.fixture(autouse=True)
def _fixed_code_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "code_version", lambda: "abc1234")


def _make(condition=CONDITION, **kwargs) -> RunRecord:
    return make_run(condition, _result(), now=NOW, **kwargs)


def test_a_record_holds_the_rules_the_data_date_and_the_numbers() -> None:
    record = _make()
    assert record.condition["type"] == "compare"
    assert record.data_date == "2026-12-16"
    assert record.stocks_scanned == 3415
    assert record.matches == 7
    assert record.seconds == 8.5
    assert record.started_at == "2026-12-17T09:30:15+00:00"
    assert record.code_version == "abc1234"
    assert record.indicators_schema_version >= 1
    assert record.settings["SCAN_TIME_LIMIT_SECONDS"] == settings.SCAN_TIME_LIMIT_SECONDS
    assert record.settings["RS_RATING_MIN_STOCKS"] == settings.RS_RATING_MIN_STOCKS


def test_the_same_inputs_give_the_same_run_id() -> None:
    assert _make().run_id == _make().run_id
    renoted = parse_condition({**condition_to_dict(CONDITION), "note": "another note"})
    assert _make(renoted).run_id == _make().run_id  # a note changes no number


def test_a_different_condition_data_date_or_code_changes_the_run_id(monkeypatch) -> None:
    base = _make().run_id
    assert _make(OTHER).run_id != base
    assert _make(data_date=date(2026, 12, 15)).run_id != base
    monkeypatch.setattr(runs, "code_version", lambda: "def5678")
    assert _make().run_id != base


def test_the_run_id_is_16_hex_characters() -> None:
    run_id = _make().run_id
    assert len(run_id) == 16
    int(run_id, 16)


def test_a_record_written_and_read_back_is_the_same(tmp_path: Path) -> None:
    record = _make()
    path = write_run(record, tmp_path)
    assert path == tmp_path / f"{record.run_id}.json"
    assert read_run(record.run_id, tmp_path) == record


def test_the_default_folder_is_the_runs_setting(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "RUNS_DIR", tmp_path / "runs")
    record = _make()
    path = write_run(record)
    assert path.parent == tmp_path / "runs"
    assert read_run(record.run_id) == record


def test_reading_an_unknown_run_names_the_id(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="0123456789abcdef"):
        read_run("0123456789abcdef", tmp_path)


def test_runs_are_listed_newest_first_and_a_broken_file_is_skipped(tmp_path: Path, caplog) -> None:
    older = make_run(CONDITION, _result(), now=datetime(2026, 12, 15, tzinfo=UTC))
    newer = make_run(OTHER, _result(), now=datetime(2026, 12, 17, tzinfo=UTC))
    write_run(older, tmp_path)
    write_run(newer, tmp_path)
    (tmp_path / "broken.json").write_text("{not json")
    (tmp_path / "notes.txt").write_text("ignored")
    assert [r.run_id for r in list_runs(tmp_path)] == [newer.run_id, older.run_id]
    assert "broken.json" in caplog.text


def test_no_runs_folder_lists_nothing(tmp_path: Path) -> None:
    assert list_runs(tmp_path / "missing") == []


def test_a_record_is_plain_data_without_secrets(tmp_path: Path) -> None:
    names = {f.name for f in fields(RunRecord)}
    assert names == {
        "run_id",
        "condition",
        "condition_id",
        "days",
        "cache_token",
        "data_date",
        "indicators_schema_version",
        "code_version",
        "settings",
        "stocks_scanned",
        "matches",
        "seconds",
        "started_at",
    }
    text = write_run(_make(), tmp_path).read_text().lower()
    assert "password" not in text
    assert "telegram" not in text
    assert "secret" not in text
    json.loads(text)  # one valid JSON document


def test_the_code_version_is_a_short_commit_or_unknown() -> None:
    version = runs.git_short_sha()  # the real one: the patch above replaces code_version only
    assert version == "unknown" or (4 <= len(version) <= 40 and version.isalnum())


def test_the_code_version_is_unknown_when_git_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(runs.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert runs.git_short_sha() == "unknown"


def test_run_records_and_match_history_are_git_ignored() -> None:
    ignored = (settings.PROJECT_ROOT / ".gitignore").read_text().splitlines()
    assert "data/runs/*" in ignored
    assert "data/history/*" in ignored


def test_a_different_window_or_a_rebuilt_cache_gives_a_different_run_id(monkeypatch) -> None:
    base = _make().run_id
    assert _make(days=10).run_id != _make(days=60).run_id
    assert _make(days=10).run_id != base
    assert _make(days=10).days == 10
    monkeypatch.setattr(runs.cache_reader, "cache_token", lambda: (1.0, "rebuilt:7"))
    rebuilt = _make()
    assert rebuilt.run_id != base  # same data date and code, but the cache (a split) changed
    assert rebuilt.cache_token == "1.0:rebuilt:7"


def test_a_record_without_the_new_fields_still_reads_back(tmp_path: Path) -> None:
    record = _make()
    path = write_run(record, tmp_path)
    data = json.loads(path.read_text())
    del data["days"], data["cache_token"]  # a record written before these fields existed
    path.write_text(json.dumps(data))
    old = read_run(record.run_id, tmp_path)
    assert old.days is None
    assert old.cache_token == ""
