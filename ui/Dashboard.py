"""
NSE Screener: the scanner page
==============================
Pick or edit a condition, run it on the newest day, see only the matching stocks, select one
for its latest values and why it matched. Read-only: it never loads or writes data.

Low memory by design (the server has 1 GB): opening the page reads only the small meta file.
The cache is read when **Run scan** is pressed, one batch of whole stocks at a time, and only
the matches are kept (``src/conditions/scan.py``).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import setup_logging

setup_logging()
logger = logging.getLogger("ui.dashboard")

import streamlit as st

from src.conditions import ConditionError
from src.conditions.scan import ScanTimeLimitError
from ui import data as ui_data
from ui.components.condition_panel import ScanRequest, render_condition_panel
from ui.components.results_view import apply_universe, render_results, results_table
from ui.components.stock_detail import render_stock_detail

REQUEST_KEY = "scan_request"


def render_header(as_of: str | None) -> None:
    """Title, the trading day of the data and a one-line hint."""
    left, right = st.columns([3, 2], vertical_alignment="bottom")
    left.title("NSE Screener")
    right.markdown(
        f"<div style='text-align:right'>Data as of <b>{as_of}</b></div>"
        if as_of
        else "<div style='text-align:right'>No data</div>",
        unsafe_allow_html=True,
    )


def render_results_area(request: ScanRequest | None) -> None:
    """The empty state before a scan; afterwards the matches and the selected stock."""
    if request is None:
        with st.container(border=True):
            st.subheader("No scan yet")
            st.write(
                "Pick a saved condition or edit one, then press **Run scan**. "
                "Nothing is read from the cache until you do."
            )
        return

    try:
        with st.spinner("Scanning every stock, one batch at a time…"):
            result = ui_data.run_scan(request.condition)
    except ScanTimeLimitError as exc:
        st.warning(str(exc), icon=":material/timer_off:")
        return
    shown = results_table(
        apply_universe(result["rows"], request.series, request.min_market_cap_crore),
        result["values"],
    )
    table_area, detail_area = st.columns([3, 2], gap="medium")
    with table_area:
        symbol = render_results(result, shown)
    with detail_area:
        if symbol:
            render_stock_detail(symbol, request.condition)
        else:
            st.caption("Select a row to see the stock's latest values and why it matched.")


def main() -> None:
    st.set_page_config(
        page_title="Scanner | NSE Screener",
        page_icon=":material/query_stats:",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    try:
        as_of = ui_data.get_data_date()
        render_header(as_of)
        if as_of is None:
            ui_data.render_uninitialized_prompt()
            return

        panel, results = st.columns([1, 2.6], gap="large")
        with panel:
            request = render_condition_panel(ui_data.saved_scans())
        if request is not None:
            st.session_state[REQUEST_KEY] = request
        with results:
            render_results_area(st.session_state.get(REQUEST_KEY))

    except ConditionError as exc:
        st.error(f"The condition cannot be evaluated: {exc}")
    except Exception:
        logger.exception("Scanner page crash")
        st.error("Something went wrong on this page. The details are in logs/screener.log.")


if __name__ == "__main__":
    main()
