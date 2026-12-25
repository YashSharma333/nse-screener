"""One trade walked forward under the locked backtest rules (decision 16), on hand-made bars."""

from __future__ import annotations

import numpy as np
import pytest

from src.backtest.simulate import Bars, Walk, walk_trade
from src.strategies.spec import ExitSpec


def bars(rows: list[tuple[float, float, float, float]], *, atr: float = 2.0, volume=None) -> Bars:
    """rows: (open, high, low, close) per day, oldest first; one constant ATR."""
    n = len(rows)
    o, h, low, c = (np.array(col, dtype=float) for col in zip(*rows, strict=True))
    return Bars(
        dates=np.arange(n),
        open=o,
        high=h,
        low=low,
        close=c,
        volume=np.full(n, 1000.0) if volume is None else np.array(volume, dtype=float),
        atr=np.full(n, atr),
    )


def exit_spec(**over) -> ExitSpec:
    base = {
        "stop_loss_type": "percentage",
        "stop_loss_value": 5.0,
        "target_type": "percentage",
        "target_value": 10.0,
        "max_holding_days": 20,
    }
    return ExitSpec(**{**base, **over})


FLAT = (100.0, 100.5, 99.5, 100.0)  # a quiet day: no stop, no target


def walk(rows, spec=None, signal=0, flags=None, **kw) -> Walk | str:
    return walk_trade(bars(rows, **kw), signal, spec or exit_spec(), flags)


def test_fills_at_the_next_open_not_the_signal_close() -> None:
    result = walk([(100, 101, 99, 100), (102, 103, 101.5, 102.5), FLAT, FLAT, FLAT])
    assert isinstance(result, Walk)
    assert result.entry_index == 1
    assert result.entry_price == 102.0


def test_a_signal_on_the_last_bar_has_no_fill() -> None:
    assert walk([FLAT, FLAT, FLAT], signal=2) == "no_fill"


def test_a_next_bar_without_volume_has_no_fill() -> None:
    assert walk([FLAT, FLAT, FLAT], volume=[1000, 0, 1000]) == "no_fill"


def test_stop_and_target_in_one_bar_exit_at_the_stop() -> None:
    # entry 100: stop 95, target 110; the next bar reaches both
    result = walk([FLAT, (100, 100.5, 99.5, 100), (100, 111, 94, 100)])
    assert isinstance(result, Walk)
    assert (result.exit_price, result.reason, result.exit_index) == (95.0, "stop", 2)


def test_a_gap_below_the_stop_exits_at_the_open() -> None:
    result = walk([FLAT, FLAT, (90, 91, 88, 89)])
    assert isinstance(result, Walk)
    assert (result.exit_price, result.reason) == (90.0, "gap_stop")


def test_a_gap_above_the_target_exits_at_the_open() -> None:
    result = walk([FLAT, FLAT, (112, 113, 111, 112)])
    assert isinstance(result, Walk)
    assert (result.exit_price, result.reason) == (112.0, "gap_target")


def test_the_stop_is_checked_on_the_entry_bar() -> None:
    result = walk([FLAT, (100, 101, 94, 99), FLAT])
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (1, 95.0, "stop")


def test_a_target_is_checked_on_the_entry_bar() -> None:
    result = walk([FLAT, (100, 111, 99.5, 108), FLAT])
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (1, 110.0, "target")


def test_an_atr_stop_and_an_rr_target_use_the_raw_open() -> None:
    spec = exit_spec(
        stop_loss_type="atr", stop_loss_value=2.0, target_type="rr_multiple", target_value=2.0
    )
    result = walk([FLAT, (100, 100.5, 99.5, 100), FLAT, FLAT], spec, atr=2.0)
    assert isinstance(result, Walk)
    assert result.initial_stop == 96.0  # 100 - 2 * ATR 2
    assert result.target == 108.0  # 100 + 2R, R = 4


def test_a_stop_that_cannot_be_placed_is_a_bad_stop() -> None:
    spec = exit_spec(stop_loss_type="atr", stop_loss_value=2.0)
    assert walk([FLAT, FLAT, FLAT], spec, atr=60.0) == "bad_stop"  # stop would be below zero
    assert walk([FLAT, FLAT, FLAT], spec, atr=float("nan")) == "bad_stop"


