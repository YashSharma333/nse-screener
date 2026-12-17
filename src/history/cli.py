"""Command line for the match history.

    python -m src.history.cli run <saved condition or strategy .json> --days 60
    python -m src.history.cli show <condition id>

``run`` scans the cache once and saves the matches of the last N trading days (and a run record);
``show`` prints how many stocks matched on each saved day. Exit code 0 is success, 2 a bad file,
a bad number of days or an unknown id.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

from config import settings
from src.conditions.nodes import ConditionError, Node, parse_condition
from src.conditions.scan import ScanTimeLimitError
from src.conditions.storage import load_condition
from src.history.matches import compute_history, read_history, save_history
from src.history.reconcile import cache_symbols, compare, load_action_dates, read_chartink
from src.history.runs import condition_id


def _load(path: Path) -> Node:
    """The condition in ``path``: a saved condition file, or a strategy file (its entry rule)."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ConditionError(f"cannot read {path}: {error}") from error
    if isinstance(content, dict) and isinstance(content.get("entry"), dict):
        return parse_condition(content["entry"].get("condition"))
    return load_condition(path).condition


def _run(args: argparse.Namespace) -> int:
    try:
        condition = _load(Path(args.condition))
        history = compute_history(condition, days=args.days, time_limit_seconds=args.time_limit)
    except (ConditionError, ValueError, ScanTimeLimitError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    path = save_history(history)
    print(f"condition id {condition_id(condition)}")
    print(f"{len(history.matches)} matches over {len(history.dates)} days, saved to {path}")
    print(f"run {history.run.run_id}: {history.run.stocks_scanned} stocks, {history.run.seconds}s")
    return 0


def _show(args: argparse.Namespace) -> int:
    try:
        matches = read_history(args.condition_id)
    except FileNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for day, count in matches.groupby("date").size().items():
        print(f"{day.isoformat()}  {count}")
    return 0


def _compare(args: argparse.Namespace) -> int:
    try:
        ours = read_history(args.condition_id)
        chartink = read_chartink(Path(args.chartink))
    except (FileNotFoundError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        actions = load_action_dates()
    except Exception as error:  # no database here: the report then says "unknown" per stock
        logging.getLogger("src.history.cli").warning("No corporate-action data: %s", error)
        actions = None
    result = compare(ours, chartink, known_symbols=cache_symbols() or None, actions=actions)
    print(result.per_date.to_string(index=False))
    answered = int(result.per_date["compared"].sum())
    print(
        f"{answered} days compared: {len(result.only_ours)} only ours, "
        f"{len(result.only_theirs)} only Chartink, {len(result.unknown_symbols)} Chartink stocks "
        f"we have no rows for, {result.unexplained} differences without a corporate action nearby"
    )
    if args.report:
        parts = [
            result.only_ours.assign(side="only_ours"),
            result.only_theirs.assign(side="only_theirs"),
            result.unknown_symbols.assign(side="unknown", recent_action=pd.NA),
        ]
        report = pd.concat(parts, ignore_index=True)[["date", "symbol", "side", "recent_action"]]
        path = settings.REPORTS_DIR / f"chartink_{args.condition_id}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        report.to_csv(path, index=False)
        print(f"report written to {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.history.cli", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="scan and save the matches of the last N days")
    run.add_argument("condition", help="a saved condition file (.json)")
    run.add_argument("--days", type=int, default=60, help="trading days to keep (default 60)")
    run.add_argument("--time-limit", type=float, default=None, help="stop after this many seconds")
    run.set_defaults(handler=_run)
    show = commands.add_parser("show", help="matches per day of a saved history")
    show.add_argument("condition_id", help="the id printed by `run`")
    show.set_defaults(handler=_show)
    check = commands.add_parser("compare", help="compare a saved history with Chartink exports")
    check.add_argument("condition_id", help="the id printed by `run`")
    check.add_argument("chartink", help="a folder of YYYY-MM-DD.csv files, or one CSV with a date")
    check.add_argument("--report", action="store_true", help="write reports/chartink_<id>.csv")
    check.set_defaults(handler=_compare)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
