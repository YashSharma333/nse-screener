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
    "initial_stop",
    "partial_shares",
    "partial_exit_date",
    "partial_exit_price",
    "partial_exit_reason",
    "partial_pnl",
    "remaining_pnl",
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
    inflow: float  # cash back when remaining closes: sale proceeds less costs, plus dividends
    partial_date: date | None = None
    partial_inflow: float = 0.0
    partial_released: bool = False


@dataclass(frozen=True)
class _Settlement:
    gross_pnl: float
    total_friction: float
    entry_costs: float
    dividends: float
    net_pnl: float
    r_multiple: float
    partial_shares: int
    partial_exit_date: date | None
    partial_exit_price: float | None
    partial_exit_reason: str | None
    partial_pnl: float
    remaining_pnl: float
    buy_outflow: float
    partial_inflow: float
    final_inflow: float


def _settle_trade(
    row: Any,
    shares: int,
    *,
    partial_exit_fraction: float | None,
    rates: dict[str, Any],
    symbol_dividends: list[tuple[date, float]],
    include_stcg: bool,
) -> _Settlement:
    """Compute multi-leg costs, dividends, and P&L across buy, partial sell, and final sell."""
    bps = float(rates["default_slippage_bps"])
    brokerage = float(rates["default_brokerage_per_order"])
    dp_charge = float(rates["dp_charge_per_scrip_day"])
    buy = calculate_buy_costs(row.entry_price, shares, bps, brokerage, rates)
    raw_partial_date = getattr(row, "partial_exit_date", None)
    has_partial = (
        raw_partial_date is not None
        and not pd.isna(raw_partial_date)
        and partial_exit_fraction is not None
        and 0 < partial_exit_fraction < 1
        and shares >= 2
    )

    if not has_partial:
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
            for _ex, amount in _credited(symbol_dividends, row.entry_date, row.exit_date)
        )
        profit = trip["profit_after_tax"] if include_stcg else trip["net_profit"]
        return _Settlement(
            gross_pnl=trip["gross_profit"],
            total_friction=trip["total_friction"],
            entry_costs=round(buy.total_friction, 2),
            dividends=round(received, 2),
            net_pnl=round(profit + received, 2),
            r_multiple=row.r_multiple,
            partial_shares=0,
            partial_exit_date=None,
            partial_exit_price=None,
            partial_exit_reason=None,
            partial_pnl=0.0,
            remaining_pnl=round(profit, 2),
            buy_outflow=buy.turnover + buy.total_cash_outflow,
            partial_inflow=0.0,
            final_inflow=sell.turnover - sell.total_cash_outflow + received,
        )

    partial_date: date = raw_partial_date
    partial_price = float(row.partial_exit_price)
    partial_reason = str(row.partial_exit_reason)
    partial_shares = max(1, min(shares - 1, int(shares * partial_exit_fraction)))
    remaining_shares = shares - partial_shares

    partial_sell = calculate_sell_costs(
        partial_price, partial_shares, bps, brokerage, dp_charge, rates
    )
    # DP is charged once per scrip per sell day; same-day final leg skips the second DP fee.
    dp_final = 0.0 if partial_date == row.exit_date else dp_charge
    final_sell = calculate_sell_costs(
        row.exit_price, remaining_shares, bps, brokerage, dp_final, rates
    )

    ratio = partial_shares / shares
    buy_turnover_partial = buy.turnover * ratio
    buy_fee_partial = buy.total_cash_outflow * ratio
    buy_turnover_rem = buy.turnover - buy_turnover_partial
    buy_fee_rem = buy.total_cash_outflow - buy_fee_partial

    partial_pnl = round(
        (partial_sell.turnover - buy_turnover_partial)
        - (buy_fee_partial + partial_sell.total_cash_outflow),
        2,
    )
    remaining_pnl = round(
        (final_sell.turnover - buy_turnover_rem) - (buy_fee_rem + final_sell.total_cash_outflow),
        2,
    )
    gross_pnl = round(
        (partial_price - row.entry_price) * partial_shares
        + (row.exit_price - row.entry_price) * remaining_shares,
        2,
    )
    total_friction = round(
        buy.total_friction + partial_sell.total_friction + final_sell.total_friction, 2
    )
    net_before_tax = round(partial_pnl + remaining_pnl, 2)
    stcg_tax = (
        round(net_before_tax * float(rates["stcg_tax_rate"]), 2)
        if include_stcg and net_before_tax > 0
        else 0.0
    )
    profit = round(net_before_tax - stcg_tax, 2)
    div_partial = sum(
        partial_shares * amount
        for _ex, amount in _credited(symbol_dividends, row.entry_date, partial_date)
    )
    div_rem = sum(
        remaining_shares * amount
        for _ex, amount in _credited(symbol_dividends, row.entry_date, row.exit_date)
    )
    received = round(div_partial + div_rem, 2)
    initial_risk = shares * (row.entry_price - row.initial_stop)
    realized_r = (
        round(
            (
                partial_shares * (partial_price - row.entry_price)
                + remaining_shares * (row.exit_price - row.entry_price)
            )
            / initial_risk,
            2,
        )
        if initial_risk > 0
        else row.r_multiple
    )
    return _Settlement(
        gross_pnl=gross_pnl,
        total_friction=total_friction,
        entry_costs=round(buy.total_friction, 2),
        dividends=received,
        net_pnl=round(profit + received, 2),
        r_multiple=realized_r,
        partial_shares=partial_shares,
        partial_exit_date=partial_date,
        partial_exit_price=partial_price,
        partial_exit_reason=partial_reason,
        partial_pnl=partial_pnl,
        remaining_pnl=remaining_pnl,
        buy_outflow=buy.turnover + buy.total_cash_outflow,
        partial_inflow=partial_sell.turnover - partial_sell.total_cash_outflow + div_partial,
        final_inflow=final_sell.turnover - final_sell.total_cash_outflow + div_rem,
    )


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
    partial_exit_fraction: float | None = None,
) -> Portfolio:
    """Take or skip each candidate trade in entry order; see the module docstring for the rules.

    ``rates`` is the resolved cost rates (``CostModelSpec.rates()``); ``dividends`` has
    ``symbol``, ``ex_date`` and ``amount``. Deterministic: the same input gives the same trades.
    """
    bps = float(rates["default_slippage_bps"])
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
        # free what has exited by the open of this day (including completed partial exits)
        still_open = []
        for position in held:
            if position.exit_date < day or (position.exit_date == day and position.at_open):
                if position.partial_date is not None and not position.partial_released:
                    cash += position.partial_inflow
                cash += position.inflow
            else:
                if (
                    position.partial_date is not None
                    and not position.partial_released
                    and position.partial_date < day
                ):
                    cash += position.partial_inflow
                    position.partial_released = True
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

        settled = _settle_trade(
            row,
            shares,
            partial_exit_fraction=partial_exit_fraction,
            rates=rates,
            symbol_dividends=dividend_rows.get(str(row.symbol), []),
            include_stcg=include_stcg,
        )
        dividends_total += settled.dividends
        cash -= settled.buy_outflow
        held.append(
            _Open(
                symbol=str(row.symbol),
                shares=shares,
                fill=fill,
                stop=row.initial_stop,
                exit_date=row.exit_date,
                at_open=row.exit_reason in _EXITS_AT_THE_OPEN,
                inflow=settled.final_inflow,
                partial_date=settled.partial_exit_date,
                partial_inflow=settled.partial_inflow,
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
                settled.gross_pnl,
                settled.total_friction,
                settled.entry_costs,
                settled.dividends,
                settled.net_pnl,
                settled.r_multiple,
                (row.exit_date - row.entry_date).days,
                row.initial_stop,
                settled.partial_shares,
                settled.partial_exit_date,
                settled.partial_exit_price,
                settled.partial_exit_reason,
                settled.partial_pnl,
                settled.remaining_pnl,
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
        price_arr = price.to_numpy(dtype=float)
        partial_shares = int(getattr(trade, "partial_shares", 0) or 0)
        raw_partial_date = getattr(trade, "partial_exit_date", None)
        if partial_shares > 0 and raw_partial_date is not None and not pd.isna(raw_partial_date):
            split_at = bisect.bisect_left(dates, raw_partial_date)
            mid = min(max(split_at, first), last)
            remaining_shares = trade.shares - partial_shares
            if mid > first:
                val1 = trade.shares * price_arr[: mid - first]
                unrealised[first:mid] += val1 - trade.shares * trade.entry_price - trade.entry_costs
                marked[first:mid] += val1
            if last > mid:
                rem_ratio = remaining_shares / trade.shares
                val2 = remaining_shares * price_arr[mid - first :]
                unrealised[mid:last] += (
                    val2 - remaining_shares * trade.entry_price - trade.entry_costs * rem_ratio
                )
                marked[mid:last] += val2
            if mid < size:
                realised[mid] += float(trade.partial_pnl)
            if last < size:
                realised[last] += float(trade.remaining_pnl)
            open_count[first:last] += 1
            for ex_date, amount in _credited(
                dividend_rows.get(trade.symbol, []), trade.entry_date, trade.exit_date
            ):
                at = bisect.bisect_left(dates, ex_date)
                if at < size:
                    div_shares = trade.shares if ex_date <= raw_partial_date else remaining_shares
                    received[at] += div_shares * amount
            continue

        value = trade.shares * price_arr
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
