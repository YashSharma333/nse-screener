"""Comparing our match history with Chartink exports (synthetic files only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from config import settings
from src.conditions import parse_condition
from src.db.models import AdjFactor, Base
from src.history import cli
from src.history.matches import compute_history, save_history
from src.history.reconcile import compare, load_action_dates, read_chartink
from src.history.runs import condition_id

D1, D2, D3 = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


def _ours(rows: list[tuple[date, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["date", "symbol"])


def _write_chartink(folder: Path, day: date, symbols: list[str], *, name: str = "Symbol") -> None:
    pd.DataFrame({"Sr.": range(1, len(symbols) + 1), "Stock Name": symbols, name: symbols}).to_csv(
        folder / f"{day.isoformat()}.csv", index=False
    )


# ---------------------------------------------------------------------------
# reading the exports
# ---------------------------------------------------------------------------
def test_a_folder_of_dated_files_is_read(tmp_path: Path) -> None:
    _write_chartink(tmp_path, D1, ["AAA", "BBB"])
    _write_chartink(tmp_path, D2, [])
    files = read_chartink(tmp_path)
    assert files.dates == [D1, D2]  # an empty day is still a day Chartink answered
    assert sorted(zip(files.matches["date"], files.matches["symbol"], strict=True)) == [
        (D1, "AAA"),
        (D1, "BBB"),
    ]


def test_one_file_with_a_date_column_and_lowercase_symbol_is_read(tmp_path: Path) -> None:
    path = tmp_path / "all.csv"
    pd.DataFrame({"date": ["2026-12-14", "2026-12-15"], "symbol": [" aaa ", "BBB"]}).to_csv(
        path, index=False
    )
    files = read_chartink(path)
    assert files.dates == [D1, D2]
    assert sorted(files.matches["symbol"]) == ["AAA", "BBB"]  # trimmed and upper-cased


def test_a_file_with_no_symbol_column_says_which_columns_it_has(tmp_path: Path) -> None:
    pd.DataFrame({"Ticker": ["AAA"]}).to_csv(tmp_path / "2026-12-14.csv", index=False)
    with pytest.raises(ValueError, match="Ticker"):
        read_chartink(tmp_path)


def test_a_file_with_no_date_anywhere_is_an_error(tmp_path: Path) -> None:
    pd.DataFrame({"Symbol": ["AAA"]}).to_csv(tmp_path / "export.csv", index=False)
    with pytest.raises(ValueError, match="date"):
        read_chartink(tmp_path)


def test_a_missing_path_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read_chartink(tmp_path / "nope")


# ---------------------------------------------------------------------------
# compare
# ---------------------------------------------------------------------------
def _files(tmp_path: Path, by_day: dict[date, list[str]]):
    for day, symbols in by_day.items():
        _write_chartink(tmp_path, day, symbols)
    return read_chartink(tmp_path)


def test_identical_sets_have_no_differences(tmp_path: Path) -> None:
    result = compare(_ours([(D1, "AAA"), (D1, "BBB")]), _files(tmp_path, {D1: ["AAA", "BBB"]}))
    row = result.per_date.iloc[0]
    assert (row["ours"], row["theirs"], row["both"]) == (2, 2, 2)
    assert (row["only_ours"], row["only_theirs"]) == (0, 0)
    assert result.only_ours.empty
    assert result.only_theirs.empty


def test_an_extra_stock_on_each_side_lands_in_the_right_list(tmp_path: Path) -> None:
    result = compare(_ours([(D1, "AAA"), (D1, "OURS")]), _files(tmp_path, {D1: ["AAA", "THEIRS"]}))
    assert result.only_ours["symbol"].tolist() == ["OURS"]
    assert result.only_theirs["symbol"].tolist() == ["THEIRS"]
    row = result.per_date.iloc[0]
    assert (row["both"], row["only_ours"], row["only_theirs"]) == (1, 1, 1)


def test_a_stock_chartink_lists_that_we_have_no_rows_for_is_unknown_not_a_miss(
    tmp_path: Path,
) -> None:
    result = compare(
        _ours([(D1, "AAA")]),
        _files(tmp_path, {D1: ["AAA", "GHOST"]}),
        known_symbols={"AAA", "BBB"},
    )
    assert result.unknown_symbols["symbol"].tolist() == ["GHOST"]
    assert result.only_theirs.empty


def test_days_only_one_side_has_are_rows_with_zeros_and_marked(tmp_path: Path) -> None:
    result = compare(
        _ours([(D1, "AAA"), (D2, "BBB")]), _files(tmp_path, {D1: ["AAA"], D3: ["CCC"]})
    )
    per_date = result.per_date.set_index("date")
    assert list(per_date.index) == [D1, D2, D3]
    assert per_date.loc[D2, "theirs"] == 0
    assert bool(per_date.loc[D2, "compared"]) is False  # Chartink gave no file for that day
    assert bool(per_date.loc[D1, "compared"]) is True
    assert per_date.loc[D3, "ours"] == 0
    assert bool(per_date.loc[D3, "compared"]) is True


def test_a_difference_near_a_corporate_action_is_flagged(tmp_path: Path) -> None:
    actions = pd.DataFrame({"symbol": ["OURS"], "date": [date(2026, 11, 20)]})  # 26 days before
    old = pd.DataFrame({"symbol": ["THEIRS"], "date": [date(2026, 6, 1)]})  # long before
    result = compare(
        _ours([(D1, "OURS")]),
        _files(tmp_path, {D1: ["THEIRS"]}),
        actions=pd.concat([actions, old]),
    )
    assert result.only_ours["recent_action"].tolist() == [True]
    assert result.only_theirs["recent_action"].tolist() == [False]
    assert result.unexplained == 1


def test_an_action_after_the_day_does_not_explain_it(tmp_path: Path) -> None:
    actions = pd.DataFrame({"symbol": ["OURS"], "date": [date(2026, 12, 20)]})
    result = compare(_ours([(D1, "OURS")]), _files(tmp_path, {D1: []}), actions=actions)
    assert result.only_ours["recent_action"].tolist() == [False]


def test_without_action_data_the_flag_is_unknown_for_every_difference(tmp_path: Path) -> None:
    result = compare(_ours([(D1, "OURS")]), _files(tmp_path, {D1: []}), actions=None)
    assert result.only_ours["recent_action"].isna().all()
    assert result.unexplained == 1


def test_only_days_chartink_answered_count_as_differences(tmp_path: Path) -> None:
    result = compare(_ours([(D1, "AAA"), (D2, "BBB")]), _files(tmp_path, {D1: ["AAA"]}))
    assert result.only_ours.empty  # D2 had no Chartink file: not a miss
    assert result.unexplained == 0


# ---------------------------------------------------------------------------
# action dates from the database
# ---------------------------------------------------------------------------
def test_action_dates_come_from_the_adjustment_factors() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(AdjFactor(symbol="AAA", date=date(2026, 10, 13), factor=0.1))
        session.commit()
        actions = load_action_dates(session)
    assert actions.to_dict("records") == [{"symbol": "AAA", "date": date(2026, 10, 13)}]


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------
@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    days = list(pd.bdate_range("2025-01-01", periods=80).date)
    rng = np.random.default_rng(2)
    frames = []
    for number in range(12):
        close = 100 + np.cumsum(rng.normal(0.1 * (number % 3 - 1), 1.5, len(days)))
        frames.append(
            pd.DataFrame(
                {
                    "symbol": f"S{number:03d}",
                    "date": days,
                    "series": "EQ",
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close,
                    "volume": 1000.0,
                    "market_cap": 1e10,
                }
            )
        )
    path = tmp_path / "indicators.parquet"
    pq.write_table(
        pa.Table.from_pandas(pd.concat(frames, ignore_index=True), preserve_index=False), path
    )
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "none.parquet")
    monkeypatch.setattr(settings, "HISTORY_DIR", tmp_path / "history")
    monkeypatch.setattr(settings, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(settings, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr("src.history.runs.code_version", lambda: "abc1234")
    monkeypatch.setattr(cli, "load_action_dates", lambda: None)  # no database in tests
    condition = parse_condition(
        {
            "type": "compare",
            "op": ">",
            "left": {"type": "indicator", "name": "ema", "params": {"length": 12}},
            "right": {"type": "indicator", "name": "sma", "params": {"length": 26}},
        }
    )
    result = compute_history(condition, days=10)
    save_history(result)
    return condition, result, days


def test_the_command_prints_the_comparison_and_writes_a_report(
    history, tmp_path: Path, capsys
) -> None:
    condition, result, days = history
    chartink = tmp_path / "chartink"
    chartink.mkdir()
    day = days[-1]
    ours_today = sorted(result.matches.loc[result.matches["date"] == day, "symbol"])
    assert ours_today, "the fixture needs a match on the last day"
    _write_chartink(chartink, day, [*ours_today[1:], "GHOST"])
    code = cli.main(["compare", condition_id(condition), str(chartink), "--report"])
    out = capsys.readouterr().out
    assert code == 0
    assert day.isoformat() in out
    report = pd.read_csv(settings.REPORTS_DIR / f"chartink_{condition_id(condition)}.csv")
    assert set(report["side"]) >= {"only_ours", "unknown"}
    assert ours_today[0] in set(report["symbol"])
    assert "GHOST" in set(report["symbol"])


def test_the_command_exits_2_on_a_bad_export_or_unknown_history(
    history, tmp_path: Path, capsys
) -> None:
    condition, _, _ = history
    bad = tmp_path / "bad"
    bad.mkdir()
    pd.DataFrame({"Ticker": ["AAA"]}).to_csv(bad / "2026-12-14.csv", index=False)
    assert cli.main(["compare", condition_id(condition), str(bad)]) == 2
    assert "Ticker" in capsys.readouterr().err
    assert cli.main(["compare", "deadbeefdeadbeef", str(bad)]) == 2


def test_a_blank_date_cell_is_an_error_not_a_crash(tmp_path: Path) -> None:
    path = tmp_path / "all.csv"
    path.write_text("date,Symbol\n2026-12-05,AAA\n,BBB\n")
    with pytest.raises(ValueError, match=r"all\.csv.*YYYY-MM-DD"):
        read_chartink(path)


def test_a_day_first_date_is_refused_not_read_as_another_day(tmp_path: Path) -> None:
    path = tmp_path / "all.csv"
    path.write_text("date,Symbol\n05-12-2026,AAA\n")  # 5 December, which pandas reads as 12 May
    with pytest.raises(ValueError, match="05-12-2026"):
        read_chartink(path)


def test_iso_dates_with_a_time_part_are_still_read(tmp_path: Path) -> None:
    path = tmp_path / "all.csv"
    path.write_text("date,Symbol\n2026-12-05 00:00:00,AAA\n")
    assert read_chartink(path).dates == [date(2026, 12, 5)]
