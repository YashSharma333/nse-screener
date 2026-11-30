"""
Parity check: the computed adjusted prices must equal the stored ``adj_*`` columns.
==================================================================================
Read-only. Step 1 of the adjusted-price redesign computes adjusted prices from raw prices and
``adj_factors`` (``src.etl.adjusted_prices``). Before the stored ``adj_*`` columns are dropped
(step 2) this script proves the two agree on EVERY row of the real database. The script is
removed together with the columns.

    python scripts/check_adjusted_parity.py       (PYTHONPATH=. when run from the repo root)

Exit status 1 when any row differs.
"""

from __future__ import annotations

import logging
import sys
from collections import Counter
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.db import use_session
from src.db.models import AdjFactor, DailyPrice
from src.etl.adjusted_prices import adjusted_prices

logger = logging.getLogger(__name__)

BATCH_SYMBOLS = 300  # symbols per read, so the whole table is never in memory at once
TOLERANCE = 1e-4  # the stored prices have 4 decimals
PAIRS = (
    ("open", "adj_open"),
    ("high", "adj_high"),
    ("low", "adj_low"),
    ("close", "adj_close"),
    ("volume", "adj_volume"),
)
RAW_COLUMNS = [DailyPrice.symbol, DailyPrice.date, DailyPrice.open, DailyPrice.high]
RAW_COLUMNS += [DailyPrice.low, DailyPrice.close, DailyPrice.volume]
STORED_COLUMNS = [DailyPrice.adj_open, DailyPrice.adj_high, DailyPrice.adj_low]
STORED_COLUMNS += [DailyPrice.adj_close, DailyPrice.adj_volume]
MAX_EXAMPLES = 10


def read_events(session: Session) -> pd.DataFrame:
    rows = session.execute(
        select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor, AdjFactor.ratio_kind)
    ).all()
    events = pd.DataFrame(rows, columns=["symbol", "date", "factor", "ratio_kind"])
    events["factor"] = events["factor"].astype(float)
    return events


def read_batch(session: Session, symbols: list[str]) -> pd.DataFrame:
    stmt = select(*RAW_COLUMNS, *STORED_COLUMNS).where(DailyPrice.symbol.in_(symbols))
    frame = pd.DataFrame(session.execute(stmt.order_by(DailyPrice.symbol, DailyPrice.date)).all())
    frame.columns = ["symbol", "date", "open", "high", "low", "close", "volume"] + [
        stored for _, stored in PAIRS
    ]
    numeric = [c for c in frame.columns if c not in ("symbol", "date")]
    frame[numeric] = frame[numeric].astype(float)
    return frame


def compare_batch(frame: pd.DataFrame, events: pd.DataFrame, result: dict[str, Any]) -> None:
    """Add this batch's counts to ``result``."""
    computed = adjusted_prices(
        frame[["symbol", "date", "open", "high", "low", "close", "volume"]], events
    )
    never_adjusted = frame["adj_close"].isna()
    result["rows"] += len(frame)
    result["stored_missing"] += int(never_adjusted.sum())
    compared = ~never_adjusted
    result["compared"] += int(compared.sum())

    differs = pd.Series(False, index=frame.index)
    for raw_name, stored_name in PAIRS:
        bad = compared & ~np.isclose(
            computed[raw_name].to_numpy(), frame[stored_name].to_numpy(), atol=TOLERANCE, rtol=0
        )
        result["by_column"][stored_name] += int(bad.sum())
        differs |= bad
    result["mismatched_rows"] += int(differs.sum())
    for position in np.flatnonzero(differs.to_numpy()):
        if len(result["examples"]) < MAX_EXAMPLES:
            row = frame.iloc[position]
            result["examples"].append(
                (
                    row["symbol"],
                    row["date"],
                    float(row["adj_close"]),
                    float(computed["close"].iloc[position]),
                )
            )


def check_adjusted_parity(session: Session | None = None) -> dict[str, Any]:
    """Compare computed and stored adjusted prices for every row. Returns the counts."""
    result: dict[str, Any] = {
        "rows": 0,
        "compared": 0,
        "stored_missing": 0,
        "mismatched_rows": 0,
        "by_column": Counter(),
        "examples": [],
    }
    with use_session(session) as s:
        events = read_events(s)
        symbols = sorted(s.scalars(select(DailyPrice.symbol).distinct()).all())
        for start in range(0, len(symbols), BATCH_SYMBOLS):
            frame = read_batch(s, symbols[start : start + BATCH_SYMBOLS])
            compare_batch(frame, events, result)
    return result


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    result = check_adjusted_parity()
    counts = f"Rows: {result['rows']:,} | compared: {result['compared']:,}"
    print(f"{counts} | never adjusted: {result['stored_missing']:,}")
    print(f"Rows that differ: {result['mismatched_rows']:,} {dict(result['by_column'])}")
    for symbol, day, stored, computed in result["examples"]:
        print(f"  {symbol} {day}: stored adj_close {stored} vs computed {computed}")
    passed = result["mismatched_rows"] == 0
    print("Result:", "PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
