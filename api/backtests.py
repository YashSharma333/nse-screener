"""Read saved backtest runs: ``data/backtests/<run id>/`` (``run.json`` and two Parquet files).

Read-only (decision 19). The command line writes these folders; nothing here imports the engine
(it reads MySQL for dividends), so the files are read directly. A run id is 12 lowercase hex
characters, checked before any path is built, so no id can point outside the folder.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import pandas as pd

from config import settings

logger = logging.getLogger(__name__)

RUN_ID = re.compile(r"[0-9a-f]{12}")
RUN_FILE = "run.json"
TRADES_FILE = "trades.parquet"
EQUITY_FILE = "equity.parquet"
TRADE_COLUMNS = (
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
)
_OPTIONAL_TRADE_COLUMNS = (
    "initial_stop",
    "partial_shares",
    "partial_exit_date",
    "partial_exit_price",
    "partial_exit_reason",
    "partial_pnl",
    "remaining_pnl",
)
# What the list shows of a record (the strategy and the rates are one request away).
_LIST_FIELDS = (
    "run_id",
    "strategy_name",
    "strategy_id",
    "params",
    "data_date",
    "survivorship_biased",
    "signals",
    "summary",
    "started_at",
)


class UnknownRunError(Exception):
    """No such run, a malformed id, or a folder missing the file asked for."""


def _folder(run_id: str) -> Path:
    if not RUN_ID.fullmatch(run_id):
        raise UnknownRunError(run_id)
    return settings.BACKTESTS_DIR / run_id


def _record(folder: Path) -> dict[str, Any]:
    try:
        record = json.loads((folder / RUN_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UnknownRunError(folder.name) from exc
    if not isinstance(record, dict):
        raise UnknownRunError(folder.name)
    return record


def read_record(run_id: str) -> dict[str, Any]:
    """The whole ``run.json`` of one run."""
    return _record(_folder(run_id))


def list_records() -> list[dict[str, Any]]:
    """The light record of every readable run, newest first (a broken folder is skipped)."""
    base = settings.BACKTESTS_DIR
    if not base.is_dir():
        return []
    found = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir() or not RUN_ID.fullmatch(folder.name):
            continue
        try:
            record = _record(folder)
            found.append({key: record[key] for key in _LIST_FIELDS})
        except (UnknownRunError, KeyError) as exc:
            logger.warning("Skipping backtest folder %s: %s", folder.name, exc)
    return sorted(found, key=lambda item: item["started_at"], reverse=True)


def _table(run_id: str, name: str) -> pd.DataFrame:
    path = _folder(run_id) / name
    try:
        return pd.read_parquet(path)
    except (OSError, ValueError) as exc:
        raise UnknownRunError(run_id) from exc


def trades_page(
    run_id: str, *, limit: int, offset: int, sort: str, descending: bool, series: str | None
) -> dict[str, Any]:
    """One page of the trades, sorted (ties by entry date, then symbol) and filtered by series."""
    trades = _table(run_id, TRADES_FILE)
    if series is not None:
        trades = trades[trades["series"] == series]
    keys = [sort, *[key for key in ("entry_date", "symbol") if key != sort]]
    trades = trades.sort_values(
        keys, ascending=[not descending, *[True] * (len(keys) - 1)], kind="stable"
    )
    present = list(TRADE_COLUMNS) + [c for c in _OPTIONAL_TRADE_COLUMNS if c in trades.columns]
    page = trades.iloc[offset : offset + limit][present].astype(object)
    rows = page.to_dict("records")
    for row in rows:  # dates as ISO text and optional Phase 7A defaults for older runs
        row["entry_date"] = row["entry_date"].isoformat()
        row["exit_date"] = row["exit_date"].isoformat()
        partial_date = row.get("partial_exit_date")
        if partial_date is None or pd.isna(partial_date):
            row["partial_exit_date"] = None
        else:
            row["partial_exit_date"] = partial_date.isoformat()
        partial_price = row.get("partial_exit_price")
        if partial_price is not None and pd.isna(partial_price):
            row["partial_exit_price"] = None
        partial_reason = row.get("partial_exit_reason")
        if partial_reason is not None and pd.isna(partial_reason):
            row["partial_exit_reason"] = None
        row.setdefault("initial_stop", None)
        if row["initial_stop"] is not None and pd.isna(row["initial_stop"]):
            row["initial_stop"] = None
        row.setdefault("partial_shares", 0)
        row.setdefault("partial_pnl", 0.0)
        row.setdefault("remaining_pnl", round(float(row["net_pnl"]) - float(row["dividends"]), 2))
    return {"total": len(trades), "limit": limit, "offset": offset, "trades": rows}


def equity(run_id: str) -> dict[str, Any]:
    """The daily equity as parallel lists."""
    table = _table(run_id, EQUITY_FILE)
    return {
        "dates": [day.isoformat() for day in table["date"]],
        "equity": [float(x) for x in table["equity"]],
        "cash": [float(x) for x in table["cash"]],
        "open_positions": [int(x) for x in table["open_positions"]],
    }
