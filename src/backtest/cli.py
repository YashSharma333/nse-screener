"""Command line for backtests.

    python -m src.backtest.cli run <strategy .json | library id> [--start D] [--end D]
                                    [--capital N] [--series EQ,BE] [--stcg] [--no-dividends]
    python -m src.backtest.cli list
    python -m src.backtest.cli show <run id>

``run`` backtests a strategy over the ten-year price file (``run_pipeline.py --backtest-prices``)
and saves the run under ``data/backtests/<run id>/``; ``list`` and ``show`` read saved runs.
Exit code 0 is success, 2 a bad request (an unknown strategy or run, a bad date or number, no
price file, no cost rates, a condition that matches too often).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from config import settings
from src.backtest.prices import BacktestPricesMissingError
from src.backtest.results import (
    BacktestRun,
    list_runs,
    read_run,
    run_backtest,
    write_run,
)
from src.conditions.nodes import ConditionError
from src.strategies.library import read_library
from src.strategies.spec import StrategySpec


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def _strategy(name: str) -> tuple[StrategySpec, str]:
    """The strategy at path ``name``, else the library file whose name (without .json) is it."""
    path = Path(name)
    if path.is_file():
        try:
            return StrategySpec.from_json(path), path.stem
        except (OSError, ValueError, ValidationError) as error:
            raise ValueError(f"{path} is not a valid strategy: {error}") from error
    for stem, spec in read_library(Path(settings.STRATEGY_LIBRARY_DIR)):
        if stem == name:
            return spec, stem
    raise ValueError(f"no strategy file {name!r} and no library strategy with that id")


def _date(text: str, option: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ValueError(f"{option} must be a date like 2024-01-31, got {text!r}") from error


def _series(text: str) -> tuple[str, ...]:
    codes = tuple(dict.fromkeys(part.strip().upper() for part in text.split(",") if part.strip()))
    unknown = [code for code in codes if code not in settings.SERIES_LABELS]
    if not codes or unknown:
        known = ", ".join(settings.SERIES_LABELS)
        raise ValueError(f"--series must list known codes ({known}), got {text!r}")
    return codes


def _summary_lines(run: BacktestRun) -> list[str]:
    s = run.summary
    return [
        f"trades {s['trades']}, win rate {s['win_rate']}%, avg R {s['avg_r']}, "
        f"avg days held {s['avg_days_held']}",
        f"total return {s['total_return_pct']}% (price {s['price_return_pct']}%, "
        f"dividends {s['dividends']:,.2f}), max drawdown {s['max_drawdown_pct']}%",
        f"net profit {s['net_pnl']:,.2f} after costs {s['costs']:,.2f}; "
        f"final equity {s['final_equity']:,.2f}",
    ]


def _run(args: argparse.Namespace) -> int:
    try:
        spec, strategy_id = _strategy(args.strategy)
        start = None if args.start is None else _date(args.start, "--start")
        end = None if args.end is None else _date(args.end, "--end")
        if args.capital is not None and args.capital <= 0:
            raise ValueError("--capital must be above zero")
        series = None if args.series is None else _series(args.series)
        output = run_backtest(
            spec,
            strategy_id=strategy_id,
            start=start,
            end=end,
            capital=args.capital,
            series=series,
            include_stcg=args.stcg,
            include_dividends=not args.no_dividends,
        )
    except (ValueError, ConditionError, RuntimeError, BacktestPricesMissingError) as error:
        return _fail(str(error))
    folder = write_run(output)
    run = output.run
    print(f"run {run.run_id}: {run.strategy_name} ({strategy_id}), saved to {folder}")
    print(f"period {run.params['start']} to {run.params['end']}, {run.signals} signals")
    for line in _summary_lines(run):
        print(line)
    skipped = {key: count for key, count in run.skipped.items() if count}
    print(f"signals not traded: {skipped or 'none'}")
    print(
        f"dividends not read: {run.dividends_unparsed} unreadable, "
        f"{run.dividends_ignored} not stock dividends (interest, distributions)"
    )
    print("survivorship biased: yes (no per-date list of tradable stocks yet)")
    return 0


def _list(_args: argparse.Namespace) -> int:
    runs = list_runs()
    if not runs:
        print("No saved backtests. Run: python -m src.backtest.cli run <strategy>")
        return 0
    for run in runs:
        s = run.summary
        print(
            f"{run.run_id}  {run.strategy_name}  {run.params['start']}..{run.params['end']}  "
            f"{s['trades']} trades  total {s['total_return_pct']}%  dd {s['max_drawdown_pct']}%"
        )
    return 0


def _show(args: argparse.Namespace) -> int:
    try:
        run = read_run(args.run_id)
    except FileNotFoundError as error:
        return _fail(str(error))
    p = run.params
    print(f"run {run.run_id}: {run.strategy_name} ({run.strategy_id}), started {run.started_at}")
    print(
        f"period {p['start']} to {p['end']}, capital {p['capital']:,.0f}, "
        f"series {'all' if p['series'] is None else ','.join(p['series'])}, "
        f"capital gains tax {'on' if p['include_stcg'] else 'off'}"
    )
    print(f"data date {run.data_date}, code {run.code_version}, {run.signals} signals")
    for line in _summary_lines(run):
        print(line)
    print(f"signals not traded: { {k: c for k, c in run.skipped.items() if c} or 'none' }")
    print(f"cost rates used: slippage {run.cost_rates['default_slippage_bps']} bps")
    print(f"survivorship biased: {'yes' if run.survivorship_biased else 'no'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.backtest.cli", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="backtest a strategy and save the run")
    run.add_argument("strategy", help="a strategy .json file, or the id of a library strategy")
    run.add_argument("--start", help="first day to trade, YYYY-MM-DD (default: day 253 of data)")
    run.add_argument("--end", help="last day, YYYY-MM-DD (default: the newest day)")
    run.add_argument("--capital", type=float, help="starting money in rupees (default 500000)")
    run.add_argument("--series", help="series to trade, e.g. EQ,BE (default: every series)")
    run.add_argument("--stcg", action="store_true", help="take short-term capital gains tax")
    run.add_argument(
        "--no-dividends",
        action="store_true",
        help="exclude cash dividends (price-only backtest)",
    )
    run.set_defaults(handler=_run)
    commands.add_parser("list", help="saved runs, newest first").set_defaults(handler=_list)
    show = commands.add_parser("show", help="one saved run")
    show.add_argument("run_id", help="the id printed by `run` or `list`")
    show.set_defaults(handler=_show)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
