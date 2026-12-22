"""Running a backtest and saving it: the run record, the files, the summary.

A run is a folder ``data/backtests/<run id>/`` with ``run.json`` (the record), ``trades.parquet``
and ``equity.parquet``. Only the command line writes them; the API reads them (decision 19).

The run id names the exact inputs: the strategy file (``spec_hash``), the RESOLVED cost rates
(``config/costs.json`` plus the strategy's overrides: ``spec_hash`` alone does not cover the
rates, issue #140), the period, capital, series and tax switch, the price file build, the code
and the indicator schema. The same inputs always give the same id and byte-identical Parquet
files; only ``started_at`` and ``seconds`` in ``run.json`` differ between two runs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import time
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.exc import SQLAlchemyError

from config import settings
from src.backtest.candidates import find_candidates
from src.backtest.dividends import Dividends, load_dividends
from src.backtest.portfolio import Portfolio, allocate, equity_curve
from src.backtest.prices import iter_price_batches, price_dates, prices_token
from src.computation.indicators import INDICATORS_SCHEMA_VERSION
from src.history.runs import code_version
from src.strategies.spec import StrategySpec

logger = logging.getLogger(__name__)

RUN_FILE = "run.json"
TRADES_FILE = "trades.parquet"
EQUITY_FILE = "equity.parquet"


@dataclass(frozen=True)
class BacktestRun:
    """The content of ``run.json``: what was run, with what, and how it went."""

    run_id: str
    strategy_name: str
    strategy_id: str  # the library file stem, or the strategy file's name
    spec_hash: str
    spec: dict[str, Any]  # the strategy as JSON
    cost_rates: dict[str, Any]  # the resolved rates (issue #140)
    params: dict[str, Any]  # start, end, capital, series (None: every series), include_stcg
    data_date: str  # the newest price date the run could see
    prices_token: str
    code_version: str
    indicators_schema_version: int
    survivorship_biased: bool  # always true: there is no per-date tradable universe yet
    signals: int
    skipped: dict[str, int]  # why signals gave no trade, both stages
    dividends_unparsed: int
    dividends_ignored: int
    summary: dict[str, Any]
    started_at: str
    seconds: float
    dividends_absorbed: int = 0


@dataclass(frozen=True)
class RunOutput:
    """A finished run: its record, the portfolio (trades) and the daily equity."""

    run: BacktestRun
    portfolio: Portfolio
    equity: pd.DataFrame


def _max_streaks(pnl_values: pd.Series) -> tuple[int, int]:
    """Longest consecutive winning and losing trade streaks (0.0 resets both)."""
    max_win = max_loss = cur_win = cur_loss = 0
    for pnl in pnl_values:
        if pnl > 0:
            cur_win += 1
            cur_loss = 0
            max_win = max(max_win, cur_win)
        elif pnl < 0:
            cur_loss += 1
            cur_win = 0
            max_loss = max(max_loss, cur_loss)
        else:
            cur_win = cur_loss = 0
    return max_win, max_loss


def _mean_or_zero(series: pd.Series) -> float:
    return round(float(series.mean()), 2) if len(series) else 0.0


def _compute_27_metrics(
    trades: pd.DataFrame, equity: pd.DataFrame, capital: float
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute the 12 Overall Metrics and 15 Performance Averages for a backtest run."""
    count = len(trades)
    final = float(equity["equity"].iloc[-1]) if len(equity) else float(capital)
    net_total = float(trades["net_pnl"].sum()) if count else 0.0
    total_return_pct = (final - capital) / capital * 100.0 if capital > 0 else 0.0
    if len(equity):
        peak = equity["equity"].cummax()
        dd_rs_series = peak - equity["equity"]
        max_dd_rs = float(dd_rs_series.max())
        max_dd_pct = float((dd_rs_series / peak).max() * 100.0)
        peak_pnl = float((peak - capital).max())
    else:
        max_dd_rs = 0.0
        max_dd_pct = 0.0
        peak_pnl = 0.0

    if count:
        pnl = trades["net_pnl"]
        winners = trades[pnl > 0]
        losers = trades[pnl < 0]
        non_winners = trades[pnl <= 0]
        win_count = len(winners)
        loss_count = len(losers)
        win_rate_pct = round(win_count / count * 100.0, 2)
        expectancy_rs = round(net_total / count, 2)
        max_win_streak, max_loss_streak = _max_streaks(pnl)

        avg_winner_rs = _mean_or_zero(winners["net_pnl"])
        avg_loser_rs = _mean_or_zero(losers["net_pnl"])
        gross_wins = float(winners["net_pnl"].sum()) if win_count else 0.0
        gross_losses = abs(float(losers["net_pnl"].sum())) if loss_count else 0.0
        payoff_ratio = round(abs(avg_winner_rs / avg_loser_rs), 2) if avg_loser_rs != 0 else None
        profit_factor = round(gross_wins / gross_losses, 2) if gross_losses > 0 else None

        if {"entry_price", "shares"} <= set(trades.columns):
            notional = (trades["entry_price"] * trades["shares"]).replace(0, pd.NA)
            trade_pct = (trades["net_pnl"] / notional * 100.0).astype(float)
            avg_winner_pct = _mean_or_zero(trade_pct[pnl > 0].dropna())
            avg_loser_pct = _mean_or_zero(trade_pct[pnl < 0].dropna())
        else:
            avg_winner_pct = 0.0
            avg_loser_pct = 0.0

        if {"entry_price", "initial_stop", "shares"} <= set(trades.columns):
            risk_per_share = (trades["entry_price"] - trades["initial_stop"]).clip(lower=0.0)
            init_risk_rs = risk_per_share * trades["shares"]
            init_risk_pct = (
                risk_per_share / trades["entry_price"].replace(0, pd.NA) * 100.0
            ).astype(float)
            avg_init_risk_rs: float | None = _mean_or_zero(init_risk_rs)
            avg_init_risk_pct: float | None = _mean_or_zero(init_risk_pct.dropna())
        else:
            avg_init_risk_rs = None
            avg_init_risk_pct = None

        avg_holding_all = _mean_or_zero(trades["days_held"])
        avg_holding_win = _mean_or_zero(winners["days_held"])
        avg_holding_loss = _mean_or_zero(losers["days_held"])

        expectancy_r = _mean_or_zero(trades["r_multiple"])
        avg_r_win = _mean_or_zero(winners["r_multiple"])
        avg_r_loss = _mean_or_zero(non_winners["r_multiple"])
        avg_rr_win = _mean_or_zero(winners.loc[winners["r_multiple"] > 0, "r_multiple"])
    else:
        win_count = loss_count = 0
        win_rate_pct = expectancy_rs = 0.0
        max_win_streak = max_loss_streak = 0
        avg_winner_rs = avg_loser_rs = avg_winner_pct = avg_loser_pct = 0.0
        payoff_ratio = profit_factor = None
        avg_holding_all = avg_holding_win = avg_holding_loss = 0.0
        avg_init_risk_rs = avg_init_risk_pct = None
        expectancy_r = avg_r_win = avg_r_loss = avg_rr_win = 0.0

    overall = {
        "total_trades": count,
        "winning_trades": win_count,
        "losing_trades": loss_count,
        "win_rate_pct": win_rate_pct,
        "total_net_pnl": round(net_total, 2),
        "total_return_on_capital_pct": round(total_return_pct, 2),
        "expectancy_per_trade": expectancy_rs,
        "max_winning_streak": max_win_streak,
        "max_losing_streak": max_loss_streak,
        "peak_pnl": round(peak_pnl, 2),
        "max_drawdown_rs": round(max_dd_rs, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
    }
    averages = {
        "avg_winner_pct": avg_winner_pct,
        "avg_winner_rs": avg_winner_rs,
        "avg_loser_pct": avg_loser_pct,
        "avg_loser_rs": avg_loser_rs,
        "payoff_ratio": payoff_ratio,
        "avg_realized_rr_winners": avg_rr_win,
        "avg_holding_days_all": avg_holding_all,
        "avg_holding_days_winners": avg_holding_win,
        "avg_holding_days_losers": avg_holding_loss,
        "profit_factor": profit_factor,
        "avg_initial_risk_rs": avg_init_risk_rs,
        "avg_initial_risk_pct": avg_init_risk_pct,
        "expectancy_r": expectancy_r,
        "avg_realized_r_winners": avg_r_win,
        "avg_realized_r_losers": avg_r_loss,
    }
    return overall, averages


def summarize(trades: pd.DataFrame, equity: pd.DataFrame, capital: float) -> dict[str, Any]:
    """Summary numbers for a run, including all 27 overall and performance-average metrics.

    ``total_return_pct`` is the change of equity; ``price_return_pct`` is the same without the
    dividends, so the two differ by what dividends added. ``max_drawdown_pct`` is the largest
    fall from a peak of the equity curve, as a positive percent.
    """
    final = float(equity["equity"].iloc[-1]) if len(equity) else float(capital)
    total = (final - capital) / capital * 100.0
    peak = equity["equity"].cummax() if len(equity) else pd.Series(dtype=float)
    drawdown = float(((peak - equity["equity"]) / peak).max() * 100.0) if len(equity) else 0.0
    count = len(trades)
    dividends = float(trades["dividends"].sum()) if count else 0.0
    overall, averages = _compute_27_metrics(trades, equity, capital)
    return {
        "trades": count,
        "wins": int((trades["net_pnl"] > 0).sum()) if count else 0,
        "win_rate": round(float((trades["net_pnl"] > 0).mean() * 100.0), 2) if count else 0.0,
        "gross_pnl": round(float(trades["gross_pnl"].sum()), 2) if count else 0.0,
        "costs": round(float(trades["costs"].sum()), 2) if count else 0.0,
        "dividends": round(dividends, 2),
        "net_pnl": round(float(trades["net_pnl"].sum()), 2) if count else 0.0,
        "price_return_pct": round(total - dividends / capital * 100.0, 2),
        "total_return_pct": round(total, 2),
        "max_drawdown_pct": round(drawdown, 2),
        "avg_r": round(float(trades["r_multiple"].mean()), 2) if count else 0.0,
        "avg_days_held": round(float(trades["days_held"].mean()), 2) if count else 0.0,
        "final_equity": round(final, 2),
        "overall_metrics": overall,
        "performance_averages": averages,
    }


def _closes_of_taken_trades(trades: pd.DataFrame, end: date) -> pd.DataFrame:
    """The closes the equity curve needs: only the taken trades' stocks, only their holding days."""
    if trades.empty:
        return pd.DataFrame(columns=["symbol", "date", "close"])
    first, last = trades["entry_date"].min(), trades["exit_date"].max()
    parts = []
    for batch in iter_price_batches(
        columns=["symbol", "date", "close"], symbols=sorted(trades["symbol"].unique()), until=end
    ):
        parts.append(batch[(batch["date"] >= first) & (batch["date"] <= last)])
    return (
        pd.concat(parts, ignore_index=True)
        if parts
        else pd.DataFrame(columns=["symbol", "date", "close"])
    )


def _run_id(parts: list[Any]) -> str:
    text = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def run_backtest(
    spec: StrategySpec,
    *,
    strategy_id: str,
    start: date | None = None,
    end: date | None = None,
    capital: float | None = None,
    series: tuple[str, ...] | None = None,
    include_stcg: bool = False,
    include_dividends: bool = True,
    dividends: Dividends | None = None,
    now: datetime | None = None,
) -> RunOutput:
    """Run ``spec`` over the price file and return the record, the trades and the equity.

    ``start`` defaults to the ``BACKTEST_WARMUP_BARS``-th trading day of the price file (the
    first day a 252-day indicator exists; the file's first day when it is shorter), ``end`` to
    its last day. ``dividends`` defaults to ``load_dividends()`` (the one database read).
    Raises ``BacktestPricesMissingError`` (no price file), ``RuntimeError`` (no cost rates, or
    the dividends cannot be read), ``ValueError`` (a condition that matches too often) and
    ``ConditionError`` (a bad condition).
    """
    clock = time.perf_counter()
    started = (now or datetime.now(UTC)).astimezone(UTC)
    amount = float(settings.BACKTEST_DEFAULT_CAPITAL if capital is None else capital)
    rates = spec.costs.rates()  # raises RuntimeError without config/costs.json
    dates = price_dates()
    warmup = settings.BACKTEST_WARMUP_BARS
    first = start or (dates[warmup] if len(dates) > warmup else dates[0])
    last = end or dates[-1]
    if first > last:
        raise ValueError(f"the start {first} is after the end {last}")
    if not include_dividends:
        dividends = Dividends(
            rows=pd.DataFrame(columns=["symbol", "ex_date", "amount"]),
            unparsed=0,
            ignored=0,
            absorbed=0,
        )
    elif dividends is None:
        try:
            dividends = load_dividends()
        except SQLAlchemyError as exc:
            raise RuntimeError(f"could not read the dividends from the database: {exc}") from exc

    found = find_candidates(spec, start=first, end=last, series=series)
    partial_fraction = (
        spec.exit.partial_exit.exit_fraction if spec.exit.partial_exit is not None else None
    )
    portfolio = allocate(
        found.rows,
        sizing=spec.sizing,
        rates=rates,
        dividends=dividends.rows,
        capital=amount,
        include_stcg=include_stcg,
        partial_exit_fraction=partial_fraction,
    )
    closes = _closes_of_taken_trades(portfolio.trades, last)
    period = [day for day in dates if first <= day <= last]
    equity = equity_curve(portfolio.trades, closes, dividends.rows, capital=amount, dates=period)
    params = {
        "start": first.isoformat(),
        "end": last.isoformat(),
        "capital": amount,
        "series": None if series is None else list(series),
        "include_stcg": include_stcg,
        "include_dividends": include_dividends,
    }
    token = prices_token()
    version = code_version()
    data_date = min(last, dates[-1]).isoformat()
    run = BacktestRun(
        run_id=_run_id(
            [spec.spec_hash, rates, params, data_date, token, version, INDICATORS_SCHEMA_VERSION]
        ),
        strategy_name=spec.name,
        strategy_id=strategy_id,
        spec_hash=spec.spec_hash,
        spec=spec.model_dump(mode="json"),
        cost_rates=rates,
        params=params,
        data_date=data_date,
        prices_token=token,
        code_version=version,
        indicators_schema_version=INDICATORS_SCHEMA_VERSION,
        survivorship_biased=True,
        signals=found.signals,
        skipped={**found.skipped, **portfolio.skipped},
        dividends_unparsed=dividends.unparsed,
        dividends_ignored=dividends.ignored,
        dividends_absorbed=dividends.absorbed,
        summary=summarize(portfolio.trades, equity, amount),
        started_at=started.isoformat(),
        seconds=round(time.perf_counter() - clock, 2),
    )
    return RunOutput(run=run, portfolio=portfolio, equity=equity)


def write_run(output: RunOutput, backtests_dir: Path | None = None) -> Path:
    """Save the run as a folder (a temp folder first, then a rename); an old folder of the same
    run id is replaced. Returns the folder."""
    base = backtests_dir or settings.BACKTESTS_DIR
    base.mkdir(parents=True, exist_ok=True)
    final = base / output.run.run_id
    work = base / f".tmp-{output.run.run_id}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    (work / RUN_FILE).write_text(
        json.dumps(asdict(output.run), indent=2, sort_keys=True), encoding="utf-8"
    )
    output.portfolio.trades.to_parquet(work / TRADES_FILE, index=False, engine="pyarrow")
    output.equity.to_parquet(work / EQUITY_FILE, index=False, engine="pyarrow")
    shutil.rmtree(final, ignore_errors=True)
    work.rename(final)
    return final


def read_run(run_id: str, backtests_dir: Path | None = None) -> BacktestRun:
    path = (backtests_dir or settings.BACKTESTS_DIR) / run_id / RUN_FILE
    if not path.exists():
        raise FileNotFoundError(f"no backtest run {run_id!r} in {path.parent.parent}")
    return BacktestRun(**json.loads(path.read_text(encoding="utf-8")))


def list_runs(backtests_dir: Path | None = None) -> list[BacktestRun]:
    """Every readable run, newest first. A broken folder is skipped with a warning."""
    base = backtests_dir or settings.BACKTESTS_DIR
    if not base.exists():
        return []
    runs = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        try:
            runs.append(BacktestRun(**json.loads((folder / RUN_FILE).read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Skipping backtest folder %s: %s", folder.name, exc)
    return sorted(runs, key=lambda run: run.started_at, reverse=True)


__all__ = [
    "BacktestRun",
    "RunOutput",
    "list_runs",
    "read_run",
    "run_backtest",
    "summarize",
    "write_run",
]
