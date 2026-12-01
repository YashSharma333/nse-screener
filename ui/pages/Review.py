"""
Adjustment review
=================
Lists where our adjusted prices need a decision (see ``src/etl/review_list.py``). For a chosen item
you pick what the event really was (no event, split, bonus, consolidation or a plain factor), run a
trial, and save the decision as a PROPOSAL. Saving only writes ``data/review/proposals.csv``: no
price, database row or override file changes until you run ``run_pipeline.py --apply-review``.
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import setup_logging

setup_logging()
logger = logging.getLogger("ui.review")

import pandas as pd
import streamlit as st

from src.review import proposals, trial_client
from src.review.ratio import ratio_to_factor
from ui.components.terminal_styles import apply_terminal_theme, render_terminal_header

NO_EVENT = "No event (leave as NSE)"
FACTOR = "Factor directly (rights issue, other)"
RATIO_CHOICES = {"Split": "split", "Bonus": "bonus", "Consolidation": "consolidation"}
RATIO_HELP = {
    "split": ("1 old share becomes", "new shares"),
    "bonus": ("for every", "shares held, free shares given"),
    "consolidation": ("old shares become", "new share(s)"),
}
SHOWN = ["reason", "symbol", "event_date", "detail", "nse_price", "our_raw", "our_adjusted"]
MARKS = {True: "PASS", False: "FAIL", None: "n/a"}


@st.dialog("Enter the ratio")
def ask_ratio(kind: str) -> None:
    """Pop-up for the two numbers of a split, bonus or consolidation."""
    left, right = RATIO_HELP[kind]
    first = st.number_input(left, min_value=0.0, value=1.0, step=1.0)
    second = st.number_input(right, min_value=0.0, value=1.0, step=1.0)
    if st.button("Use this ratio", type="primary"):
        st.session_state["ratio"] = (kind, float(first), float(second))
        st.rerun()


def chosen_factor(choice: str) -> tuple[str, float | None, str]:
    """The (action, factor, readable text) for the current choice; factor None = not set yet."""
    if choice == NO_EVENT:
        return "ignore", None, "no event"
    if choice == FACTOR:
        value = st.number_input(
            "Factor older prices are multiplied by", min_value=0.0, format="%.6f"
        )
        return "apply", (float(value) if value > 0 else None), f"factor {value:g}"
    kind = RATIO_CHOICES[choice]
    if st.button(f"Enter the {kind} ratio…"):
        ask_ratio(kind)
    saved = st.session_state.get("ratio")
    if not saved or saved[0] != kind:
        return "apply", None, "ratio not entered"
    factor = ratio_to_factor(*saved)
    return "apply", factor, f"{kind} {saved[1]:g} / {saved[2]:g} = factor {factor:g}"


def show_trial(result: dict) -> None:
    """The two checks as a small table and the verdict."""
    rows = [
        {"": MARKS[c["ok"]], "Check": c["name"], "Now": c["before"], "With this": c["after"]}
        for c in result["checks"]
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    (st.success if result["passed"] else st.warning)(
        "Trial PASSED" if result["passed"] else "Trial did NOT pass"
    )


def selected_item(view: pd.DataFrame, rows: list[int]) -> pd.Series | None:
    """The chosen table row, or None when nothing is chosen or the choice is out of date.

    Why: Streamlit remembers the row NUMBER, not the item. When the table gets shorter (a saved
    proposal leaves the list, or the reason filter changes) that number can point past the end.
    """
    if not rows or rows[0] >= len(view):
        return None
    return view.iloc[rows[0]]


def decide(row: pd.Series) -> None:
    """The decision form for one review item."""
    symbol, day = row["symbol"], date.fromisoformat(row["event_date"])
    st.subheader(f"{symbol} · {day}")
    st.caption(row["detail"])
    choice = st.selectbox("What was this event?", [NO_EVENT, *RATIO_CHOICES, FACTOR])
    action, factor, text = chosen_factor(choice)
    st.write(f"Decision to test: **{text}**")
    ready = action == "ignore" or factor is not None

    key = (symbol, day.isoformat(), action, factor)
    if st.button("Run trial", disabled=not ready):
        try:
            st.session_state["trial"] = (key, trial_client.run_trial(symbol, day, action, factor))
        except (trial_client.TrialError, ValueError) as exc:
            st.session_state["trial"] = None
            st.error(f"The trial could not run: {exc}")
    stored = st.session_state.get("trial")
    result = stored[1] if stored and stored[0] == key else None
    if result is None:
        st.info("Run the trial to see what this decision would do. Nothing is saved yet.")
        return
    show_trial(result)

    reason = st.text_input("Why (kept with the decision)", value=row["detail"])
    force = False if result["passed"] else st.checkbox("Record anyway (the trial did not pass)")
    if st.button("Save proposal", type="primary", disabled=not (result["passed"] or force)):
        proposals.add_proposal(symbol, day, action, factor, reason, result["passed"], force)
        st.session_state["trial"] = None
        # Forget the table choice: the saved item leaves the list, so the same row number
        # would now open the NEXT item's form.
        st.session_state.pop("review_table", None)
        st.success(
            "Saved. It is applied only when you run `python run_pipeline.py --apply-review`."
        )
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Review | NSE Trading Terminal", page_icon="🔎", layout="wide")
    apply_terminal_theme()
    render_terminal_header(
        title="Adjustment review", subtitle="WHERE ADJUSTED PRICES NEED A DECISION", as_of=None
    )
    try:
        items = proposals.open_items()
        st.subheader(f"Open items ({len(items)})")
        if items.empty:
            st.info(
                "Nothing to review. The list is built by `python run_pipeline.py --review-list`."
            )
        else:
            reasons = sorted(items["reason"].unique())
            picked = st.multiselect("Reason", reasons, default=reasons)
            view = items[items["reason"].isin(picked)].reset_index(drop=True)
            event = st.dataframe(
                view[SHOWN],
                hide_index=True,
                width="stretch",
                on_select="rerun",
                selection_mode="single-row",
                key="review_table",
            )
            row = selected_item(view, event.selection.rows)
            if row is not None:
                st.divider()
                decide(row)

        saved = proposals.load_proposals()
        st.divider()
        st.subheader(f"Saved proposals ({len(saved)})")
        if saved.empty:
            st.caption("None yet.")
        else:
            st.dataframe(saved, hide_index=True, width="stretch")
            pending = saved[saved["status"] == "pending"]
            if not pending.empty:
                st.caption(
                    "Pending proposals are applied by `python run_pipeline.py --apply-review`."
                )
                label = [f"{r.symbol} · {r.date}" for r in pending.itertuples()]
                drop = st.selectbox("Remove a pending proposal", ["—", *label])
                if drop != "—" and st.button("Remove"):
                    symbol, day = drop.split(" · ")
                    proposals.remove_proposal(symbol, date.fromisoformat(day))
                    st.rerun()
    except Exception as exc:
        logger.error("Review page crash: %s", exc, exc_info=True)
        st.error(f"Review page error: {exc}. Check logs/screener.log.")


if __name__ == "__main__":
    main()
