"""The scanner's left panel: pick a saved condition, choose its parts, set the universe, run.

Everything a user edits sits inside one ``st.form``, so ticking parts or typing numbers does not
rerun the page; only **Run scan** does. Nothing here reads the cache.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import streamlit as st

from config import settings
from src.conditions import ConditionError, Node, condition_to_dict, parse_condition
from src.conditions.describe import describe, top_level_parts

CUSTOM = "Custom condition (JSON)"
MODES = {
    "all": "All parts",
    "any": "Any part",
    "any_1": "Exactly one",
    "any_2": "At least two",
}


@dataclass(frozen=True)
class ScanRequest:
    """What the user asked for when they pressed Run scan."""

    condition: Node
    series: tuple[str, ...]
    min_market_cap_crore: float


def render_condition_panel(saved: dict[str, Node]) -> ScanRequest | None:
    """Draw the panel; return the request when Run scan was pressed with a valid condition."""
    st.subheader("Condition")
    choice = st.selectbox("Saved condition", [*saved, CUSTOM], key="scan_choice")

    with st.form("scan_form", border=False):
        if choice == CUSTOM:
            condition = _custom_condition(saved)
        else:
            condition = _chosen_parts(choice, saved[choice])
        series, min_cap = _universe()
        submitted = st.form_submit_button("Run scan", type="primary", width="stretch")

    if condition is not None:
        st.download_button(
            "Download condition (JSON)",
            data=json.dumps(condition_to_dict(condition), indent=2),
            file_name="condition.json",
            mime="application/json",
        )
    if not submitted or condition is None:
        return None
    return ScanRequest(condition, tuple(series), float(min_cap))


def _chosen_parts(name: str, condition: Node) -> Node | None:
    """Tick boxes for the top-level parts and an All/Any switch; the result is a new group."""
    parts = top_level_parts(condition)
    default_mode = getattr(condition, "mode", "all")
    mode = st.radio(
        "Match",
        list(MODES),
        index=list(MODES).index(default_mode) if default_mode in MODES else 0,
        format_func=MODES.get,
        horizontal=True,
        key=f"mode::{name}",
    )
    kept = [
        part
        for number, part in enumerate(parts)
        if st.checkbox(describe(part), value=True, key=f"part::{name}::{number}")
    ]
    if not kept:
        st.warning("Tick at least one part.")
        return None
    if len(kept) == 1 and mode in ("all", "any"):
        return kept[0]  # "all of" or "any of" one part is that part
    try:
        return parse_condition(
            {"type": "group", "mode": mode, "children": [condition_to_dict(p) for p in kept]}
        )
    except ConditionError as exc:  # e.g. "at least two" with one part ticked
        st.error(str(exc))
        return None


def _custom_condition(saved: dict[str, Node]) -> Node | None:
    """A condition tree typed as JSON (the visual builder comes later, roadmap P11)."""
    example = next(iter(saved.values()), None)
    text = st.text_area(
        "Condition tree (JSON)",
        value=json.dumps(condition_to_dict(example), indent=2) if example is not None else "",
        height=260,
        help="Parts and their fields are listed in docs/ENGINE_REFERENCE.md.",
    )
    try:
        return parse_condition(json.loads(text))
    except json.JSONDecodeError as exc:
        st.error(f"Not valid JSON: {exc}")
    except ConditionError as exc:
        st.error(str(exc))
    return None


def _universe() -> tuple[list[str], float]:
    """Which stocks may appear in the results (checked on the newest day only)."""
    st.caption("Universe")
    left, right = st.columns(2)
    series = left.multiselect(
        "Series",
        list(settings.REGULAR_SERIES),
        default=list(settings.SCAN_DEFAULT_SERIES),
        help="EQ is normal equity; SM/ST are SME stocks; BE/BZ are trade-to-trade.",
    )
    min_cap = right.number_input(
        "Min market cap (₹ cr)", min_value=0.0, value=0.0, step=100.0, format="%.0f"
    )
    return series, min_cap
