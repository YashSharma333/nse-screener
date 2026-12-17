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
import sys
from pathlib import Path

from src.conditions.nodes import ConditionError, Node, parse_condition
from src.conditions.scan import ScanTimeLimitError
from src.conditions.storage import load_condition
from src.history.matches import compute_history, read_history, save_history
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
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
