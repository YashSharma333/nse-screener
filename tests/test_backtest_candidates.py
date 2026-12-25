"""Candidate trades streamed from the backtest price file (P5, task 4)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.backtest.candidates import ATR_PART, Candidates, find_candidates
from src.backtest.prices import BacktestPricesMissingError
from src.backtest.simulate import Bars, Walk, walk_trade
from src.conditions import ConditionError, evaluate, evaluate_number, parse_condition
from src.strategies.spec import StrategySpec

DAYS = list(pd.bdate_range("2024-01-01", periods=60).date)


def compare(left: dict, op: str, right: dict) -> dict:
    return {"type": "compare", "op": op, "left": left, "right": right}


CLOSE = {"type": "field", "name": "close"}


def number(value: float) -> dict:
    return {"type": "number", "value": value}


def strategy(condition: dict, **exit_over) -> StrategySpec:
    exit_spec = {
        "stop_loss_type": "percentage",
        "stop_loss_value": 5.0,
        "target_type": "percentage",
        "target_value": 10.0,
        "max_holding_days": 5,
        **exit_over,
    }
    return StrategySpec.from_json(
        {
            "name": "Test strategy",
            "description": "for tests",
            "entry": {"condition": condition},
            "exit": exit_spec,
        }
    )


def write_prices(frames: list[pd.DataFrame], path: Path | None = None) -> None:
    table = pd.concat(frames, ignore_index=True)
    table = table.sort_values(["symbol", "date"]).reset_index(drop=True)
    pq.write_table(
        pa.Table.from_pandas(table, preserve_index=False),
        path or settings.BACKTEST_PRICES_PATH,
        row_group_size=200,
    )


def stock(symbol: str, closes: list[float], series: str = "EQ", volume: float = 1000.0):
    close = np.array(closes, dtype=float)
    n = len(close)
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": DAYS[:n],
            "series": series,
            "open": close,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": volume,
            "market_cap": 1e10,
        }
    )


SPIKE = [100.0] * 10 + [110.0] + [100.0] * 49  # one signal: close >= 110 on day 10
SIGNAL_ON_10 = compare(CLOSE, ">=", number(110))


def test_a_signal_becomes_a_candidate_with_the_walks_values() -> None:
    write_prices([stock("AAA", SPIKE)])
    found = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1])
    assert isinstance(found, Candidates)
    assert found.signals == 1
    assert found.skipped == {"no_fill": 0, "bad_stop": 0}
    row = found.rows.iloc[0]
    assert (row["symbol"], row["series"]) == ("AAA", "EQ")
    assert row["signal_date"] == DAYS[10]
    assert row["entry_date"] == DAYS[11]  # fill at the next open
    assert row["entry_price"] == 100.0
    assert (row["initial_stop"], row["target"]) == (95.0, 110.0)
    assert (row["exit_date"], row["exit_price"], row["exit_reason"]) == (DAYS[16], 100.0, "time")
    assert row["signal_turnover"] == 110.0 * 1000.0


def test_the_columns_are_the_ones_the_portfolio_stage_reads() -> None:
    write_prices([stock("AAA", SPIKE)])
    rows = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1]).rows
    assert list(rows.columns) == [
        "symbol",
        "series",
        "signal_date",
        "entry_date",
        "entry_price",
        "initial_stop",
        "target",
        "exit_date",
        "exit_price",
        "exit_reason",
        "r_multiple",
        "signal_turnover",
        "partial_exit_date",
        "partial_exit_price",
        "partial_exit_reason",
    ]


def test_a_signal_on_the_newest_day_is_counted_as_no_fill() -> None:
    closes = [100.0] * 59 + [110.0]  # the signal is on the last day of data
    write_prices([stock("AAA", closes)])
    found = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1])
    assert found.signals == 1
    assert found.rows.empty
    assert found.skipped["no_fill"] == 1


def test_candidates_are_sorted_by_entry_date_then_turnover_then_symbol() -> None:
    write_prices(
        [
            stock("ZZZ", SPIKE, volume=5000.0),
            stock("AAA", SPIKE, volume=1000.0),
            stock("BBB", SPIKE, volume=5000.0),
            stock("CCC", [100.0] * 9 + [110.0] + [100.0] * 50, volume=1.0),  # signal a day earlier
        ]
    )
    rows = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1]).rows
    assert list(rows["symbol"]) == ["CCC", "BBB", "ZZZ", "AAA"]


def test_the_series_filter_limits_the_stocks() -> None:
    write_prices([stock("AAA", SPIKE), stock("BBB", SPIKE, series="SM")])
    both = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1])
    only = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1], series=("SM",))
    assert set(both.rows["symbol"]) == {"AAA", "BBB"}
    assert list(only.rows["symbol"]) == ["BBB"]
    assert only.signals == 1


def test_signals_before_start_are_ignored_but_the_rows_before_it_are_used() -> None:
    write_prices([stock("AAA", SPIKE)])
    later = find_candidates(strategy(SIGNAL_ON_10), start=DAYS[11], end=DAYS[-1])
    assert later.signals == 0 and later.rows.empty
    # a look-back across the start still works: SMA 5 of close needs the 4 days before it
    sma = compare(CLOSE, ">", {"type": "indicator", "name": "sma", "params": {"length": 5}})
    write_prices([stock("AAA", [100.0] * 20 + [101.0, 103.0] + [100.0] * 38)])
    found = find_candidates(strategy(sma), start=DAYS[20], end=DAYS[-1])
    assert found.signals >= 1  # the average was built from rows before `start`


def test_data_after_end_is_not_used_a_position_still_open_exits_at_the_last_close() -> None:
    write_prices([stock("AAA", SPIKE)])
    found = find_candidates(
        strategy(SIGNAL_ON_10, max_holding_days=30), start=DAYS[0], end=DAYS[13]
    )
    row = found.rows.iloc[0]
    assert (row["exit_date"], row["exit_reason"]) == (DAYS[13], "end_of_data")


def test_an_exit_rule_ends_the_trade_at_the_next_open() -> None:
    closes = [100.0] * 10 + [110.0] + [100.0, 100.0, 99.0, 98.0] + [100.0] * 45
    write_prices([stock("AAA", closes)])
    spec = strategy(SIGNAL_ON_10, max_holding_days=30)
    rule = compare(CLOSE, "<", number(99.5))  # true at the close of day 13 (99.0)
    spec = spec.model_copy(
        update={"exit": spec.exit.model_copy(update={"exit_rules": [parse_condition(rule)]})}
    )
    row = find_candidates(spec, start=DAYS[0], end=DAYS[-1]).rows.iloc[0]
    assert (row["exit_date"], row["exit_reason"]) == (DAYS[14], "rule")
    assert row["exit_price"] == 98.0  # the open of day 14


def test_a_stock_whose_stop_cannot_be_placed_is_counted_as_bad_stop() -> None:
    spec = strategy(SIGNAL_ON_10, stop_loss_type="atr", stop_loss_value=2.0)
    write_prices([stock("AAA", SPIKE)])  # day 10 has fewer than 14 days of ATR: unknown
    found = find_candidates(spec, start=DAYS[0], end=DAYS[-1])
    assert found.rows.empty
    assert found.skipped["bad_stop"] == 1


def test_too_many_signals_stops_with_a_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BACKTEST_MAX_SIGNALS", 3)
    write_prices([stock("AAA", [100.0 + i for i in range(60)])])
    always = compare(CLOSE, ">", number(0))
    with pytest.raises(ValueError, match="matches too often"):
        find_candidates(strategy(always), start=DAYS[0], end=DAYS[-1])


def test_a_missing_price_file_says_what_to_run() -> None:
    with pytest.raises(BacktestPricesMissingError, match="--backtest-prices"):
        find_candidates(strategy(SIGNAL_ON_10), start=DAYS[0], end=DAYS[-1])


def test_an_rs_rating_entry_works_and_needs_the_file() -> None:
    write_prices([stock("AAA", SPIKE), stock("BBB", SPIKE)])
    rule = compare({"type": "field", "name": "rs_rating"}, ">=", number(90))
    with pytest.raises(ConditionError, match="RS Rating is not built yet"):
        find_candidates(strategy(rule), start=DAYS[0], end=DAYS[-1])
    ratings = pd.DataFrame(
        {
            "symbol": ["AAA", "BBB"],
            "date": pd.to_datetime([DAYS[10], DAYS[10]]),
            "rs_rating": np.array([95.0, 40.0], dtype="float32"),
        }
    )
    ratings.to_parquet(settings.RS_RATING_CACHE_PATH, index=False)
    found = find_candidates(strategy(rule), start=DAYS[0], end=DAYS[-1])
    assert list(found.rows["symbol"]) == ["AAA"]


def _random_stocks() -> list[pd.DataFrame]:
    rng = np.random.default_rng(11)
    frames = []
    for number_ in range(9):
        steps = rng.normal(0.1, 1.5, len(DAYS))
        frames.append(stock(f"S{number_:02d}", list(100.0 + np.cumsum(steps))))
    return frames


def test_the_batch_size_does_not_change_the_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    write_prices(_random_stocks())
    sma = compare(CLOSE, ">", {"type": "indicator", "name": "sma", "params": {"length": 10}})
    spec = strategy(sma)
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)  # a batch per row group
    small = find_candidates(spec, start=DAYS[0], end=DAYS[-1])
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 10_000_000)  # everything in one batch
    big = find_candidates(spec, start=DAYS[0], end=DAYS[-1])
    assert small.signals == big.signals > 0
    pd.testing.assert_frame_equal(small.rows, big.rows)


def test_the_candidates_equal_a_stock_by_stock_walk_of_the_signals() -> None:
    frames = _random_stocks()
    write_prices(frames)
    sma = compare(CLOSE, ">", {"type": "indicator", "name": "sma", "params": {"length": 10}})
    spec = strategy(sma)
    expected = []
    for frame in frames:
        flags = evaluate(parse_condition(sma), frame).to_numpy()
        atr = evaluate_number(ATR_PART, frame).to_numpy()
        bars = Bars(
            dates=frame["date"].to_numpy(),
            open=frame["open"].to_numpy(),
            high=frame["high"].to_numpy(),
            low=frame["low"].to_numpy(),
            close=frame["close"].to_numpy(),
            volume=frame["volume"].to_numpy(),
            atr=atr,
        )
        for index in np.flatnonzero(flags):
            walk = walk_trade(bars, int(index), spec.exit)
            if isinstance(walk, Walk):
                expected.append(
                    (frame["symbol"].iloc[0], DAYS[index], walk.exit_price, walk.reason)
                )
    found = find_candidates(spec, start=DAYS[0], end=DAYS[-1]).rows
    got = list(
        zip(
            found["symbol"],
            found["signal_date"],
            found["exit_price"],
            found["exit_reason"],
            strict=True,
        )
    )
    assert sorted(got) == sorted(expected)
    assert len(got) > 20


def test_the_scan_still_gives_the_same_rows() -> None:
    """The scan's per-batch inputs were moved into helpers: a scan must not change."""
    from src.conditions.scan import scan

    frames = _random_stocks()
    path = settings.INDICATORS_CACHE_PATH
    pq.write_table(
        pa.Table.from_pandas(pd.concat(frames, ignore_index=True), preserve_index=False),
        path,
        row_group_size=200,
    )
    sma = parse_condition(
        compare(CLOSE, ">", {"type": "indicator", "name": "sma", "params": {"length": 10}})
    )
    rows = scan(sma, on_day=DAYS[-1]).rows
    flags = pd.concat(frames, ignore_index=True)
    expected = []
    for frame in frames:
        last = frame.iloc[-1]
        mask = evaluate(sma, frame)
        if bool(mask.iloc[-1]):
            expected.append(last["symbol"])
    assert sorted(rows["symbol"]) == sorted(expected)
    assert len(flags) == len(DAYS) * 9


def test_find_candidates_evaluates_dynamic_stop_loss_expr_without_lookahead() -> None:
    # Signal fires on day 10 (close=110). Day 8..10 closes are 100, 100, 110 (lows=99, 99, 109).
    closes = [100.0] * 10 + [110.0] + [100.0] * 49
    frame = stock("AAA", closes)
    # Give day 9 a lower low (92.0) and day 12 an even lower low (50.0) that MUST NOT leak!
    frame.loc[9, "low"] = 92.0
    frame.loc[12, "low"] = 50.0
    write_prices([frame])
    stop_expr = {
        "type": "window",
        "stat": "min",
        "length": 3,
        "source": {"type": "field", "name": "low"},
    }
    base = strategy(SIGNAL_ON_10, max_holding_days=5)
    spec = base.model_copy(
        update={
            "exit": base.exit.model_copy(
                update={
                    "stop_loss_type": "expression",
                    "stop_loss_value": None,
                    "stop_loss_expr": parse_condition(stop_expr),
                }
            )
        }
    )
    found = find_candidates(spec, start=DAYS[0], end=DAYS[-1])
    assert len(found.rows) == 1
    assert found.rows.iloc[0]["initial_stop"] == 92.0
