"""
Tests for Strategy Specification Validation and Serialization (T14).
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.strategies.spec import (
    CostModelSpec,
    EntrySpec,
    ExitSpec,
    PositionSizingSpec,
    StrategySpec,
)

NUM = {"type": "number", "value": 1}
SIMPLE_ENTRY = {
    "type": "compare",
    "op": ">",
    "left": {"type": "field", "name": "close"},
    "right": {"type": "indicator", "name": "sma", "params": {"length": 50}},
}


def test_valid_strategy_spec_creation():
    """Verify instantiating a valid StrategySpec with full defaults and custom params."""
    spec = StrategySpec(
        name="Swing Volume Pro",
        version="1.0",
        description="Flagship swing volume expansion strategy with 2R profit target.",
        status="candidate",
        entry=EntrySpec(
            condition=SIMPLE_ENTRY,
        ),
        exit=ExitSpec(
            stop_loss_type="atr",
            stop_loss_value=2.0,
            target_type="rr_multiple",
            target_value=2.0,
            move_to_breakeven_at_r=1.0,
            max_holding_days=15,
        ),
        sizing=PositionSizingSpec(
            risk_percent=1.0,
            max_positions=5,
        ),
        costs=CostModelSpec(
            slippage_bps=5.0,
            dp_charge_per_scrip_day=15.0,
        ),
    )

    assert spec.name == "Swing Volume Pro"
    assert spec.status == "candidate"
    assert spec.exit.move_to_breakeven_at_r == 1.0
    assert len(spec.spec_hash) == 64


def test_strategy_spec_mandatory_stop_loss_validation():
    """Missing or invalid stop-loss parameters must raise ValidationError."""
    # 1. Missing stop_loss_type
    with pytest.raises(ValidationError):
        ExitSpec(stop_loss_value=2.0)  # type: ignore

    # 2. Negative stop_loss_value
    with pytest.raises(ValidationError):
        ExitSpec(stop_loss_type="atr", stop_loss_value=-1.0)

    # 3. Target value missing when target_type is not none
    with pytest.raises(ValidationError, match="target_value must be > 0"):
        ExitSpec(stop_loss_type="atr", stop_loss_value=2.0, target_type="rr_multiple")


def test_entry_rejects_the_removed_screener_key_and_rule_text():
    """screener_key and inline_rules were removed. The error says what to write instead."""
    with pytest.raises(ValidationError, match=r"entry\.condition"):
        EntrySpec.model_validate({"screener_key": "swing_volume", "condition": SIMPLE_ENTRY})
    with pytest.raises(ValidationError, match=r"entry\.condition"):
        EntrySpec.model_validate({"inline_rules": ["close > sma_50"]})


def test_entry_needs_a_true_false_condition():
    """A bare number part cannot decide a signal."""
    with pytest.raises(ValidationError, match="true/false"):
        EntrySpec.model_validate({"condition": {"type": "field", "name": "close"}})
    with pytest.raises(ValidationError):
        EntrySpec.model_validate({})  # an entry with no condition would signal nothing or all


def test_entry_condition_errors_say_where_the_mistake_is():
    bad = {"type": "compare", "op": ">", "left": {"type": "field", "name": "vwap"}, "right": NUM}
    with pytest.raises(ValidationError, match=r"condition\.compare\.left\.field\.name"):
        EntrySpec.model_validate({"condition": bad})


def test_exit_rules_are_condition_trees_not_text():
    with pytest.raises(ValidationError, match="condition trees"):
        ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, exit_rules=["close < sma_50"])
    with pytest.raises(ValidationError, match="true/false"):
        ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, exit_rules=[NUM])
    spec = ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, exit_rules=[SIMPLE_ENTRY])
    assert spec.exit_rules[0].type == "compare"


def test_library_strategy_with_screener_key_is_rejected():
    """An old strategy file that still has screener_key fails to load with a helpful message."""
    old = (
        '{"name": "Old", "description": "x", "entry": {"screener_key": "swing_volume"},'
        ' "exit": {"stop_loss_type": "percentage", "stop_loss_value": 4.0}}'
    )
    with pytest.raises(ValidationError, match="screener_key"):
        StrategySpec.from_json(old)


def test_strategy_spec_holding_days_bounds():
    """Holding period is optional (default None) and must be >= 1 when enabled."""
    assert ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0).max_holding_days is None
    with pytest.raises(ValidationError):
        ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=0)

    assert (
        ExitSpec(
            stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=1000
        ).max_holding_days
        == 1000
    )


def test_strategy_spec_serialization_round_trip():
    """Verify JSON export, from_json loading from a string and a file, and spec_hash determinism."""
    spec = StrategySpec(
        name="RSI Momentum Swing",
        description="Fast momentum shift with trailing ATR stop.",
        status="approved",
        entry=EntrySpec(condition=SIMPLE_ENTRY),
        exit=ExitSpec(
            stop_loss_type="atr",
            stop_loss_value=1.5,
            trailing_stop_type="atr",
            trailing_stop_value=1.5,
            max_holding_days=10,
        ),
    )

    json_str = spec.to_json()
    loaded_from_str = StrategySpec.from_json(json_str)
    assert loaded_from_str.spec_hash == spec.spec_hash
    assert loaded_from_str.name == spec.name

    with tempfile.TemporaryDirectory() as tmpdir:
        file_path = Path(tmpdir) / "strat.json"
        file_path.write_text(spec.to_json(), encoding="utf-8")
        loaded_from_file = StrategySpec.from_json(file_path)
        assert loaded_from_file.spec_hash == spec.spec_hash


def test_every_library_strategy_loads_with_a_condition_tree():
    """The shipped strategies are valid and every entry is a group of conditions."""
    from config.settings import PROJECT_ROOT

    files = sorted((PROJECT_ROOT / "strategies" / "library").glob("*.json"))
    assert files
    for f in files:
        spec = StrategySpec.from_json(f)
        assert spec.entry.condition.type == "group", f.name
        assert spec.entry.condition.mode == "all", f.name
        # saving and loading the spec again changes nothing
        assert StrategySpec.from_json(spec.to_json()).spec_hash == spec.spec_hash, f.name


def _strategy_with_costs(costs: dict | None) -> StrategySpec:
    data = {
        "name": "Cost Test",
        "description": "Strategy used to test cost overrides.",
        "entry": {"condition": SIMPLE_ENTRY},
        "exit": {"stop_loss_type": "percentage", "stop_loss_value": 5.0},
    }
    if costs is not None:
        data["costs"] = costs
    return StrategySpec.from_json(data)


def test_strategy_without_costs_block_uses_costs_json_rates():
    from src.strategies.costs import load_cost_rates

    rates = _strategy_with_costs(None).costs.rates()
    file_rates = load_cost_rates()
    assert rates["default_slippage_bps"] == file_rates["default_slippage_bps"] == 10.0
    assert rates["stt_buy_rate"] == file_rates["stt_buy_rate"]


def test_cost_override_changes_only_that_rate():
    from src.strategies.costs import load_cost_rates

    rates = _strategy_with_costs({"slippage_bps": 25.0}).costs.rates()
    assert rates["default_slippage_bps"] == 25.0
    assert rates["stt_buy_rate"] == load_cost_rates()["stt_buy_rate"]


def test_library_strategies_hold_no_copied_cost_rates():
    """Rates live only in config/costs.json; the shipped strategies hold no copy."""
    import json

    for path in Path("strategies/library").glob("*.json"):
        assert "costs" not in json.loads(path.read_text(encoding="utf-8")), path.name


@pytest.mark.parametrize("ratio", [0.5, 1.0, 1.5, 2.0, 5.0, 6.5])
def test_step_ratio_accepts_half_and_whole_increments(ratio: float):
    from src.strategies.spec import PositionSizingSpec

    spec = PositionSizingSpec(compounding_mode="step_ratio", step_ratio=ratio)
    assert spec.step_ratio == ratio


@pytest.mark.parametrize("ratio", [0.0, -0.5, 0.25, 1.25, 3.2, 2.1])
def test_step_ratio_rejects_invalid_increments(ratio: float):
    from src.strategies.spec import PositionSizingSpec

    with pytest.raises(ValidationError):
        PositionSizingSpec(compounding_mode="step_ratio", step_ratio=ratio)


def test_step_ratio_mode_requires_step_ratio_and_fixed_amount_is_optional():
    from src.strategies.spec import PositionSizingSpec

    with pytest.raises(ValidationError, match="step_ratio is required"):
        PositionSizingSpec(compounding_mode="step_ratio")

    no_cap = PositionSizingSpec(fixed_amount=None, max_allocation_percent=50.0)
    assert no_cap.fixed_amount is None
    assert no_cap.max_allocation_percent == 50.0


def test_dynamic_stop_loss_expr_validation():
    # Valid numeric expression (N-day lowest low) without stop_loss_value
    spec = ExitSpec(
        stop_loss_type="expression",
        stop_loss_expr={
            "type": "window",
            "stat": "min",
            "length": 5,
            "source": {"type": "field", "name": "low"},
        },
        max_holding_days=None,
    )
    assert spec.stop_loss_value is None
    assert spec.max_holding_days is None

    # expression mode requires stop_loss_expr
    with pytest.raises(ValidationError, match="stop_loss_expr is required"):
        ExitSpec(stop_loss_type="expression")

    # stop_loss_expr must be numeric (rejects compare/group)
    with pytest.raises(ValidationError, match="must be a numeric expression"):
        ExitSpec(
            stop_loss_type="expression",
            stop_loss_expr={
                "type": "compare",
                "op": ">",
                "left": {"type": "field", "name": "close"},
                "right": {"type": "number", "value": 10},
            },
        )

    # percentage mode still requires stop_loss_value
    with pytest.raises(ValidationError, match="stop_loss_value must be > 0"):
        ExitSpec(stop_loss_type="percentage")


def test_max_holding_days_positional_range():
    assert (
        ExitSpec(
            stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=250
        ).max_holding_days
        == 250
    )
    assert (
        ExitSpec(
            stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=None
        ).max_holding_days
        is None
    )
    with pytest.raises(ValidationError):
        ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=0)
    with pytest.raises(ValidationError):
        ExitSpec(stop_loss_type="percentage", stop_loss_value=5.0, max_holding_days=-5)
