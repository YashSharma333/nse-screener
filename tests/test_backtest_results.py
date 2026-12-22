"""Run records, saved result files and the summary of a backtest (P5, task 6)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from config import settings
from src.backtest import results
from src.backtest.dividends import Dividends
from src.backtest.results import (
    BacktestRun,
    list_runs,
    read_run,
    run_backtest,
    summarize,
    write_run,
)
from src.strategies import costs as costs_module
from tests.test_backtest_candidates import (
    DAYS,
    SIGNAL_ON_10,
    SPIKE,
    stock,
    strategy,
    write_prices,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
EMPTY = Dividends(rows=pd.DataFrame(columns=["symbol", "ex_date", "amount"]), unparsed=0, ignored=0)


@pytest.fixture(autouse=True)
def _prices(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(results, "code_version", lambda: "abc1234")
    # three stocks with one spike each: a few trades under the test strategy
    write_prices(
        [
            stock("AAA", SPIKE),
            stock("BBB", [100.0] * 12 + [110.0] + [100.0] * 47),
            stock("CCC", [100.0] * 14 + [110.0] + [100.0] * 45),
        ]
    )


def go(spec=None, **over):
    kwargs = {"strategy_id": "test_strategy", "dividends": EMPTY, "now": NOW, "capital": 100000.0}
    kwargs.update(over)
    return run_backtest(spec or strategy(SIGNAL_ON_10), **kwargs)


def test_a_run_gives_trades_an_equity_curve_and_a_record() -> None:
    output = go()
    run = output.run
    assert isinstance(run, BacktestRun)
    assert len(output.portfolio.trades) == 3
    assert len(output.equity) == len(DAYS)
    assert run.strategy_name == "Test strategy"
    assert run.signals == 3
    assert run.summary["trades"] == 3
    assert run.params["capital"] == 100000.0
    assert run.params["start"] == DAYS[0].isoformat()  # fewer than 253 days: from the first day
    assert run.params["end"] == DAYS[-1].isoformat()
    assert run.data_date == DAYS[-1].isoformat()
    assert run.code_version == "abc1234"


def test_the_survivorship_flag_is_always_true() -> None:
    assert go().run.survivorship_biased is True


def test_the_record_keeps_the_skips_of_both_stages_and_the_dividend_counts() -> None:
    run = go(dividends=Dividends(rows=EMPTY.rows, unparsed=7, ignored=11)).run
    assert run.dividends_unparsed == 7
    assert run.dividends_ignored == 11
    assert {"no_fill", "bad_stop", "already_open", "slots_full", "heat_limit"} <= set(run.skipped)


def test_the_default_start_is_the_253rd_trading_day_when_there_are_that_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "BACKTEST_WARMUP_BARS", 5)
    assert go().run.params["start"] == DAYS[5].isoformat()


def test_the_run_id_changes_with_the_strategy_the_rates_the_period_and_the_data() -> None:
    base = go().run.run_id
    assert go().run.run_id == base  # the same inputs, the same id
    other_stop = go(strategy(SIGNAL_ON_10, stop_loss_value=6.0)).run.run_id
    spec = strategy(SIGNAL_ON_10)
    cheap = spec.model_copy(update={"costs": spec.costs.model_copy(update={"slippage_bps": 50.0})})
    other_rates = go(cheap).run.run_id
    other_period = go(start=DAYS[3]).run.run_id
    write_prices([stock("AAA", SPIKE), stock("BBB", [100.0] * 12 + [110.0] + [100.0] * 47)])
    other_data = go().run.run_id
    assert len({base, other_stop, other_rates, other_period, other_data}) == 5


def test_the_record_holds_the_cost_rates_actually_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = strategy(SIGNAL_ON_10)
    override = spec.model_copy(
        update={"costs": spec.costs.model_copy(update={"slippage_bps": 25.0})}
    )
    assert go(override).run.cost_rates["default_slippage_bps"] == 25.0
    default = go()
    assert default.run.cost_rates["default_slippage_bps"] == 10.0  # config/costs.json
    # spec_hash covers the strategy file only: a changed costs.json must change the run id, not it
    rates = json.loads(costs_module.COSTS_CONFIG_PATH.read_text())
    rates["rates"]["default_slippage_bps"] = 40.0
    changed = tmp_path / "costs.json"
    changed.write_text(json.dumps(rates))
    monkeypatch.setattr(costs_module, "COSTS_CONFIG_PATH", changed)
    costs_module.load_cost_rates.cache_clear()
    try:
        again = go()
    finally:
        costs_module.load_cost_rates.cache_clear()
    assert again.run.spec_hash == default.run.spec_hash
    assert again.run.run_id != default.run.run_id
    assert again.run.cost_rates["default_slippage_bps"] == 40.0


def test_a_missing_costs_file_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(costs_module, "COSTS_CONFIG_PATH", tmp_path / "missing.json")
    costs_module.load_cost_rates.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="cost rates"):
            go()
    finally:
        costs_module.load_cost_rates.cache_clear()


def test_running_twice_writes_identical_files(tmp_path: Path) -> None:
    first = write_run(go(), tmp_path / "a")
    second = write_run(go(), tmp_path / "b")
    for name in ("trades.parquet", "equity.parquet"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    one = json.loads((first / "run.json").read_text())
    two = json.loads((second / "run.json").read_text())
    for timing in ("started_at", "seconds"):
        one.pop(timing)
        two.pop(timing)
    assert one == two


def test_write_read_and_list_round_trip(tmp_path: Path) -> None:
    output = go()
    folder = write_run(output, tmp_path)
    assert folder == tmp_path / output.run.run_id
    assert sorted(p.name for p in folder.iterdir()) == [
        "equity.parquet",
        "run.json",
        "trades.parquet",
    ]
    assert read_run(output.run.run_id, tmp_path) == output.run
    later = go(start=DAYS[2], now=datetime(2026, 12, 18, tzinfo=UTC))
    write_run(later, tmp_path)
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "run.json").write_text("{not json")
    assert [r.run_id for r in list_runs(tmp_path)] == [later.run.run_id, output.run.run_id]
    with pytest.raises(FileNotFoundError):
        read_run("0" * 12, tmp_path)


def test_writing_a_run_again_replaces_its_folder(tmp_path: Path) -> None:
    output = go()
    write_run(output, tmp_path)
    (tmp_path / output.run.run_id / "stale.txt").write_text("x")
    write_run(output, tmp_path)
    assert not (tmp_path / output.run.run_id / "stale.txt").exists()


def test_the_default_folder_is_the_settings_one() -> None:
    folder = write_run(go())
    assert folder.parent == settings.BACKTESTS_DIR


def test_dividends_make_total_return_differ_from_price_return() -> None:
    held = pd.DataFrame({"symbol": ["AAA"], "ex_date": [DAYS[12]], "amount": [2.0]})
    paid = Dividends(rows=held, unparsed=0, ignored=0)
    plain = go().run.summary
    with_dividends = go(dividends=paid).run.summary
    assert plain["dividends"] == 0
    assert with_dividends["dividends"] > 0
    assert with_dividends["total_return_pct"] > plain["total_return_pct"]
    assert with_dividends["price_return_pct"] == pytest.approx(plain["price_return_pct"], abs=0.01)


def test_summary_numbers_on_a_known_trade_list() -> None:
    trades = pd.DataFrame(
        {
            "net_pnl": [300.0, -100.0, 200.0],
            "gross_pnl": [330.0, -70.0, 230.0],
            "costs": [30.0, 30.0, 30.0],
            "dividends": [10.0, 0.0, 0.0],
            "r_multiple": [2.0, -1.0, 1.0],
            "days_held": [5, 3, 4],
        }
    )
    equity = pd.DataFrame(
        {
            "date": [date(2024, 1, d) for d in (1, 2, 3, 4, 5)],
            "equity": [10000.0, 10500.0, 9975.0, 10200.0, 10400.0],
        }
    )
    summary = summarize(trades, equity, 10000.0)
    overall = summary.pop("overall_metrics")
    averages = summary.pop("performance_averages")
    assert len(overall) == 12
    assert len(averages) == 15
    assert summary == {
        "trades": 3,
        "wins": 2,
        "win_rate": pytest.approx(66.67),
        "gross_pnl": 490.0,
        "costs": 90.0,
        "dividends": 10.0,
        "net_pnl": 400.0,
        "price_return_pct": pytest.approx(3.9),  # (400 - 10) / 10,000
        "total_return_pct": pytest.approx(4.0),  # (10,400 - 10,000) / 10,000
        "max_drawdown_pct": pytest.approx(5.0),  # 10,500 -> 9,975
        "avg_r": pytest.approx(0.67),
        "avg_days_held": pytest.approx(4.0),
        "final_equity": 10400.0,
    }


def test_all_27_metrics_on_known_trades() -> None:
    trades = pd.DataFrame(
        {
            "entry_price": [100.0, 100.0, 200.0, 100.0],
            "initial_stop": [95.0, 95.0, 190.0, 90.0],
            "shares": [20, 20, 10, 10],
            "net_pnl": [300.0, 200.0, -100.0, -50.0],
            "gross_pnl": [320.0, 220.0, -80.0, -30.0],
            "costs": [20.0, 20.0, 20.0, 20.0],
            "dividends": [0.0, 0.0, 0.0, 0.0],
            "r_multiple": [3.0, 2.0, -1.0, -0.5],
            "days_held": [6, 4, 3, 5],
        }
    )
    equity = pd.DataFrame(
        {
            "date": [date(2024, 1, d) for d in (1, 2, 3, 4, 5)],
            "equity": [10000.0, 10300.0, 10500.0, 10400.0, 10350.0],
        }
    )
    summary = summarize(trades, equity, 10000.0)
    assert summary["overall_metrics"] == {
        "total_trades": 4,
        "winning_trades": 2,
        "losing_trades": 2,
        "win_rate_pct": 50.0,
        "total_net_pnl": 350.0,
        "total_return_on_capital_pct": 3.5,
        "expectancy_per_trade": 87.5,
        "max_winning_streak": 2,
        "max_losing_streak": 2,
        "peak_pnl": 500.0,
        "max_drawdown_rs": 150.0,
        "max_drawdown_pct": pytest.approx(1.43),
    }
    assert summary["performance_averages"] == {
        "avg_winner_pct": 12.5,
        "avg_winner_rs": 250.0,
        "avg_loser_pct": -5.0,
        "avg_loser_rs": -75.0,
        "payoff_ratio": pytest.approx(3.33),
        "avg_realized_rr_winners": 2.5,
        "avg_holding_days_all": 4.5,
        "avg_holding_days_winners": 5.0,
        "avg_holding_days_losers": 4.0,
        "profit_factor": pytest.approx(3.33),
        "avg_initial_risk_rs": 100.0,
        "avg_initial_risk_pct": 6.25,
        "expectancy_r": pytest.approx(0.88),
        "avg_realized_r_winners": 2.5,
        "avg_realized_r_losers": -0.75,
    }


def test_the_summary_of_a_run_with_no_trades_is_zeros() -> None:
    equity = pd.DataFrame({"date": [DAYS[0], DAYS[1]], "equity": [5000.0, 5000.0]})
    summary = summarize(pd.DataFrame(columns=["net_pnl"]), equity, 5000.0)
    assert summary["trades"] == 0
    assert summary["win_rate"] == 0.0
    assert summary["total_return_pct"] == 0.0
    assert summary["max_drawdown_pct"] == 0.0
    assert summary["final_equity"] == 5000.0
    assert len(summary["overall_metrics"]) == 12
    assert len(summary["performance_averages"]) == 15
    assert summary["overall_metrics"]["total_trades"] == 0
    assert summary["performance_averages"]["profit_factor"] is None
    assert summary["performance_averages"]["payoff_ratio"] is None


def test_a_missing_price_file_says_what_to_run() -> None:
    settings.BACKTEST_PRICES_PATH.unlink()
    with pytest.raises(FileNotFoundError, match="--backtest-prices"):
        go()


def test_an_unreadable_dividend_table_is_an_error_that_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.exc import OperationalError

    def broken():
        raise OperationalError("select", {}, Exception("no server"))

    monkeypatch.setattr(results, "load_dividends", broken)
    with pytest.raises(RuntimeError, match="dividends"):
        run_backtest(strategy(SIGNAL_ON_10), strategy_id="x", now=NOW)
