"""The backtest command line: run, list, show (P5, task 6)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from config import settings
from src.backtest import cli, results
from src.backtest.dividends import Dividends
from src.strategies import costs as costs_module
from tests.test_backtest_candidates import SIGNAL_ON_10, SPIKE, stock, strategy, write_prices

EMPTY = Dividends(rows=pd.DataFrame(columns=["symbol", "ex_date", "amount"]), unparsed=2, ignored=5)


@pytest.fixture(autouse=True)
def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(results, "code_version", lambda: "abc1234")
    monkeypatch.setattr(results, "load_dividends", lambda: EMPTY)
    write_prices([stock("AAA", SPIKE), stock("BBB", SPIKE, series="SM")])
    library = tmp_path / "library"
    library.mkdir()
    (library / "test_strategy.json").write_text(strategy(SIGNAL_ON_10).to_json())
    monkeypatch.setattr(settings, "STRATEGY_LIBRARY_DIR", library)
    return library


def run_cli(*argv: str) -> int:
    return cli.main(list(argv))


def only_run():
    runs = results.list_runs()
    assert len(runs) == 1
    return runs[0]


def test_run_list_show_round_trip(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli("run", "test_strategy", "--capital", "100000") == 0
    out = capsys.readouterr().out
    run = only_run()
    assert run.run_id in out
    assert run.strategy_id == "test_strategy"
    assert run.dividends_unparsed == 2
    assert run_cli("list") == 0
    listed = capsys.readouterr().out
    assert run.run_id in listed and "Test strategy" in listed
    assert run_cli("show", run.run_id) == 0
    shown = capsys.readouterr().out
    assert "survivorship" in shown.lower()
    assert "total return" in shown
    assert "dividends" in shown


def test_a_strategy_file_path_works_and_names_the_run_after_the_file(tmp_path: Path) -> None:
    path = tmp_path / "mine.json"
    path.write_text(strategy(SIGNAL_ON_10).to_json())
    assert run_cli("run", str(path)) == 0
    assert only_run().strategy_id == "mine"


def test_the_options_are_recorded_in_the_run(tmp_path: Path) -> None:
    code = run_cli(
        "run", "test_strategy", "--series", "EQ,sm", "--stcg", "--capital", "250000",
        "--start", "2024-01-02", "--end", "2024-02-15",
    )  # fmt: skip
    assert code == 0
    params = only_run().params
    assert params == {
        "start": "2024-01-02",
        "end": "2024-02-15",
        "capital": 250000.0,
        "series": ["EQ", "SM"],
        "include_stcg": True,
        "include_dividends": True,
    }


def test_the_series_option_limits_the_stocks() -> None:
    assert run_cli("run", "test_strategy", "--series", "SM") == 0
    run = only_run()
    assert run.summary["trades"] == 1  # only BBB (series SM)


@pytest.mark.parametrize(
    "argv",
    [
        ("run", "no_such_strategy"),
        ("run", "test_strategy", "--series", "XX"),
        ("run", "test_strategy", "--start", "not-a-date"),
        ("run", "test_strategy", "--start", "2024-03-01", "--end", "2024-01-01"),
        ("run", "test_strategy", "--capital", "-5"),
        ("show", "000000000000"),
    ],
)
def test_a_bad_request_is_exit_code_2_with_a_message(
    argv: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(*argv) == 2
    assert capsys.readouterr().err.startswith("error:")
    assert results.list_runs() == []  # nothing was saved


def test_without_a_price_file_it_says_what_to_run(capsys: pytest.CaptureFixture[str]) -> None:
    settings.BACKTEST_PRICES_PATH.unlink()
    assert run_cli("run", "test_strategy") == 2
    assert "--backtest-prices" in capsys.readouterr().err


def test_a_missing_costs_file_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(costs_module, "COSTS_CONFIG_PATH", tmp_path / "missing.json")
    costs_module.load_cost_rates.cache_clear()
    try:
        assert run_cli("run", "test_strategy") == 2
    finally:
        costs_module.load_cost_rates.cache_clear()
    assert "cost rates" in capsys.readouterr().err


def test_a_condition_that_matches_too_often_is_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(settings, "BACKTEST_MAX_SIGNALS", 1)
    always = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": 0},
    }
    path = tmp_path / "always.json"
    path.write_text(strategy(always).to_json())
    assert run_cli("run", str(path)) == 2
    assert "matches too often" in capsys.readouterr().err


def test_list_with_no_runs_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli("list") == 0
    assert "No saved backtests" in capsys.readouterr().out


def test_the_readme_lists_the_command_and_its_options(capsys: pytest.CaptureFixture[str]) -> None:
    readme = (settings.PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["run", "--help"])
    help_text = capsys.readouterr().out
    assert "python -m src.backtest.cli run" in readme
    for word in ("list", "show"):
        assert f"python -m src.backtest.cli {word}" in readme
    for flag in ("--start", "--end", "--capital", "--series", "--stcg", "--no-dividends"):
        assert flag in help_text
        assert flag in readme


def test_no_dividends_flag_disables_dividend_crediting(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    def fail_if_called():
        nonlocal called
        called = True
        raise AssertionError("load_dividends should not be called with --no-dividends")

    monkeypatch.setattr("src.backtest.results.load_dividends", fail_if_called)
    assert run_cli("run", "test_strategy", "--no-dividends") == 0
    assert not called
    run = only_run()
    assert run.params["include_dividends"] is False
    assert run.summary["dividends"] == 0.0


def test_the_saved_run_json_is_valid_json_with_the_flag() -> None:
    assert run_cli("run", "test_strategy") == 0
    run = only_run()
    path = settings.BACKTESTS_DIR / run.run_id / "run.json"
    assert json.loads(path.read_text())["survivorship_biased"] is True