@pytest.mark.parametrize(("kind", "field"), [("support", "stop"), ("resistance", "target")])
def test_stops_and_targets_that_need_a_price_level_are_refused(kind: str, field: str) -> None:
    spec = (
        exit_spec(stop_loss_type=kind)
        if field == "stop"
        else exit_spec(target_type=kind, target_value=1.0)
    )
    with pytest.raises(ValueError, match="not supported"):
        walk([FLAT, FLAT, FLAT], spec)


def test_a_trailing_stop_only_moves_up_and_uses_highs_up_to_the_previous_close() -> None:
    spec = exit_spec(
        stop_loss_value=10.0,
        target_type="none",
        target_value=None,
        trailing_stop_type="percentage",
        trailing_stop_value=5.0,
    )
    rows = [
        FLAT,
        FLAT,  # entry 100, stop 90
        (100, 130, 100, 125),  # big high, low well above the OLD stop: no exit here
        (125, 126, 120, 121),  # trail from the 130 high = 123.5: low 120 hits it
    ]
    result = walk(rows, spec)
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (3, 123.5, "stop")


def test_a_trailing_stop_never_loosens() -> None:
    spec = exit_spec(
        stop_loss_value=10.0,
        target_type="none",
        target_value=None,
        trailing_stop_type="percentage",
        trailing_stop_value=5.0,
    )
    rows = [FLAT, FLAT, (100, 120, 100, 119), (119, 119, 116, 117), (117, 117, 113.5, 114)]
    result = walk(rows, spec)  # the 120 high sets 114; the lower highs after it must not loosen it
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price) == (4, 114.0)


def test_breakeven_moves_the_stop_after_the_gain_in_r_and_never_looser() -> None:
    spec = exit_spec(
        stop_loss_value=10.0, target_type="none", target_value=None, move_to_breakeven_at_r=1.0
    )
    # entry 100, stop 90, R = 10: the high of 110 at a close lifts the stop to 100
    rows = [FLAT, FLAT, (100, 110, 100.5, 105), (105, 106, 99, 100)]
    result = walk(rows, spec)
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (3, 100.0, "stop")


def test_the_time_exit_fills_at_the_open_after_the_last_allowed_session() -> None:
    # sessions: entry day is session 1; 3 sessions allowed -> sell at the open of the 4th day
    rows = [FLAT, FLAT, FLAT, FLAT, (101, 102, 100.5, 101.5), FLAT]
    result = walk(rows, exit_spec(max_holding_days=3))
    assert isinstance(result, Walk)
    assert (result.entry_index, result.exit_index, result.exit_price) == (1, 4, 101.0)
    assert result.reason == "time"


def test_an_exit_rule_true_at_a_close_exits_at_the_next_open() -> None:
    rows = [FLAT, FLAT, FLAT, (103, 104, 102, 103), FLAT]
    flags = np.array([False, False, True, False, False])
    result = walk(rows, exit_spec(), flags=flags)
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (3, 103.0, "rule")


def test_data_ending_while_open_exits_at_the_last_close() -> None:
    result = walk([FLAT, FLAT, (100, 101, 99.5, 100.7)])
    assert isinstance(result, Walk)
    assert (result.exit_index, result.exit_price, result.reason) == (2, 100.7, "end_of_data")


def test_the_r_multiple_uses_the_initial_stop() -> None:
    result = walk([FLAT, FLAT, (112, 113, 111, 112)])
    assert isinstance(result, Walk)
    assert result.r_multiple == 2.4  # (112 - 100) / (100 - 95)


