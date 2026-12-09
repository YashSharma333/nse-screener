"""
Interactive Technical Stock Inspector & Candlestick Chart
=========================================================
Production-grade financial charting component for deep-dive technical analysis.
Provides candlestick price action, moving average overlays, volume expansion bars,
and RSI oscillator telemetry.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from src.computation.indicators.price_helpers import pct_diff, ratio
from src.computation.indicators.resolver import ind

# The indicator columns the inspector draws or shows; all of them are saved in the cache.
EMA_20 = ind("ema", length=20)
SMA_50 = ind("sma", length=50)
SMA_200 = ind("sma", length=200)
VOLUME_AVERAGE_20 = ind("sma", source="volume", length=20)
RSI_14 = ind("rsi", length=14).column
PRIOR_HIGH_252 = ind("window", source="high", length=252, stat="max", days_ago=1).column
PRIOR_VOLUME_AVERAGE = ind("sma", source="volume", length=20, days_ago=1).column
INSPECTOR_INDICATORS = [
    EMA_20,
    SMA_50,
    SMA_200,
    VOLUME_AVERAGE_20,
    ind("rsi", length=14),
    ind("window", source="high", length=252, stat="max", days_ago=1),
]


def add_derived_columns(table: pd.DataFrame) -> pd.DataFrame:
    """Add ``pct_from_52w_high`` and ``vol_multiple`` from columns the table already has.

    Both compare today with YESTERDAY's value (the same rule the strategies use): the close
    against the prior-day 252-day high, and the volume against the prior-day 20-day average.
    A table without the needed columns is returned unchanged.
    """
    table = table.copy()
    if {"close", PRIOR_HIGH_252}.issubset(table.columns):
        table["pct_from_52w_high"] = pct_diff(table["close"], table[PRIOR_HIGH_252])
    if {"volume", PRIOR_VOLUME_AVERAGE}.issubset(table.columns):
        table["vol_multiple"] = ratio(table["volume"], table[PRIOR_VOLUME_AVERAGE])
    return table


def render_stock_inspector(
    df_with_indicators: pd.DataFrame,
    default_symbol: str | None = None,
    key_prefix: str = "inspector",
    symbols: Sequence[str] | None = None,
) -> None:
    """Renders interactive candlestick, volume, and momentum charts for a chosen equity.

    ``symbols`` limits (and orders) the ticker list, e.g. to the stocks a scan returned.
    Without it every symbol in ``df_with_indicators`` is offered.
    """
    if symbols is not None:
        all_symbols = list(symbols)
        if not all_symbols:
            st.markdown("### 🔍 Technical Stock Inspector")
            st.info("No stocks to inspect: no stocks match the current filters.")
            return
    elif df_with_indicators.empty or "symbol" not in df_with_indicators.columns:
        return
    else:
        all_symbols = sorted(df_with_indicators["symbol"].unique().tolist())
    if not all_symbols:
        return

    default_idx = 0
    if default_symbol and default_symbol in all_symbols:
        default_idx = all_symbols.index(default_symbol)

    st.markdown("### 🔍 Technical Stock Inspector")

    col_sel, col_lookback = st.columns([3, 1])
    with col_sel:
        selected_symbol = st.selectbox(
            "Select Ticker for Technical Deep Dive",
            options=all_symbols,
            index=default_idx,
            key=f"{key_prefix}_stock_select",
            help="Choose an equity to inspect candlestick action, MAs, volume, and RSI.",
        )
    with col_lookback:
        lookback_days = st.selectbox(
            "Lookback Window",
            options=[60, 120, 180, 252, 500],
            index=3,
            format_func=lambda x: f"{x} Sessions",
            key=f"{key_prefix}_lookback",
        )

    # Fetch data for chosen symbol on-demand via PyArrow projection (G9)
    try:
        from ui.data import get_symbol_indicators

        stock_df = get_symbol_indicators(selected_symbol, INSPECTOR_INDICATORS)
    except Exception:
        stock_df = pd.DataFrame()

    if stock_df.empty:
        stock_df = df_with_indicators[df_with_indicators["symbol"] == selected_symbol].copy()
    if stock_df.empty:
        st.warning(f"No historical records found for {selected_symbol}.")
        return

    stock_df = add_derived_columns(stock_df.sort_values(by="date"))
    if len(stock_df) > lookback_days:
        stock_df = stock_df.iloc[-lookback_days:]

    # Missing columns mean an old cache: fail loudly instead of inventing values.
    needed = [VOLUME_AVERAGE_20.column, RSI_14, "pct_from_52w_high"]
    missing = [c for c in needed if c not in stock_df.columns]
    if missing:
        st.error(
            f"Column(s) {', '.join(missing)} missing: run `python run_pipeline.py --refresh-cache`."
        )
        return

    latest = stock_df.iloc[-1]
    prev_close = stock_df.iloc[-2]["close"] if len(stock_df) > 1 else latest["close"]
    daily_change = ((latest["close"] - prev_close) / prev_close) * 100.0

    # Quick metric tiles
    m1, m2, m3, m4, m5 = st.columns(5)
    with m1:
        st.metric(
            label="Current Close",
            value=f"₹{latest['close']:,.2f}",
            delta=f"{daily_change:+.2f}%",
        )
    with m2:
        # today's volume against the 20-day average as of yesterday (the strategies' volume rule)
        yesterday_average = (
            stock_df.iloc[-2][VOLUME_AVERAGE_20.column]
            if len(stock_df) > 1
            else latest[VOLUME_AVERAGE_20.column]
        )
        vol_multiple = latest["volume"] / yesterday_average
        st.metric(
            label="Volume Multiple",
            value=f"{vol_multiple:.2f}x",
            delta="Breakout" if vol_multiple >= 1.5 else "Normal",
            delta_color="normal" if vol_multiple >= 1.5 else "off",
        )
    with m3:
        rsi_val = latest[RSI_14]
        rsi_status = "Overbought" if rsi_val >= 70 else ("Oversold" if rsi_val <= 30 else "Neutral")
        st.metric(label="RSI (14)", value=f"{rsi_val:.1f}", delta=rsi_status, delta_color="off")
    with m4:
        dist_52w = latest["pct_from_52w_high"]
        st.metric(label="Distance from 52W High", value=f"{dist_52w:+.1f}%")
    with m5:
        # Last known market cap in the window (the newest session may not have one yet).
        known_caps = stock_df["market_cap"].dropna() if "market_cap" in stock_df.columns else []
        mcap_cr = known_caps.iloc[-1] / 1e7 if len(known_caps) else None
        st.metric(
            label="Market Cap",
            value=f"₹{mcap_cr:,.0f} Cr" if mcap_cr else "—",
            help="Last known market cap. NSE publishes it a few days after the price.",
        )

    # Construct Plotly Chart: Panel 1 = Candlestick + MAs, Panel 2 = Volume, Panel 3 = RSI
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.58, 0.22, 0.20],
        subplot_titles=(f"{selected_symbol} Price & MA Stack", "Volume & 20D SMA", "RSI (14)"),
    )

    # 1. Candlestick
    fig.add_trace(
        go.Candlestick(
            x=stock_df["date"],
            open=stock_df["open"],
            high=stock_df["high"],
            low=stock_df["low"],
            close=stock_df["close"],
            name="OHLC",
            increasing_line_color="#10b981",
            decreasing_line_color="#f43f5e",
        ),
        row=1,
        col=1,
    )

    # Overlays: EMA 20, SMA 50, SMA 200
    if EMA_20.column in stock_df.columns:
        fig.add_trace(
            go.Scatter(
                x=stock_df["date"],
                y=stock_df[EMA_20.column],
                name="EMA 20",
                line={"color": "#00f0ff", "width": 1.5},
            ),
            row=1,
            col=1,
        )
    if SMA_50.column in stock_df.columns:
        fig.add_trace(
            go.Scatter(
                x=stock_df["date"],
                y=stock_df[SMA_50.column],
                name="SMA 50",
                line={"color": "#fbbf24", "width": 1.5},
            ),
            row=1,
            col=1,
        )
    if SMA_200.column in stock_df.columns:
        fig.add_trace(
            go.Scatter(
                x=stock_df["date"],
                y=stock_df[SMA_200.column],
                name="SMA 200",
                line={"color": "#a855f7", "width": 1.5},
            ),
            row=1,
            col=1,
        )

    # 2. Volume Bars
    vol_colors = [
        "#10b981" if c >= o else "#f43f5e"
        for c, o in zip(stock_df["close"], stock_df["open"], strict=False)
    ]
    fig.add_trace(
        go.Bar(
            x=stock_df["date"],
            y=stock_df["volume"],
            name="Volume",
            marker_color=vol_colors,
        ),
        row=2,
        col=1,
    )
    if VOLUME_AVERAGE_20.column in stock_df.columns:
        fig.add_trace(
            go.Scatter(
                x=stock_df["date"],
                y=stock_df[VOLUME_AVERAGE_20.column],
                name="Vol SMA 20",
                line={"color": "#f59e0b", "width": 1.5},
            ),
            row=2,
            col=1,
        )

    # 3. RSI
    if RSI_14 in stock_df.columns:
        fig.add_trace(
            go.Scatter(
                x=stock_df["date"],
                y=stock_df[RSI_14],
                name="RSI (14)",
                line={"color": "#38bdf8", "width": 1.5},
            ),
            row=3,
            col=1,
        )
        # Reference thresholds at 70 and 30
        fig.add_hline(y=70, line_dash="dash", line_color="rgba(244, 63, 94, 0.6)", row=3, col=1)
        fig.add_hline(y=30, line_dash="dash", line_color="rgba(16, 185, 129, 0.6)", row=3, col=1)

    fig.update_layout(
        template="plotly_dark",
        height=620,
        margin={"l": 30, "r": 30, "t": 40, "b": 20},
        xaxis_rangeslider_visible=False,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
            "font": {"size": 10},
        },
        paper_bgcolor="#0b0f17",
        plot_bgcolor="#0e1422",
    )
    fig.update_xaxes(showgrid=True, gridcolor="#1e293b")
    fig.update_yaxes(showgrid=True, gridcolor="#1e293b")

    st.plotly_chart(fig, width="stretch")
