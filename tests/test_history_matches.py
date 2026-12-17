"""Match history: which stocks a condition matched on each of the last N trading days."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.conditions import parse_condition
from src.conditions.scan import scan
from src.conditions.storage import save_condition
from src.history import cli
from src.history.matches import (
    HistoryResult,
    compute_history,
    history_grid,
    history_matches,
    read_history,
    save_history,
)
from src.history.runs import condition_id, read_run

DAYS = list(pd.bdate_range("2025-01-01", periods=150).date)
CONDITION = parse_condition(
    {
        "type": "compare",
        "op": ">",
        "left": {"type": "indicator", "name": "ema", "params": {"length": 12}},
        "right": {"type": "indicator", "name": "sma", "params": {"length": 26}},
    }
)


def _prices() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    frames = []
    for number in range(30):
        close = 100 + np.cumsum(rng.normal(0.05 * (number % 3 - 1), 1.5, len(DAYS)))
        frames.append(
            pd.DataFrame(
                {
                    "symbol": f"S{number:03d}",
                    "date": DAYS,
                    "series": "EQ",
                    "open": close,
                    "high": close + 1,
                    "low": close - 1,
                    "close": close,
                    "volume": 1000.0,
                    "market_cap": 1e10,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> pd.DataFrame:
    prices = _prices()
    path = tmp_path / "indicators.parquet"
    pq.write_table(pa.Table.from_pandas(prices, preserve_index=False), path, row_group_size=900)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "none.parquet")
    monkeypatch.setattr(settings, "HISTORY_DIR", tmp_path / "history")
    monkeypatch.setattr(settings, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    monkeypatch.setattr("src.history.runs.code_version", lambda: "abc1234")
    return prices


def test_each_days_matches_equal_a_scan_of_that_day(cache) -> None:
    history = compute_history(CONDITION, days=20)
    assert not history.matches.empty
    for day in (DAYS[-1], DAYS[-7], DAYS[-20]):
        expected = sorted(scan(CONDITION, on_day=day).rows["symbol"])
        got = sorted(history.matches.loc[history.matches["date"] == day, "symbol"])
        assert got == expected


def test_the_last_n_trading_dates_are_listed_even_when_a_day_has_no_match(cache) -> None:
    history = compute_history(CONDITION, days=5)
    assert history.dates == DAYS[-5:]
    assert set(history.matches["date"]) <= set(DAYS[-5:])


def test_matches_are_sorted_by_date_then_symbol_with_plain_dates(cache) -> None:
    matches = compute_history(CONDITION, days=10).matches
    assert list(matches.columns) == ["date", "symbol"]
    assert all(isinstance(d, date) for d in matches["date"])
    assert matches.equals(matches.sort_values(["date", "symbol"]).reset_index(drop=True))


def test_the_same_history_twice_is_identical(cache) -> None:
    pd.testing.assert_frame_equal(
        compute_history(CONDITION, days=30).matches, compute_history(CONDITION, days=30).matches
    )


def test_a_cache_with_fewer_dates_than_asked_gives_the_dates_it_has(cache) -> None:
    history = compute_history(CONDITION, days=250)
    assert history.dates == DAYS  # 150 days: nothing is padded


@pytest.mark.parametrize("days", [0, -1, 251])
def test_days_outside_one_to_the_maximum_is_an_error(cache, days: int) -> None:
    with pytest.raises(ValueError, match="between 1 and 250"):
        compute_history(CONDITION, days=days)


def test_no_cache_is_an_error_that_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", tmp_path / "missing.parquet")
    with pytest.raises(ValueError, match="no indicator cache"):
        compute_history(CONDITION, days=5)


def test_save_and_read_round_trip_and_the_run_record_is_written(cache) -> None:
    history = compute_history(CONDITION, days=15)
    path = save_history(history)
    assert path == settings.HISTORY_DIR / f"{condition_id(CONDITION)}.parquet"
    pd.testing.assert_frame_equal(read_history(condition_id(CONDITION)), history.matches)
    record = read_run(history.run.run_id)
    assert record.matches == len(history.matches)
    assert record.data_date == DAYS[-1].isoformat()
    assert record.days == 15
    assert isinstance(history, HistoryResult)


def test_reading_an_unknown_history_names_the_id(cache) -> None:
    with pytest.raises(FileNotFoundError, match="deadbeefdeadbeef"):
        read_history("deadbeefdeadbeef")


def _saved(tmp_path: Path) -> Path:
    path = tmp_path / "scan.json"
    save_condition(path, "ema over sma", CONDITION)
    return path


def test_the_command_runs_a_saved_condition_and_shows_it(cache, tmp_path: Path, capsys) -> None:
    assert cli.main(["run", str(_saved(tmp_path)), "--days", "10"]) == 0
    out = capsys.readouterr().out
    assert condition_id(CONDITION) in out
    assert cli.main(["show", condition_id(CONDITION)]) == 0
    shown = capsys.readouterr().out
    assert DAYS[-1].isoformat() in shown


def test_the_command_exits_2_on_a_bad_file_or_days(cache, tmp_path: Path, capsys) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{nope")
    assert cli.main(["run", str(broken), "--days", "5"]) == 2
    assert "cannot read" in capsys.readouterr().err
    assert cli.main(["run", str(_saved(tmp_path)), "--days", "999"]) == 2
    assert "between 1 and 250" in capsys.readouterr().err
    assert cli.main(["show", "deadbeefdeadbeef"]) == 2


def test_scan_since_keeps_only_that_day_and_later(cache) -> None:
    everything = scan(CONDITION).rows
    since = DAYS[-30]
    kept = scan(CONDITION, since=since).rows
    expected = everything[everything["date"] >= since]
    assert len(kept) == len(expected)
    assert min(kept["date"]) >= since
    assert sorted(zip(kept["symbol"], kept["date"], strict=True)) == sorted(
        zip(expected["symbol"], expected["date"], strict=True)
    )


def test_scan_keep_returns_only_the_named_columns(cache) -> None:
    rows = scan(CONDITION, keep=["symbol", "date"]).rows
    assert list(rows.columns) == ["symbol", "date"]
    assert len(rows) == len(scan(CONDITION).rows)


def test_the_history_scan_keeps_only_three_small_columns_and_the_window(cache, monkeypatch) -> None:
    seen: dict = {}
    real = scan

    def spy(condition, **kwargs):
        seen.update(kwargs)
        return real(condition, **kwargs)

    monkeypatch.setattr("src.history.matches.scan", spy)
    compute_history(CONDITION, days=12)
    assert seen["since"] == DAYS[-12]
    assert seen["keep"] == ["symbol", "date", "series"]  # series: the grid shows it


def test_the_command_also_reads_the_entry_rule_of_a_strategy_file(
    cache, tmp_path: Path, capsys
) -> None:
    library = settings.PROJECT_ROOT / "strategies" / "library" / "swing_momentum_2r.json"
    assert cli.main(["run", str(library), "--days", "5"]) == 0
    assert "condition id" in capsys.readouterr().out


# ---- the grid (history table, task 1) -------------------------------------------------------


def _matches(rows: list[tuple[int, str, str]], dates: list[date]) -> pd.DataFrame:
    """rows: (day index, symbol, series)."""
    return pd.DataFrame(
        [{"date": dates[i], "symbol": sym, "series": ser} for i, sym, ser in rows],
        columns=["date", "symbol", "series"],
    )


GRID_DAYS = DAYS[-4:]


def test_history_matches_has_no_run_record_and_no_git_call(cache, monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise AssertionError("history_matches must not call git")

    monkeypatch.setattr("subprocess.run", boom)
    matches, dates, result = history_matches(CONDITION, days=10)
    assert dates == DAYS[-10:]
    assert list(matches.columns) == ["date", "symbol", "series"]
    assert result.stocks_scanned == 30


def test_compute_history_still_returns_a_run_record_and_two_columns(cache) -> None:
    history = compute_history(CONDITION, days=10)
    assert isinstance(history.run.run_id, str)
    assert list(history.matches.columns) == ["date", "symbol"]


def test_history_matches_limits_to_the_given_series(tmp_path, monkeypatch) -> None:
    prices = _prices()
    prices["series"] = np.where(prices["symbol"].str[-1].astype(int) % 2 == 0, "EQ", "BE")
    path = tmp_path / "indicators.parquet"
    pq.write_table(pa.Table.from_pandas(prices, preserve_index=False), path, row_group_size=900)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "none.parquet")
    both, _, _ = history_matches(CONDITION, days=20)
    only_be, _, _ = history_matches(CONDITION, days=20, series=["BE"])
    assert set(both["series"]) == {"EQ", "BE"}
    assert set(only_be["series"]) == {"BE"}
    assert len(only_be) == int((both["series"] == "BE").sum())


def test_history_grid_orders_rows_by_days_hit_then_symbol() -> None:
    matches = _matches(
        [(0, "BBB", "EQ"), (1, "BBB", "EQ"), (1, "AAA", "EQ"), (3, "CCC", "EQ"), (0, "CCC", "EQ")],
        GRID_DAYS,
    )
    grid = history_grid(matches, GRID_DAYS, max_rows=10)
    assert [row["symbol"] for row in grid["rows"]] == ["BBB", "CCC", "AAA"]
    assert grid["days"] == [d.isoformat() for d in GRID_DAYS]


def test_history_grid_days_hit_indexes_point_into_days() -> None:
    matches = _matches([(0, "AAA", "EQ"), (3, "AAA", "EQ")], GRID_DAYS)
    row = history_grid(matches, GRID_DAYS, max_rows=10)["rows"][0]
    assert row == {"symbol": "AAA", "series": "EQ", "days_hit": [0, 3]}


def test_history_grid_counts_are_true_counts_when_rows_are_cut() -> None:
    matches = _matches([(0, "AAA", "EQ"), (0, "BBB", "EQ"), (0, "CCC", "EQ")], GRID_DAYS)
    grid = history_grid(matches, GRID_DAYS, max_rows=2)
    assert len(grid["rows"]) == 2
    assert grid["counts"] == [3, 0, 0, 0]
    assert grid["total_stocks"] == 3
    assert grid["truncated"] is True


def test_history_grid_without_matches_keeps_the_day_headers() -> None:
    grid = history_grid(_matches([], GRID_DAYS), GRID_DAYS, max_rows=10)
    assert grid == {
        "days": [d.isoformat() for d in GRID_DAYS],
        "counts": [0, 0, 0, 0],
        "rows": [],
        "total_stocks": 0,
        "truncated": False,
    }


def test_the_last_column_equals_a_one_day_scan(cache) -> None:
    matches, dates, _ = history_matches(CONDITION, days=10)
    grid = history_grid(matches, dates, max_rows=500)
    last = len(dates) - 1
    hit_last = sorted(row["symbol"] for row in grid["rows"] if last in row["days_hit"])
    assert hit_last == sorted(scan(CONDITION, on_day=dates[-1]).rows["symbol"])
    assert grid["counts"][last] == len(hit_last)
