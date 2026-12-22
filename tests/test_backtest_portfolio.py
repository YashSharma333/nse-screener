"""Stage B of a backtest: sizing, limits, cash, costs, dividends, equity (P5, task 5)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.backtest.portfolio import Portfolio, allocate, equity_curve
from src.strategies.costs import calculate_round_trip_costs
from src.strategies.spec import PositionSizingSpec

D = list(pd.bdate_range("2024-01-01", periods=40).date)

ZERO_RATES = {
    "exchange_turnover_rate": 0.0,
    "sebi_turnover_rate": 0.0,
    "stt_buy_rate": 0.0,
    "stt_sell_rate": 0.0,
    "stamp_duty_rate": 0.0,
    "gst_rate": 0.0,
    "stcg_tax_rate": 0.2,
    "dp_charge_per_scrip_day": 0.0,
    "default_brokerage_per_order": 0.0,
    "default_slippage_bps": 0.0,
}
NO_DIVIDENDS = pd.DataFrame(columns=["symbol", "ex_date", "amount"])


def candidate(
    symbol: str,
    entry: int,
    exit_: int,
    *,
    entry_price: float = 100.0,
    stop: float = 95.0,
    exit_price: float = 110.0,
    reason: str = "target",
    turnover: float = 1e6,
) -> dict:
    return {
        "symbol": symbol,
        "series": "EQ",
        "signal_date": D[entry - 1],
        "entry_date": D[entry],
        "entry_price": entry_price,
        "initial_stop": stop,
        "target": np.nan,
        "exit_date": D[exit_],
        "exit_price": exit_price,
        "exit_reason": reason,
        "r_multiple": round((exit_price - entry_price) / (entry_price - stop), 2),
        "signal_turnover": turnover,
    }


def frame(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


def sizing(**over) -> PositionSizingSpec:
    return PositionSizingSpec(**{"risk_percent": 1.0, "max_positions": 5, **over})


def run(candidates, *, rates=None, dividends=NO_DIVIDENDS, capital=100000.0, **sizing_over):
    return allocate(
        candidates,
        sizing=sizing(**sizing_over),
        rates=rates or ZERO_RATES,
        dividends=dividends,
        capital=capital,
    )


def test_one_position_per_symbol() -> None:
    result = run(frame(candidate("AAA", 2, 8), candidate("AAA", 3, 9)))
    assert isinstance(result, Portfolio)
    assert len(result.trades) == 1
    assert result.skipped["already_open"] == 1


def test_a_stock_may_re_enter_on_the_day_it_exits_at_the_open_but_not_after_an_intraday_exit() -> (
    None
):
    at_open = run(frame(candidate("AAA", 2, 8, reason="time"), candidate("AAA", 8, 12)))
    assert len(at_open.trades) == 2
    intraday = run(frame(candidate("AAA", 2, 8, reason="stop"), candidate("AAA", 8, 12)))
    assert len(intraday.trades) == 1
    assert intraday.skipped["already_open"] == 1
    next_day = run(frame(candidate("AAA", 2, 8, reason="stop"), candidate("AAA", 9, 12)))
    assert len(next_day.trades) == 2


def test_slots_go_in_turnover_order_then_symbol_and_the_same_on_a_second_call() -> None:
    rows = frame(
        candidate("CCC", 3, 9, turnover=5.0),
        candidate("AAA", 3, 9, turnover=5.0),
        candidate("BBB", 3, 9, turnover=50.0),
    )
    first = run(rows, max_positions=2)
    second = run(rows, max_positions=2)
    assert list(first.trades["symbol"]) == ["BBB", "AAA"]  # most liquid, then A before C
    assert first.skipped["slots_full"] == 1
    pd.testing.assert_frame_equal(first.trades, second.trades)


def test_a_slot_frees_at_the_open_after_an_open_exit_but_not_after_an_intraday_one() -> None:
    open_exit = run(
        frame(candidate("AAA", 2, 8, reason="time"), candidate("BBB", 8, 12)), max_positions=1
    )
    assert len(open_exit.trades) == 2
    intraday = run(
        frame(candidate("AAA", 2, 8, reason="target"), candidate("BBB", 8, 12)), max_positions=1
    )
    assert len(intraday.trades) == 1
    assert intraday.skipped["slots_full"] == 1


def test_the_heat_limit_skips_a_trade_with_a_reason() -> None:
    rows = frame(candidate("AAA", 3, 9, turnover=2.0), candidate("BBB", 3, 9, turnover=1.0))
    # each trade risks 200 shares x 5 = 1,000 = 1% of 100,000; two would be 2%
    result = run(rows, max_portfolio_heat_percent=1.5)
    assert list(result.trades["symbol"]) == ["AAA"]
    assert result.skipped["heat_limit"] == 1


def test_shares_are_sized_on_the_slipped_fill_price() -> None:
    rates = {**ZERO_RATES, "default_slippage_bps": 100.0}  # 1%: a buy at 100 fills at 101
    result = run(frame(candidate("AAA", 3, 9)), rates=rates)
    # risk 1,000 / (101 - 95) = 166 shares (fixed amount and the 25% cap allow more)
    assert result.trades.iloc[0]["shares"] == 166


def test_shares_are_capped_by_the_cash_left_and_a_missing_cash_is_a_reason() -> None:
    rows = frame(*[candidate(f"S{i}", 3, 9, turnover=100.0 - i) for i in range(5)])
    # risk 5% would size 1,000 shares; the 25% cap makes 250 each: four use all the cash
    result = run(rows, risk_percent=5.0, max_positions=20, max_portfolio_heat_percent=20.0)
    assert list(result.trades["shares"]) == [250, 250, 250, 250]
    assert result.skipped["no_cash"] == 1


def test_a_trade_too_small_for_one_share_is_a_zero_shares_skip() -> None:
    result = run(frame(candidate("AAA", 3, 9, entry_price=5000.0, stop=4500.0)), capital=1000.0)
    assert result.trades.empty
    assert result.skipped["zero_shares"] == 1


def test_costs_come_from_the_rates_passed_in() -> None:
    cheap = {**ZERO_RATES, "default_slippage_bps": 10.0, "default_brokerage_per_order": 20.0}
    dear = {**cheap, "default_slippage_bps": 30.0}
    a = run(frame(candidate("AAA", 3, 9)), rates=cheap).trades.iloc[0]
    b = run(frame(candidate("AAA", 3, 9)), rates=dear).trades.iloc[0]
    assert b["net_pnl"] < a["net_pnl"]
    expected = calculate_round_trip_costs(
        100.0,
        110.0,
        int(a["shares"]),
        slippage_bps=10.0,
        brokerage_per_order=20.0,
        rates=cheap,
    )
    assert a["net_pnl"] == pytest.approx(expected["net_profit"])
    assert a["costs"] == pytest.approx(expected["total_friction"])
    assert a["gross_pnl"] == pytest.approx(expected["gross_profit"])
    assert 0 < a["entry_costs"] < a["costs"]


@pytest.mark.parametrize(
    ("entry", "ex", "exit_", "credited"),
    [
        (2, 5, 8, True),  # held across the ex-date
        (5, 5, 8, False),  # bought on the ex-date: no dividend
        (2, 5, 5, True),  # sold on the ex-date: still entitled
        (2, 9, 8, False),  # sold before the ex-date
    ],
)
def test_a_dividend_is_credited_only_when_held_over_the_ex_date(entry, ex, exit_, credited) -> None:
    dividends = pd.DataFrame({"symbol": ["AAA"], "ex_date": [D[ex]], "amount": [3.0]})
    result = run(frame(candidate("AAA", entry, exit_)), dividends=dividends)
    trade = result.trades.iloc[0]
    expected = trade["shares"] * 3.0 if credited else 0.0
    assert trade["dividends"] == pytest.approx(expected)
    assert result.dividends_total == pytest.approx(expected)
    assert trade["net_pnl"] == pytest.approx(trade["gross_pnl"] - trade["costs"] + expected)


def test_the_trade_columns_are_the_ones_the_summary_reads() -> None:
    cols = list(run(frame(candidate("AAA", 3, 9))).trades.columns)
    assert cols == [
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
    ]


def test_no_candidates_gives_no_trades_and_all_the_skip_keys() -> None:
    result = run(frame().reindex(columns=list(candidate("A", 3, 9))))
    assert result.trades.empty
    assert result.skipped == {
        "already_open": 0,
        "slots_full": 0,
        "heat_limit": 0,
        "no_cash": 0,
        "zero_shares": 0,
    }


# ---- the equity curve -----------------------------------------------------------------------


def closes_for(symbol: str, prices: dict[int, float]) -> pd.DataFrame:
    return pd.DataFrame(
        {"symbol": symbol, "date": [D[i] for i in prices], "close": list(prices.values())}
    )


def test_equity_is_capital_plus_realised_and_marked_open_profit_each_day() -> None:
    result = run(frame(candidate("AAA", 3, 6, exit_price=110.0)))
    shares = int(result.trades.iloc[0]["shares"])
    closes = closes_for("AAA", {3: 102.0, 4: 104.0, 5: 106.0, 6: 110.0, 7: 111.0})
    curve = equity_curve(result.trades, closes, NO_DIVIDENDS, capital=100000.0, dates=D[:10])
    assert list(curve.columns) == ["date", "equity", "cash", "open_positions"]
    by_day = curve.set_index("date")
    assert by_day.loc[D[2], "equity"] == 100000.0  # before the entry
    assert by_day.loc[D[3], "equity"] == pytest.approx(100000.0 + shares * 2.0)
    assert by_day.loc[D[5], "equity"] == pytest.approx(100000.0 + shares * 6.0)
    assert by_day.loc[D[6], "open_positions"] == 0  # closed at this day's close
    assert by_day.loc[D[6], "equity"] == pytest.approx(100000.0 + shares * 10.0)
    assert by_day.loc[D[9], "equity"] == pytest.approx(100000.0 + shares * 10.0)
    assert by_day.loc[D[4], "open_positions"] == 1


def test_cash_is_equity_minus_the_marked_open_positions() -> None:
    result = run(frame(candidate("AAA", 3, 6)))
    shares = int(result.trades.iloc[0]["shares"])
    closes = closes_for("AAA", {3: 102.0, 4: 104.0, 5: 106.0, 6: 110.0})
    by_day = equity_curve(
        result.trades, closes, NO_DIVIDENDS, capital=100000.0, dates=D[:8]
    ).set_index("date")
    assert by_day.loc[D[4], "cash"] == pytest.approx(100000.0 - shares * 100.0)
    assert by_day.loc[D[7], "cash"] == pytest.approx(by_day.loc[D[7], "equity"])


def test_the_last_equity_is_capital_plus_every_trades_net_profit() -> None:
    rates = {**ZERO_RATES, "default_slippage_bps": 10.0, "default_brokerage_per_order": 20.0}
    dividends = pd.DataFrame({"symbol": ["AAA"], "ex_date": [D[4]], "amount": [2.0]})
    result = run(
        frame(candidate("AAA", 3, 8, exit_price=108.0), candidate("BBB", 5, 9, exit_price=96.0)),
        rates=rates,
        dividends=dividends,
    )
    closes = pd.concat(
        [
            closes_for("AAA", {i: 100.0 + i for i in range(3, 9)}),
            closes_for("BBB", {i: 100.0 - i / 5 for i in range(5, 10)}),
        ]
    )
    curve = equity_curve(result.trades, closes, dividends, capital=100000.0, dates=D[:12])
    assert curve["equity"].iloc[-1] == pytest.approx(100000.0 + result.trades["net_pnl"].sum())


def test_a_dividend_lifts_equity_from_its_ex_date_not_from_the_exit() -> None:
    dividends = pd.DataFrame({"symbol": ["AAA"], "ex_date": [D[5]], "amount": [3.0]})
    result = run(frame(candidate("AAA", 3, 8, exit_price=100.0)), dividends=dividends)
    shares = int(result.trades.iloc[0]["shares"])
    closes = closes_for("AAA", dict.fromkeys(range(3, 9), 100.0))
    by_day = equity_curve(
        result.trades, closes, dividends, capital=100000.0, dates=D[:10]
    ).set_index("date")
    assert by_day.loc[D[4], "equity"] == pytest.approx(100000.0)
    assert by_day.loc[D[5], "equity"] == pytest.approx(100000.0 + shares * 3.0)


def test_a_day_without_a_close_carries_the_last_close_forward() -> None:
    result = run(frame(candidate("AAA", 3, 7, exit_price=104.0)))
    shares = int(result.trades.iloc[0]["shares"])
    closes = closes_for("AAA", {3: 101.0, 4: 102.0, 6: 103.0})  # no row for day 5
    by_day = equity_curve(
        result.trades, closes, NO_DIVIDENDS, capital=100000.0, dates=D[:9]
    ).set_index("date")
    assert by_day.loc[D[5], "equity"] == pytest.approx(100000.0 + shares * 2.0)


def test_no_trades_gives_a_flat_curve() -> None:
    result = run(frame().reindex(columns=list(candidate("A", 3, 9))))
    curve = equity_curve(
        result.trades,
        pd.DataFrame(columns=["symbol", "date", "close"]),
        NO_DIVIDENDS,
        capital=5.0e5,
        dates=D[:5],
    )
    assert list(curve["equity"]) == [5.0e5] * 5
    assert list(curve["open_positions"]) == [0] * 5
    assert isinstance(curve["date"].iloc[0], date)


def test_partial_exit_charges_separate_dp_and_splits_pnl_and_equity() -> None:
    row = candidate("AAA", 2, 8, entry_price=100.0, stop=95.0, exit_price=110.0, reason="target")
    row["partial_exit_date"] = D[5]
    row["partial_exit_price"] = 105.0
    row["partial_exit_reason"] = "partial_target"
    rates = {
        **ZERO_RATES,
        "dp_charge_per_scrip_day": 15.93,
        "default_brokerage_per_order": 0.0,
    }
    result = allocate(
        frame(row),
        sizing=sizing(risk_percent=1.0, max_positions=5),
        rates=rates,
        dividends=NO_DIVIDENDS,
        capital=100000.0,
        partial_exit_fraction=0.5,
    )
    trade = result.trades.iloc[0]
    assert int(trade["shares"]) == 200
    assert int(trade["partial_shares"]) == 100
    # Two distinct sell days -> 2x DP charge (31.86)
    assert trade["costs"] == pytest.approx(31.86)
    assert trade["partial_pnl"] == pytest.approx(500.0 - 15.93)
    assert trade["remaining_pnl"] == pytest.approx(1000.0 - 15.93)
    assert trade["net_pnl"] == pytest.approx(1500.0 - 31.86)
    assert trade["r_multiple"] == pytest.approx(1.5)  # 0.5*1R + 0.5*2R

    closes = closes_for("AAA", {2: 100.0, 3: 102.0, 4: 103.0, 5: 105.0, 6: 107.0, 7: 109.0})
    curve = equity_curve(result.trades, closes, NO_DIVIDENDS, capital=100000.0, dates=D[:10])
    assert curve["equity"].iloc[-1] == pytest.approx(100000.0 + trade["net_pnl"])


def test_partial_exit_same_day_charges_dp_once() -> None:
    row = candidate("AAA", 2, 5, entry_price=100.0, stop=95.0, exit_price=110.0, reason="target")
    row["partial_exit_date"] = D[5]
    row["partial_exit_price"] = 105.0
    row["partial_exit_reason"] = "partial_target"
    rates = {**ZERO_RATES, "dp_charge_per_scrip_day": 15.93}
    result = allocate(
        frame(row),
        sizing=sizing(risk_percent=1.0, max_positions=5),
        rates=rates,
        dividends=NO_DIVIDENDS,
        capital=100000.0,
        partial_exit_fraction=0.5,
    )
    trade = result.trades.iloc[0]
    assert trade["costs"] == pytest.approx(15.93)
