"""The scanner's results: a short summary line and the table of matches (one row per stock).

The table holds only the matches of the newest day, so it stays small whatever the condition.
Pure helpers (``apply_universe``, ``results_table``) have no Streamlit calls, for easy tests.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings

MARKET_CAP_CRORE = "Mcap (₹ cr)"
BASE_COLUMNS = {"symbol": "Symbol", "series": "Series", "close": "Close"}


def apply_universe(rows: pd.DataFrame, series: tuple[str, ...], min_crore: float) -> pd.DataFrame:
    """Keep the matches in the chosen series and at or above the minimum market cap.

    No series ticked keeps every series. A zero minimum keeps stocks without a market cap
    (NSE publishes it a few days late, and never before 2024-02-01).
    """
    if rows.empty:
        return rows
    kept = rows
    if series and "series" in kept.columns:
        kept = kept[kept["series"].isin(series)]
    if min_crore > 0 and "market_cap" in kept.columns:
        kept = kept[kept["market_cap"] >= min_crore * settings.RUPEES_PER_CRORE]
    return kept


def results_table(rows: pd.DataFrame, value_columns: list[str]) -> pd.DataFrame:
    """The columns shown: symbol, series, close, the scan's value columns, market cap in crore."""
    if rows.empty:
        return pd.DataFrame(columns=[*BASE_COLUMNS.values(), *value_columns])
    table = rows[[c for c in BASE_COLUMNS if c in rows.columns]].rename(columns=BASE_COLUMNS)
    for name in value_columns:
        table[name] = rows[name].to_numpy()
    if "market_cap" in rows.columns:
        table[MARKET_CAP_CRORE] = (rows["market_cap"] / settings.RUPEES_PER_CRORE).to_numpy()
    return table.sort_values("Symbol").reset_index(drop=True)


def render_results(result: dict, shown: pd.DataFrame) -> str | None:
    """Draw the summary and table; return the symbol of the selected row (None if none)."""
    st.subheader(f"{len(shown):,} matches")
    st.caption(
        f"{result['stocks']:,} stocks scanned in {result['seconds']:.1f} s · on {result['day']}"
    )
    if shown.empty:
        st.info("No stock matches on this day. Untick a part or widen the universe.")
        return None

    number_columns = [c for c in shown.columns if c not in ("Symbol", "Series")]
    event = st.dataframe(
        shown,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key="scan_results",
        column_config={
            name: st.column_config.NumberColumn(name, format="%.2f") for name in number_columns
        },
    )
    st.download_button(
        "Download matches (CSV)",
        data=shown.to_csv(index=False),
        file_name=f"scan_{result['day']}.csv",
        mime="text/csv",
    )
    selected = event.selection.rows if event is not None else []
    # A selection made on an earlier, longer result may point past this one: ignore it.
    if not selected or selected[0] >= len(shown):
        return None
    return str(shown.iloc[selected[0]]["Symbol"])
