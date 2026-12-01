"""
The review items seen so far, so a disagreement does not vanish when NSE's file moves on.
=========================================================================================
``review_list.csv`` is a snapshot of the latest NSE file. This keeps every item ever listed in
``review_history.csv`` (with the day it was first and last seen) and hides the ones the owner has
already decided (a proposal exists). Plain files only: no database, so the review screen may use
this module.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from config import settings

REVIEW_COLUMNS = [
    "symbol",
    "event_date",
    "reason",
    "detail",
    "nse_price",
    "our_raw",
    "our_adjusted",
    "factor",
]
HISTORY_COLUMNS = [*REVIEW_COLUMNS, "first_seen", "last_seen"]
ITEM_KEY = ["symbol", "event_date", "reason"]


def history_path():
    return settings.REVIEW_DIR / "review_history.csv"


def load_history() -> pd.DataFrame:
    """Every item ever listed (dates as ISO text); empty when nothing was listed yet."""
    path = history_path()
    if not path.exists():
        return pd.DataFrame(columns=HISTORY_COLUMNS)
    return pd.read_csv(path, dtype={"symbol": str, "event_date": str, "reason": str})


def update_history(items: pd.DataFrame, today: date) -> int:
    """Add today's list to the history. Returns the number of items kept.

    An item already known keeps its ``first_seen`` and gets the new values and ``last_seen``;
    an item missing today stays as it was.
    """
    # An item must appear once: a file written before the one-row-per-event fix may hold one
    # item twice, and ``reindex`` below cannot look up a key that is not unique.
    old = load_history().drop_duplicates(ITEM_KEY, keep="first")
    new = items.copy()
    new["event_date"] = new["event_date"].astype(str)
    new["first_seen"] = today.isoformat()
    new["last_seen"] = today.isoformat()
    new = new.drop_duplicates(ITEM_KEY, keep="last")
    if not old.empty and not new.empty:
        first_seen = old.set_index(ITEM_KEY)["first_seen"]
        keys = pd.MultiIndex.from_frame(new[ITEM_KEY])
        known = first_seen.reindex(keys)
        new["first_seen"] = known.fillna(today.isoformat()).to_numpy()
    kept = old.merge(new[ITEM_KEY], on=ITEM_KEY, how="left", indicator=True)
    kept = kept[kept["_merge"] == "left_only"].drop(columns="_merge")
    both = pd.concat([kept, new], ignore_index=True) if not new.empty else kept
    both = both[HISTORY_COLUMNS].sort_values(["reason", "symbol", "event_date"])
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    both.to_csv(path, index=False)
    return len(both)
