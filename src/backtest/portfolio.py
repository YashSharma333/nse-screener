"""Stage B of a backtest: which candidate trades are taken, and what they earn.

``allocate`` walks the candidate trades (``find_candidates``) in entry order and takes or skips
each one: one position per stock, a limit on open positions and on total risk (heat), shares
sized by risk on the slipped fill price and capped by the cash left, costs and dividends. It
needs no prices: a trade's exit and exit price are already fixed. ``equity_curve`` then marks the
taken trades to the closes, one number per trading day.

Rules (decision 16 and the P5 plan):

* Entries fill at the open of their day. A position that exits at the OPEN of a day (a time
  exit, an exit rule, a gap through the stop or target) frees its slot, cash and stock before
  that day's entries; one that exits during the day (a stop or target inside the bar, or the
  last close of the data) frees them only for the next day.
* When several candidates arrive on one day they are taken in order of turnover on the signal
  day (highest first), then symbol A to Z.
* Position size is ``position_size`` (risk percent of equity, the fixed amount, the 25% cap) on
  the slipped fill price, then cut to the cash left. Equity for sizing is cash plus the cost of
  the open positions (book value), so sizing never needs a price after the entry.
* Heat is the risk of the open positions measured at their INITIAL stops (a trailing stop only
  lowers the true risk), as a percent of that equity.
* A dividend is credited when ``entry_date < ex_date <= exit_date``: bought before the ex-date,
  and still held on it (a sale on the ex-date still gets it). No tax is taken on dividends.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from src.strategies.costs import (
    calculate_buy_costs,
    calculate_round_trip_costs,
    calculate_sell_costs,
)
from src.strategies.risk import portfolio_heat, position_size, sizing_equity
from src.strategies.spec import PositionSizingSpec

SKIP_REASONS = ("already_open", "slots_full", "heat_limit", "no_cash", "zero_shares")
# Exits that fill at the open of their day: slot, cash and stock are free for that day's entries.
_EXITS_AT_THE_OPEN = frozenset({"time", "rule", "gap_stop", "gap_target"})

TRADE_COLUMNS = [
    "symbol",
    "series",
    "entry_date",
    "exit_date",
    "shares",
    "entry_price",
    "exit_price",
    "exit_reason",
    "gross_pnl",
    "costs",
    "entry_costs",
    "dividends",
    "net_pnl",
    "r_multiple",
    "days_held",
]


@dataclass(frozen=True)
class Portfolio:
    """The trades taken, why the others were not, and the dividends received."""

    trades: pd.DataFrame  # ``TRADE_COLUMNS``, in the order the trades were taken
    skipped: dict[str, int]  # ``SKIP_REASONS`` -> count of candidates
    dividends_total: float


@dataclass
class _Open:
    symbol: str
    shares: int
    fill: float  # the slipped buy price
    stop: float  # the initial stop
    exit_date: date
    at_open: bool
    inflow: float  # cash back when it closes: sale proceeds less costs, plus dividends


def _credited(rows: list[tuple[date, float]], entry: date, exit_: date) -> list[tuple[date, float]]:
    """The dividends (ex-date, rupees per share) of a position held from ``entry`` to ``exit_``."""
    return [(ex, amount) for ex, amount in rows if entry < ex <= exit_]


def _by_symbol(dividends: pd.DataFrame) -> dict[str, list[tuple[date, float]]]:
    rows: dict[str, list[tuple[date, float]]] = {}
    for symbol, ex_date, amount in dividends[["symbol", "ex_date", "amount"]].itertuples(
        index=False
    ):
        rows.setdefault(str(symbol), []).append((ex_date, float(amount)))
    return rows


def _fit_to_cash(price: float, shares: int, cash: float, rates: dict[str, Any]) -> int:
    """The most shares up to ``shares`` whose buy (price, slippage and fees) fits in ``cash``."""
    bps = float(rates["default_slippage_bps"])
    brokerage = float(rates["default_brokerage_per_order"])
    while shares > 0:
        costs = calculate_buy_costs(price, shares, bps, brokerage, rates)
        excess = costs.turnover + costs.total_cash_outflow - cash
        if excess <= 0:
            return shares
        shares -= max(1, int(excess // (costs.fill_price or 1.0)) + 1)
    return 0


def allocate(
    candidates: pd.DataFrame,
    *,
    sizing: PositionSizingSpec,
    rates: dict[str, Any],
    dividends: pd.DataFrame,
    capital: float,
    include_stcg: bool = False,
) -> Portfolio:
    """Take or skip each candidate trade in entry order; see the module docstring for the rules.

    ``rates`` is the resolved cost rates (``CostModelSpec.rates()``); ``dividends`` has
    ``symbol``, ``ex_date`` and ``amount``. Deterministic: the same input gives the same trades.
    """
    bps = float(rates["default_slippage_bps"])
    brokerage = float(rates["default_brokerage_per_order"])
    dp_charge = float(rates["dp_charge_per_scrip_day"])
    dividend_rows = _by_symbol(dividends)
    ordered = candidates.sort_values(
        ["entry_date", "signal_turnover", "symbol"], ascending=[True, False, True], kind="stable"
    )
    skipped = dict.fromkeys(SKIP_REASONS, 0)
    held: list[_Open] = []
    cash = float(capital)
    trades: list[tuple] = []
    dividends_total = 0.0

    for row in ordered.itertuples(index=False):
        day = row.entry_date
        # free what has exited by the open of this day
        still_open = []
        for position in held:
            if position.exit_date < day or (position.exit_date == day and position.at_open):
                cash += position.inflow
            else:
                still_open.append(position)
        held = still_open

        if any(position.symbol == row.symbol for position in held):
            skipped["already_open"] += 1
            continue
        if len(held) >= sizing.max_positions:
            skipped["slots_full"] += 1
            continue
        fill = row.entry_price * (1.0 + bps / 10000.0)
        equity = cash + sum(position.shares * position.fill for position in held)
        sizing_base = sizing_equity(
            equity=equity,
            capital=capital,
            compounding_mode=sizing.compounding_mode,
            step_ratio=sizing.step_ratio,
        )
        wanted = position_size(
            equity=sizing_base,
            risk_percent=sizing.risk_percent,
            entry_price=fill,
            stop_price=row.initial_stop,
            max_allocation_percent=sizing.max_allocation_percent,
            fixed_amount=sizing.fixed_amount,
        )
        if wanted == 0:
            skipped["zero_shares"] += 1
            continue
        shares = _fit_to_cash(row.entry_price, min(wanted, int(cash // fill)), cash, rates)
        if shares == 0:
            skipped["no_cash"] += 1
            continue
        risks = [(p.fill, p.stop, p.shares) for p in held] + [(fill, row.initial_stop, shares)]
        if portfolio_heat(risks, equity) > sizing.max_portfolio_heat_percent:
            skipped["heat_limit"] += 1
            continue

        buy = calculate_buy_costs(row.entry_price, shares, bps, brokerage, rates)
        sell = calculate_sell_costs(row.exit_price, shares, bps, brokerage, dp_charge, rates)
        trip = calculate_round_trip_costs(
            row.entry_price,
            row.exit_price,
            shares,
            slippage_bps=bps,
            brokerage_per_order=brokerage,
            dp_charge_per_scrip_day=dp_charge,
            include_stcg=include_stcg,
            rates=rates,
        )
        received = sum(
            shares * amount
            for _ex, amount in _credited(
                dividend_rows.get(str(row.symbol), []), row.entry_date, row.exit_date
            )
        )
        dividends_total += received
        profit = trip["profit_after_tax"] if include_stcg else trip["net_profit"]
        cash -= buy.turnover + buy.total_cash_outflow
        held.append(
            _Open(
                symbol=str(row.symbol),
                shares=shares,
                fill=fill,
                stop=row.initial_stop,
                exit_date=row.exit_date,
                at_open=row.exit_reason in _EXITS_AT_THE_OPEN,
                inflow=sell.turnover - sell.total_cash_outflow + received,
            )
        )
        trades.append(
            (
                str(row.symbol),
                str(row.series),
                row.entry_date,
                row.exit_date,
                shares,
                row.entry_price,
                row.exit_price,
                row.exit_reason,
                trip["gross_profit"],
                trip["total_friction"],
                round(buy.total_friction, 2),
                round(received, 2),
                round(profit + received, 2),
                row.r_multiple,
                (row.exit_date - row.entry_date).days,
            )
        )
    table = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    return Portfolio(trades=table, skipped=skipped, dividends_total=round(dividends_total, 2))


def equity_curve(
    trades: pd.DataFrame,
    closes: pd.DataFrame,
    dividends: pd.DataFrame,
    *,
    capital: float,
    dates: list[date],
) -> pd.DataFrame:
    """Equity at each close of ``dates``: capital plus realised profit, dividends received so
    far, and each open position marked to its close (less the costs of buying it).

    ``closes`` has ``symbol``, ``date`` and ``close`` for the stocks in ``trades``; a day with no
    close for a held stock carries the last close forward. A position is open at the close of
    every day from its entry up to, not including, its exit day (it is closed by then), so on
    the last day of a trade equity equals capital plus the net profit of every closed trade.
    ``cash`` is equity less the marked value of the open positions.
    """
    size = len(dates)
    position_of = {day: number for number, day in enumerate(dates)}
    realised = np.zeros(size)
    received = np.zeros(size)
    unrealised = np.zeros(size)
    marked = np.zeros(size)
    open_count = np.zeros(size, dtype=int)
    series_of = {
        str(symbol): group.set_index("date")["close"].sort_index()
        for symbol, group in closes.groupby("symbol")
    }
    dividend_rows = _by_symbol(dividends)

    for trade in trades.itertuples(index=False):
        first = position_of.get(trade.entry_date)
        if first is None:
            continue
        last = position_of.get(trade.exit_date, size)  # still open at the end of the data
        span = dates[first:last]
        known = series_of.get(trade.symbol, pd.Series(dtype=float))
        everything = sorted({*known.index, *span})
        price = known.reindex(everything).ffill().reindex(span).fillna(trade.entry_price)
        value = trade.shares * price.to_numpy(dtype=float)
        unrealised[first:last] += value - trade.shares * trade.entry_price - trade.entry_costs
        marked[first:last] += value
        open_count[first:last] += 1
        if last < size:
            realised[last] += trade.net_pnl - trade.dividends
        for ex_date, amount in _credited(
            dividend_rows.get(trade.symbol, []), trade.entry_date, trade.exit_date
        ):
            at = bisect.bisect_left(dates, ex_date)
            if at < size:
                received[at] += trade.shares * amount
    equity = capital + np.cumsum(realised) + np.cumsum(received) + unrealised
    return pd.DataFrame(
        {"date": dates, "equity": equity, "cash": equity - marked, "open_positions": open_count}
    )
