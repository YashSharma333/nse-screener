"""
Try an adjustment override without recording it (read-only).

    python -m scripts.trial_override SYMBOL 2026-06-01 apply --factor 0.5
    python -m scripts.trial_override SYMBOL 2026-06-01 apply --ratio split 1 5
    python -m scripts.trial_override SYMBOL 2026-06-01 ignore --json

Runs the ex-day move check and the NSE 52-week check (``src/etl/override_trial.py``) with the
stored NSE file of the last loaded day, prints the result and changes nothing. ``--json`` prints
the same result as JSON, for the review screen.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date

from src.common.db import get_db
from src.common.trading_calendar import get_trading_dates
from src.etl.override_trial import ACTIONS, TrialResult, ratio_to_factor, trial_override
from src.ingestion import nse_files, week52

logger = logging.getLogger(__name__)


def format_result(result: TrialResult) -> str:
    """The result as short plain text, one line per check."""
    what = "no event" if result.action == "ignore" else f"factor {result.factor:g}"
    lines = [f"{result.symbol} on {result.event_date}: {what}"]
    for check in result.checks:
        mark = {True: "PASS", False: "FAIL", None: "n/a "}[check.ok]
        lines.append(f"  {mark}  {check.name}: now {check.before} -> with this {check.after}")
    lines.append("Result: " + ("PASSED" if result.passed else "NOT PASSED"))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Try an adjustment override; changes nothing.")
    parser.add_argument("symbol")
    parser.add_argument("date", type=date.fromisoformat, help="ex-date, YYYY-MM-DD")
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--factor", type=float, help="what older prices are multiplied by")
    parser.add_argument(
        "--ratio",
        nargs=3,
        metavar=("KIND", "FIRST", "SECOND"),
        help="split|bonus|consolidation and two numbers instead of --factor",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    factor = args.factor
    if args.ratio:
        kind, first, second = args.ratio
        factor = ratio_to_factor(kind, float(first), float(second))
    with get_db() as session:
        last_day = get_trading_dates(session)[-1]
        try:
            official = week52.fetch_week52(last_day)
        except (nse_files.FetchFailed, nse_files.BadFile) as exc:
            logger.warning(
                "No NSE 52-week file for %s, checking the ex-day move only: %s", last_day, exc
            )
            official = None
        result = trial_override(
            session, args.symbol.upper(), args.date, args.action, factor, official, last_day
        )
    print(json.dumps(result.to_dict(), indent=2) if args.json else format_result(result))
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
