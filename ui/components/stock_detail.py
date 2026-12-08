"""The stock detail panel: the newest values of one stock and why it matched the condition.

No chart (decided for the low-memory page). It reads one stock's history: one row group.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from src.conditions import Node
from ui import data as ui_data


def latest_facts(history: pd.DataFrame) -> list[tuple[str, str]]:
    """``(label, text)`` pairs for the newest row; an unknown value shows an em dash."""
    if history.empty:
        return []
    last = history.iloc[-1]
    previous_close = history["close"].iloc[-2] if len(history) > 1 else None

    def value(column: str) -> float | None:
        number = last.get(column)
        return None if number is None or pd.isna(number) else float(number)

    def money(number: float | None) -> str:
        return "—" if number is None else f"₹{number:,.2f}"

    close, high = value("close"), value(ui_data.HIGH_252.column)
    volume, volume_average = value("volume"), value(ui_data.VOLUME_AVERAGE_20.column)
    market_cap, rsi = value("market_cap"), value(ui_data.RSI_14.column)
    change = None
    if close is not None and previous_close and not pd.isna(previous_close):
        change = (close / float(previous_close) - 1.0) * 100.0
    return [
        ("Close", money(close)),
        ("% 1D", "—" if change is None else f"{change:+.2f}%"),
        ("SMA 50", money(value(ui_data.SMA_50.column))),
        ("SMA 200", money(value(ui_data.SMA_200.column))),
        ("EMA 20", money(value(ui_data.EMA_20.column))),
        ("RSI 14", "—" if rsi is None else f"{rsi:.1f}"),
        ("52W high (to yesterday)", money(high)),
        ("52W low (to yesterday)", money(value(ui_data.LOW_252.column))),
        (
            "From 52W high",
            "—" if close is None or not high else f"{(close / high - 1.0) * 100.0:+.1f}%",
        ),
        (
            "Volume ÷ 20D avg",
            "—" if volume is None or not volume_average else f"{volume / volume_average:.2f}×",
        ),
        (
            "Market cap",
            "—" if market_cap is None else f"₹{market_cap / settings.RUPEES_PER_CRORE:,.0f} cr",
        ),
    ]


def _number(value: float | None) -> str:
    return "unknown" if value is None else f"{value:,.2f}"


def render_stock_detail(symbol: str, condition: Node) -> None:
    """Draw the newest values of ``symbol`` and one line per condition part (passed or not)."""
    history = ui_data.get_stock_history(symbol)
    with st.container(border=True):
        st.subheader(symbol)
        if history.empty:
            st.info("No cached history for this stock.")
            return
        last = history.iloc[-1]
        st.caption(f"{last.get('series', '')} · newest values · {last['date']}")
        facts = latest_facts(history)
        for start in range(0, len(facts), 2):
            for column, (label, text) in zip(st.columns(2), facts[start : start + 2], strict=False):
                column.metric(label, text)

        st.markdown("**Why it matched**")
        for line in ui_data.explain_match(condition, history):
            mark = ":blue[✓ pass]" if line["passed"] else ":orange[✗ fail]"
            detail = ""
            if "left" in line:
                detail = f" — {_number(line['left'])} vs {_number(line['right'])}"
            st.markdown(f"{mark} `{line['text']}`{detail}")
