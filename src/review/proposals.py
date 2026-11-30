"""
The owner's proposed overrides, saved as a plain CSV (``data/review/proposals.csv``)
====================================================================================
The review screen saves proposals here and nowhere else: it never writes prices, the database or
``config/adjustment_overrides.csv``. The command ``--apply-review`` later copies the pending ones
into the override file. A proposal is the same two actions as an override: ``apply`` (a factor)
or ``ignore`` (no event), plus whether the trial passed and whether it was recorded anyway.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pandas as pd

from config import settings
from src.review.history import ITEM_KEY, load_history

ACTIONS = ("apply", "ignore")
PROPOSAL_COLUMNS = [
    "symbol",
    "date",
    "action",
    "factor",
    "reason",
    "trial_passed",
    "recorded_anyway",
    "proposed_at",
    "status",
]


def proposals_path() -> Path:
    return settings.REVIEW_DIR / "proposals.csv"


def load_proposals(path: Path | None = None) -> pd.DataFrame:
    """All proposals (``date`` as ISO text, the two flags as booleans); empty if none yet."""
    target = path or proposals_path()
    if not target.exists():
        return pd.DataFrame(columns=PROPOSAL_COLUMNS)
    frame = pd.read_csv(target, dtype=str, keep_default_na=False)
    frame["factor"] = pd.to_numeric(frame["factor"], errors="coerce")
    for flag in ("trial_passed", "recorded_anyway"):
        frame[flag] = frame[flag] == "True"
    return frame[PROPOSAL_COLUMNS]


def _save(frame: pd.DataFrame, path: Path | None) -> None:
    target = path or proposals_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False)


def add_proposal(
    symbol: str,
    event_date: date,
    action: str,
    factor: float | None,
    reason: str,
    trial_passed: bool,
    recorded_anyway: bool = False,
    now: date | None = None,
    path: Path | None = None,
) -> None:
    """Save one proposal; a pending proposal for the same stock and date is replaced."""
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {ACTIONS}, got '{action}'")
    if action == "apply" and not (factor is not None and factor > 0):
        raise ValueError(f"'apply' needs a factor above 0, got {factor}")
    row = {
        "symbol": symbol.strip().upper(),
        "date": event_date.isoformat(),
        "action": action,
        "factor": float(factor) if action == "apply" else float("nan"),
        "reason": reason.strip(),
        "trial_passed": bool(trial_passed),
        "recorded_anyway": bool(recorded_anyway),
        "proposed_at": (now or datetime.now().date()).isoformat(),
        "status": "pending",
    }
    saved = load_proposals(path)
    same = (saved["symbol"] == row["symbol"]) & (saved["date"] == row["date"])
    kept = saved[~(same & (saved["status"] == "pending"))]
    _save(pd.concat([kept, pd.DataFrame([row])], ignore_index=True)[PROPOSAL_COLUMNS], path)


def remove_proposal(symbol: str, event_date: date, path: Path | None = None) -> None:
    """Delete a pending proposal (an applied one is history and stays)."""
    saved = load_proposals(path)
    same = (saved["symbol"] == symbol.strip().upper()) & (saved["date"] == event_date.isoformat())
    _save(saved[~(same & (saved["status"] == "pending"))], path)


def mark_applied(keys: list[tuple[str, date]], path: Path | None = None) -> None:
    """Mark the pending proposals of these (symbol, date) pairs as applied."""
    saved = load_proposals(path)
    wanted = {(symbol, day.isoformat()) for symbol, day in keys}
    mine = [
        (s, d) in wanted and st == "pending"
        for s, d, st in zip(saved["symbol"], saved["date"], saved["status"], strict=True)
    ]
    saved.loc[mine, "status"] = "applied"
    _save(saved, path)


def open_items(path: Path | None = None) -> pd.DataFrame:
    """The review items nobody has decided yet: the history minus those with a proposal."""
    items = load_history()
    decided = load_proposals(path)
    if items.empty or decided.empty:
        return items
    keys = set(zip(decided["symbol"], decided["date"], strict=True))
    mask = [(s, d) not in keys for s, d in zip(items[ITEM_KEY[0]], items[ITEM_KEY[1]], strict=True)]
    return items[mask].reset_index(drop=True)
