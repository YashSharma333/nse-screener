"""
Strategy Specification Engine
=============================
Defines typed, validated Pydantic v2 schemas for systematic swing strategies.
Enforces strategy lifecycle, mandatory risk controls (stop-loss, holding period limits),
clean percent parameter normalization, and deterministic specification hashing.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.conditions.nodes import NUMBER, TRUE_FALSE, Node
from src.strategies.costs import load_cost_rates

# Valid strategy lifecycle statuses
StrategyStatus = Literal["draft", "candidate", "approved", "retired"]


def _reject_removed_field(data: Any, field: str, what: str) -> None:
    """Old strategy files held rule text or a screener name: say what to write instead."""
    if isinstance(data, dict) and field in data:
        raise ValueError(
            f"{what} was removed. Write the entry as entry.condition, a condition tree "
            "(see docs/ENGINE_REFERENCE.md)."
        )


def _must_be_true_false(part: Any, where: str) -> None:
    if part.kind != TRUE_FALSE:
        raise ValueError(f"{where} must be a true/false condition, got a {part.kind} part")


class EntrySpec(BaseModel):
    """Specification for trade entry conditions and timing."""

    model_config = ConfigDict(extra="forbid")

    condition: Node = Field(
        ...,
        description=(
            "The entry condition tree (docs/ENGINE_REFERENCE.md). The signal is true on the "
            "stock-days where it is true at the close; the trade fills at the next open."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def reject_removed_fields(cls, data: Any) -> Any:
        _reject_removed_field(data, "screener_key", "entry.screener_key")
        _reject_removed_field(data, "inline_rules", "entry.inline_rules (rule text)")
        return data

    @field_validator("condition")
    @classmethod
    def condition_is_true_false(cls, condition: Any) -> Any:
        _must_be_true_false(condition, "entry.condition")
        return condition


class PartialExitSpec(BaseModel):
    """Specification for a single partial profit-booking exit before the final exit."""

    model_config = ConfigDict(extra="forbid")

    exit_fraction: float = Field(
        ...,
        gt=0,
        lt=1,
        description="Fraction of position shares sold at the partial exit (e.g. 0.5 for 50%).",
    )
    trigger_type: Literal["rr_multiple", "percentage"] = Field(
        ...,
        description="Partial exit trigger model: 'rr_multiple' or 'percentage'.",
    )
    trigger_value: float = Field(
        ...,
        gt=0,
        description="Trigger threshold: R-multiple (e.g. 1.5) or percentage gain (e.g. 10.0).",
    )
    move_sl_to_breakeven_after_partial: bool = Field(
        default=False,
        description="Move stop-loss to entry price from the next bar after the partial exit fills.",
    )


class ExitSpec(BaseModel):
    """Specification for risk containment and trade exit logic."""

    model_config = ConfigDict(extra="forbid")

    stop_loss_type: Literal[
        "atr", "percentage", "support", "trailing_atr", "trailing_pct", "expression"
    ] = Field(
        ...,
        description=(
            "Mandatory stop-loss calculation model. Use 'expression' with stop_loss_expr "
            "for any dynamic formula (e.g. signal-bar Low, N-day Min(Low) - k*ATR)."
        ),
    )
    stop_loss_value: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Stop-loss parameter: ATR mult (e.g. 2.0) or percentage (e.g. 5.0 for 5%). "
            "Optional when stop_loss_type='expression'."
        ),
    )
    stop_loss_expr: Node | None = Field(
        default=None,
        description=(
            "Numeric condition expression evaluated at the signal bar close to set the initial "
            "stop price (e.g. Min(Low, 5) - 0.5 * ATR(14)). Used when stop_loss_type='expression'."
        ),
    )
    target_type: Literal["rr_multiple", "percentage", "resistance", "none"] = Field(
        default="none",
        description="Profit target model. 'rr_multiple' targets a multiple of risk (e.g. 2R).",
    )
    target_value: float | None = Field(
        default=None,
        description="Target parameter: R-multiple (e.g. 2.0) or percentage (e.g. 10.0 for 10%).",
    )
    trailing_stop_type: Literal["none", "atr", "percentage"] = Field(
        default="none",
        description="Trailing stop-loss model.",
    )
    trailing_stop_value: float | None = Field(
        default=None,
        description="Trailing stop parameter (ATR multiplier or percentage).",
    )
    move_to_breakeven_at_r: float | None = Field(
        default=None,
        description="R-multiple gain (e.g. 1.0R) at which the stop moves to breakeven. None = off.",
    )
    partial_exit: PartialExitSpec | None = Field(
        default=None,
        description="Optional single partial exit rule taken before the final exit.",
    )
    max_holding_days: int | None = Field(
        default=15,
        ge=1,
        le=500,
        description=(
            "Maximum holding period in trading sessions (1 to 500), or None for no time stop "
            "(positional/trend strategies)."
        ),
    )
    exit_rules: list[Node] = Field(
        default_factory=list,
        description="Optional conditional exit conditions (condition trees, true = exit).",
    )

    @field_validator("exit_rules", mode="before")
    @classmethod
    def reject_rule_text(cls, rules: Any) -> Any:
        if isinstance(rules, list) and any(isinstance(rule, str) for rule in rules):
            raise ValueError("exit_rules are condition trees now, not rule text")
        return rules

    @field_validator("exit_rules")
    @classmethod
    def exit_rules_are_true_false(cls, rules: list[Any]) -> list[Any]:
        for rule in rules:
            _must_be_true_false(rule, "an exit rule")
        return rules

    @field_validator("stop_loss_expr")
    @classmethod
    def stop_loss_expr_is_numeric(cls, expr: Any) -> Any:
        if expr is not None and expr.kind != NUMBER:
            raise ValueError(
                f"exit.stop_loss_expr must be a numeric expression, got a {expr.kind} part"
            )
        return expr

    @model_validator(mode="after")
    def validate_stop_and_target(self) -> ExitSpec:
        if self.stop_loss_type == "expression":
            if self.stop_loss_expr is None:
                raise ValueError("stop_loss_expr is required when stop_loss_type is 'expression'.")
        elif self.stop_loss_value is None or self.stop_loss_value <= 0:
            raise ValueError(
                f"stop_loss_value must be > 0 when stop_loss_type is '{self.stop_loss_type}'."
            )
        if self.target_type != "none" and (self.target_value is None or self.target_value <= 0):
            raise ValueError(f"target_value must be > 0 when target_type is '{self.target_type}'.")
        return self


CompoundingMode = Literal["fixed", "continuous", "step_ratio"]


class PositionSizingSpec(BaseModel):
    """Specification for capital allocation and position sizing."""

    model_config = ConfigDict(extra="forbid")

    risk_percent: float = Field(
        default=1.0,
        gt=0,
        le=5.0,
        description="Percentage of equity risked per trade (e.g. 1.0 = 1%). Normalized in math.",
    )
    fixed_amount: float | None = Field(
        default=50000.0,
        gt=0,
        description="Optional max rupee amount per trade (caps risk-based size). None = no cap.",
    )
    max_positions: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum concurrent open positions allowed in the portfolio.",
    )
    max_allocation_percent: float = Field(
        default=25.0,
        gt=0,
        le=100.0,
        description="Maximum percentage of sizing equity allocated to one position.",
    )
    max_portfolio_heat_percent: float = Field(
        default=5.0,
        gt=0,
        le=20.0,
        description="Maximum cumulative open portfolio risk percentage (e.g. 5.0 = 5% total heat).",
    )
    compounding_mode: CompoundingMode = Field(
        default="continuous",
        description=(
            "Sizing equity mode: 'fixed' (always initial capital), 'continuous' (live book "
            "equity), or 'step_ratio' (step up at capital thresholds)."
        ),
    )
    step_ratio: float | None = Field(
        default=None,
        description=(
            "Step-up ratio for compounding_mode='step_ratio'. Strictly .5 or .0 increments "
            "(e.g. 0.5, 1, 1.5, 2, 5, 6.5). Multiplicative for >= 1 (2.0 steps at 2x capital); "
            "0.5 steps at 1.5x capital."
        ),
    )

    @field_validator("step_ratio")
    @classmethod
    def validate_step_ratio_increment(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if value <= 0:
            raise ValueError("step_ratio must be > 0.")
        twice = Decimal(str(value)) * 2
        if twice != twice.to_integral_value():
            raise ValueError(
                f"step_ratio must be in .5 or .0 increments (e.g. 0.5, 1, 1.5, 2), got {value}."
            )
        return float(value)

    @model_validator(mode="after")
    def validate_compounding(self) -> PositionSizingSpec:
        if self.compounding_mode == "step_ratio" and self.step_ratio is None:
            raise ValueError("step_ratio is required when compounding_mode is 'step_ratio'.")
        return self


class CostModelSpec(BaseModel):
    """Per-strategy overrides of the trading costs.

    Every field is optional. A field left out (None) uses the rate in ``config/costs.json``,
    which is the only place the rates are defined. Override a rate only to test a what-if.
    """

    model_config = ConfigDict(extra="forbid")

    slippage_bps: float | None = Field(default=None, ge=0, description="Slippage in basis points.")
    dp_charge_per_scrip_day: float | None = Field(
        default=None, ge=0, description="Broker DP fee per scrip per sell day."
    )
    exchange_turnover_rate: float | None = Field(
        default=None, ge=0, description="NSE cash transaction charge, fraction of turnover."
    )
    sebi_turnover_rate: float | None = Field(
        default=None, ge=0, description="SEBI turnover fee, fraction of turnover."
    )
    stt_buy_rate: float | None = Field(default=None, ge=0, description="STT on delivery buy.")
    stt_sell_rate: float | None = Field(default=None, ge=0, description="STT on delivery sell.")
    stamp_duty_rate: float | None = Field(default=None, ge=0, description="Stamp duty on buy.")
    gst_rate: float | None = Field(
        default=None, ge=0, description="GST on (brokerage + exchange fee + SEBI fee)."
    )
    brokerage_per_order: float | None = Field(
        default=None, ge=0, description="Brokerage charge per order."
    )
    stcg_tax_rate: float | None = Field(
        default=None, ge=0, le=1.0, description="Short-term capital gains tax rate."
    )

    def rates(self) -> dict[str, Any]:
        """The rates to use: costs.json with this strategy's overrides applied on top."""
        merged = dict(load_cost_rates())
        # these two fields are named differently in costs.json
        key_in_file = {
            "slippage_bps": "default_slippage_bps",
            "brokerage_per_order": "default_brokerage_per_order",
        }
        for field, value in self.model_dump(exclude_none=True).items():
            merged[key_in_file.get(field, field)] = value
        return merged