@pytest.mark.parametrize(
    "rows",
    [
        [FLAT, FLAT, (100, 111, 94, 100), FLAT, FLAT],  # stop
        [FLAT, FLAT, (112, 113, 111, 112), FLAT, FLAT],  # gap target
        [FLAT, FLAT, FLAT, FLAT, (101, 102, 100.5, 101.5), FLAT],  # time exit
    ],
)
def test_the_walk_ignores_every_bar_after_its_exit(rows) -> None:
    spec = exit_spec(max_holding_days=3)
    full = walk(rows, spec)
    assert isinstance(full, Walk)
    cut = walk(rows[: full.exit_index + 1], spec)
    assert cut == full
    # and garbage after the exit changes nothing
    garbage = rows[: full.exit_index + 1] + [(1e9, 1e9, 0.0, -1e9)] * 3
    assert walk(garbage, spec) == full


def test_partial_exit_and_breakeven_move_from_next_bar() -> None:
    from src.strategies.spec import PartialExitSpec

    spec = exit_spec(
        target_type="rr_multiple",
        target_value=3.0,
        partial_exit=PartialExitSpec(
            exit_fraction=0.5,
            trigger_type="rr_multiple",
            trigger_value=1.0,
            move_sl_to_breakeven_after_partial=True,
        ),
    )
    # entry 100, stop 95 (1R = 5), partial 1R = 105, target 3R = 115
    # bar 2 hits 105 partial; bar 3 drops to 99 -> exits remaining at breakeven (100)
    result = walk([FLAT, (100, 101, 99, 100), (101, 106, 100.5, 104), (101, 102, 99, 99.5)], spec)
    assert isinstance(result, Walk)
    assert result.partial is not None
    assert (result.partial.index, result.partial.price, result.partial.reason) == (
        2,
        105.0,
        "partial_target",
    )
    assert (result.exit_index, result.exit_price, result.reason) == (3, 100.0, "stop")
    assert result.r_multiple == 0.5  # 0.5 * 1.0R + 0.5 * 0.0R


def test_partial_exit_stop_wins_same_bar_tie() -> None:
    from src.strategies.spec import PartialExitSpec

    spec = exit_spec(
        target_type="rr_multiple",
        target_value=3.0,
        partial_exit=PartialExitSpec(
            exit_fraction=0.5,
            trigger_type="rr_multiple",
            trigger_value=1.0,
            move_sl_to_breakeven_after_partial=True,
        ),
    )
    # Same bar hits both stop (95) and partial trigger (105): stop always wins
    result = walk([FLAT, (100, 101, 99, 100), (100, 107, 94, 100)], spec)
    assert isinstance(result, Walk)
    assert result.partial is None
    assert (result.exit_price, result.reason) == (95.0, "stop")


def test_dynamic_expression_stop_uses_signal_bar_price() -> None:
    spec = ExitSpec(
        stop_loss_type="expression",
        stop_loss_expr={"type": "field", "name": "low"},
        max_holding_days=10,
    )
    rows = [FLAT, (100, 101, 99, 100), (100, 101, 97.5, 98), (98, 99, 96, 97)]
    stops = np.array([96.0, 96.0, 96.0, 96.0])
    result = walk_trade(bars(rows), 0, spec, stop_prices=stops)
    assert isinstance(result, Walk)
    assert result.initial_stop == 96.0
    assert (result.exit_index, result.exit_price, result.reason) == (3, 96.0, "stop")
    assert result.r_multiple == -1.0


@pytest.mark.parametrize("bad_stop", [100.0, 102.0, 0.0, -5.0, float("nan")])
def test_dynamic_expression_stop_guardrail_skips_invalid_stops(bad_stop: float) -> None:
    spec = ExitSpec(
        stop_loss_type="expression",
        stop_loss_expr={"type": "field", "name": "low"},
    )
    rows = [FLAT, (100, 101, 99, 100), FLAT]
    stops = np.array([bad_stop, 95.0, 95.0])
    assert walk_trade(bars(rows), 0, spec, stop_prices=stops) == "bad_stop"


def test_unlimited_holding_days_waits_for_exit_or_end_of_data() -> None:
    spec = exit_spec(max_holding_days=None, target_type="none")
    rows = [FLAT] * 45  # longer than the old 30-day cap
    result = walk(rows, spec)
    assert isinstance(result, Walk)
    assert (result.exit_index, result.reason) == (len(rows) - 1, "end_of_data")