class StrategySpec(BaseModel):
    """Complete, self-contained Strategy Specification."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=3, description="Unique strategy name.")
    version: str = Field(default="1.0", description="Semantic strategy version.")
    description: str = Field(..., description="Plain-language description of strategy intent.")
    author: str = Field(default="trader", description="Strategy author identifier.")
    status: StrategyStatus = Field(
        default="draft",
        description="Lifecycle status: 'draft', 'candidate', 'approved', or 'retired'.",
    )
    entry: EntrySpec
    exit: ExitSpec
    sizing: PositionSizingSpec = Field(default_factory=PositionSizingSpec)
    costs: CostModelSpec = Field(default_factory=CostModelSpec)

    @property
    def spec_hash(self) -> str:
        """Deterministic SHA256 hash of the canonical serialized strategy specification."""
        raw_dict = self.model_dump(mode="json")
        # KEEP: omit default Phase 7A fields so old strategy files keep byte-identical hashes
        # (tests/test_condition_switches.py::test_library_hash_is_pinned).
        if raw_dict["exit"].get("partial_exit") is None:
            raw_dict["exit"].pop("partial_exit", None)
        if raw_dict["exit"].get("stop_loss_expr") is None:
            raw_dict["exit"].pop("stop_loss_expr", None)
        sizing = raw_dict["sizing"]
        for key, default in (
            ("max_allocation_percent", 25.0),
            ("compounding_mode", "continuous"),
            ("step_ratio", None),
        ):
            if sizing.get(key) == default:
                sizing.pop(key, None)
        canonical_json = json.dumps(raw_dict, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

    def to_json(self, indent: int = 2) -> str:
        """Serialize strategy to pretty-printed JSON string."""
        return json.dumps(self.model_dump(mode="json"), indent=indent)

    @classmethod
    def from_json(cls, data_or_path: str | Path | dict[str, Any]) -> StrategySpec:
        """Instantiate StrategySpec from JSON string, dictionary, or file path."""
        if isinstance(data_or_path, Path):
            if not data_or_path.is_file():
                raise FileNotFoundError(f"Strategy specification file not found: {data_or_path}")
            content = data_or_path.read_text(encoding="utf-8")
            return cls.model_validate_json(content)

        if isinstance(data_or_path, str):
            stripped = data_or_path.strip()
            if stripped.startswith("{") and stripped.endswith("}"):
                return cls.model_validate_json(stripped)
            try:
                p = Path(data_or_path)
                if p.is_file():
                    content = p.read_text(encoding="utf-8")
                    return cls.model_validate_json(content)
            except OSError:
                pass
            return cls.model_validate_json(data_or_path)

        if isinstance(data_or_path, dict):
            return cls.model_validate(data_or_path)
        raise TypeError(f"Unsupported input type for StrategySpec.from_json: {type(data_or_path)}")
