"""
Symbol Renames & Continuity Resolution (Task D8)
================================================
Manages official NSE symbol renames from ``symbolchange.csv``.

Architectural Rules:
1. No raw price row in ``daily_prices`` is ever relabelled or updated.
2. Renames are applied when prices are READ for the indicator cache: ``with_current_symbols``
   gives a copy of the rows where every former name carries the current name, so a renamed
   stock is one continuous series (SMA-200 and the 52-week window do not restart).
3. Builds rename chains (A -> B -> C) sorted chronologically by effective date.
4. Protects against cycles with explicit error raising.
5. A chain is joined only when the ISIN issuer code matches (``canonical_symbol_map``).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import settings
from src.common.dates import is_blank_date, parse_nse_date
from src.common.db import use_session
from src.common.symbols import normalise_symbol
from src.db.models import DailyPrice, Security, SymbolChange
from src.db.upsert import upsert_rows
from src.ingestion import nse_files
from src.ingestion.corporate_actions import parse_symbol_changes
from src.ingestion.nse_files import SYMBOLCHANGE_URL

logger = logging.getLogger(__name__)


def _parse_effective_date(val: Any) -> date | None:
    """Parse effective date in formats like '30-OCT-2019' or '30-10-2019' (warns if unreadable)."""
    parsed = parse_nse_date(val)
    if parsed is None and not is_blank_date(val):
        logger.warning("Could not parse symbol change effective date '%s'", str(val).strip())
    return parsed


@dataclass
class RenameChains:
    """Represents resolved symbol rename chains and historical name lineages."""

    # Maps any symbol (old or intermediate) to its current/latest symbol
    latest_map: dict[str, str] = field(default_factory=dict)
    # Maps a symbol to its list of earlier names (oldest first)
    former_map: dict[str, list[str]] = field(default_factory=dict)

    def get_current(self, symbol: str) -> str:
        """Return the latest active symbol for a given symbol."""
        sym = normalise_symbol(symbol)
        return self.latest_map.get(sym, sym)

    def get_former(self, symbol: str) -> list[str]:
        """Return all former names for a symbol (oldest first)."""
        sym = normalise_symbol(symbol)
        return list(self.former_map.get(sym, []))


def keep_held_symbols(session: Session, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only renames where the old or the new symbol is a stock we hold.

    WHY: symbolchange.csv has no ISIN, so the fund (ETF) rule cannot see fund renames. Funds
    are not stored, so a rename that matches no stored price and no listed security is not ours.
    """
    wanted = {r["old_symbol"] for r in records} | {r["new_symbol"] for r in records}
    held = set(session.scalars(select(DailyPrice.symbol).where(DailyPrice.symbol.in_(wanted))))
    held |= set(session.scalars(select(Security.symbol).where(Security.symbol.in_(wanted))))
    return [r for r in records if r["old_symbol"] in held or r["new_symbol"] in held]


def load_renames(session: Session | None = None) -> int:
    """Download and upsert symbol changes from symbolchange.csv into symbol_changes.

    Parameters
    ----------
    session : Session, optional
        Database session.

    Returns
    -------
    int
        Number of symbol change records upserted.
    """
    content = nse_files.fetch(SYMBOLCHANGE_URL)
    records = parse_symbol_changes(content).to_dict("records")
    if not records:
        logger.warning("No valid symbol change records to store.")

    def _execute_load(s: Session) -> int:
        records_kept = keep_held_symbols(s, records) if records else []
        count = 0
        if records_kept:
            count = upsert_rows(
                session=s,
                model=SymbolChange,
                rows=records_kept,
                index_elements=["old_symbol", "new_symbol", "effective_date"],
            )
            logger.info("Upserted %d symbol changes into `symbol_changes` table", count)
        else:
            logger.info("No symbol change belongs to a stock we hold.")
        # Flush so the chains below see the rows just stored (the caller commits).
        s.flush()
        return count + _store_isin_implied_renames(s)

    with use_session(session) as s:
        return _execute_load(s)


def isin_implied_renames(session: Session, chains: RenameChains) -> list[dict[str, Any]]:
    """Renames that NSE's file does not list but the stored prices prove.

    One ISIN (a company share, not a fund unit) that is stored under two symbols, where the old
    symbol's last row is BEFORE the new symbol's first row and at most
    ``ISIN_RENAME_MAX_GAP_DAYS`` earlier, is one share that changed its symbol. Names that
    traded on the same days are two securities, a longer gap is not a rename, and a pair
    ``chains`` already links is left out. The effective date is the new symbol's first row.
    """
    stmt = (
        select(
            DailyPrice.isin,
            DailyPrice.symbol,
            func.min(DailyPrice.date),
            func.max(DailyPrice.date),
        )
        .where(DailyPrice.isin.is_not(None))
        .group_by(DailyPrice.isin, DailyPrice.symbol)
    )
    runs = pd.DataFrame(session.execute(stmt).all(), columns=["isin", "symbol", "first", "last"])
    if runs.empty:
        return []
    runs = runs[~runs["isin"].str.startswith(settings.EXCLUDED_ISIN_PREFIXES)]
    runs = runs[runs.groupby("isin")["symbol"].transform("nunique") > 1]

    links: list[dict[str, Any]] = []
    for _isin, group in runs.sort_values(["isin", "first"]).groupby("isin"):
        for old, new in zip(group.itertuples(), list(group.itertuples())[1:], strict=False):
            gap_days = (new.first - old.last).days
            if not 0 < gap_days <= settings.ISIN_RENAME_MAX_GAP_DAYS:
                continue
            if new.symbol in family(old.symbol, chains):
                continue
            links.append(
                {
                    "company": None,
                    "old_symbol": old.symbol,
                    "new_symbol": new.symbol,
                    "effective_date": new.first,
                }
            )
    return links


def _store_isin_implied_renames(session: Session) -> int:
    """Store the renames found by ``isin_implied_renames`` and return how many are new."""
    links = isin_implied_renames(session, load_chains_from_db(session))
    if not links:
        return 0
    names = dict(session.execute(select(Security.symbol, Security.name)).all())
    for link in links:
        # The company column says where the row came from, so it is not mistaken for NSE's file.
        link["company"] = f"{names.get(link['new_symbol']) or link['new_symbol']} (matched by ISIN)"
    count = upsert_rows(
        session=session,
        model=SymbolChange,
        rows=links,
        index_elements=["old_symbol", "new_symbol", "effective_date"],
    )
    logger.info(
        "Stored %d rename(s) that symbolchange.csv does not list, matched by ISIN: %s",
        count,
        ", ".join(f"{r['old_symbol']}->{r['new_symbol']}" for r in links),
    )
    return count


def family(symbol: str, chains: RenameChains) -> set[str]:
    """Every name one stock has had, as a set: the symbol itself, its current name, old names.

    Why: prices and corporate actions can sit under any of these names, so every place that
    follows renames must build this set the same way.
    """
    sym = normalise_symbol(symbol)
    current = chains.get_current(sym)
    return {current, sym, *chains.get_former(current)}


def build_rename_chains(rows: Sequence[dict[str, Any] | SymbolChange]) -> RenameChains:
    """Build directed rename chains from symbol change events with cycle detection.

    Parameters
    ----------
    rows : Sequence[dict | SymbolChange]
        List of symbol changes containing old_symbol, new_symbol, effective_date.

    Returns
    -------
    RenameChains
        Object holding latest_map and former_map.

    Raises
    ------
    ValueError
        If a cyclic rename chain (e.g. A -> B -> A) is detected.
    """
    normalized_events: list[tuple[str, str, date, str | None]] = []
    for r in rows:
        if isinstance(r, dict):
            old_s = normalise_symbol(r["old_symbol"])
            new_s = normalise_symbol(r["new_symbol"])
            dt = r["effective_date"]
            if isinstance(dt, str):
                dt = _parse_effective_date(dt)
            comp = r.get("company")
        else:
            old_s = normalise_symbol(r.old_symbol)
            new_s = normalise_symbol(r.new_symbol)
            dt = r.effective_date
            comp = r.company

        if not old_s or not new_s or old_s == new_s or dt is None:
            continue
        normalized_events.append((old_s, new_s, dt, comp))

    # Sort events chronologically by effective date
    normalized_events.sort(key=lambda x: x[2])

    # Direct mapping: old -> new
    # If multiple renames exist for the same old symbol, later date takes precedence
    forward_map: dict[str, str] = {}
    for old_s, new_s, _, _ in normalized_events:
        forward_map[old_s] = new_s

    latest_map: dict[str, str] = {}
    former_map: dict[str, list[str]] = {}

    # Follow chains and detect cycles
    for old_s in forward_map:
        curr = old_s
        path: list[str] = [curr]
        visited: set[str] = {curr}

        while curr in forward_map:
            nxt = forward_map[curr]
            if nxt in visited:
                cycle_idx = path.index(nxt)
                cycle_str = " -> ".join([*path[cycle_idx:], nxt])
                raise ValueError(f"Cycle detected in symbol rename chain: {cycle_str}")
            visited.add(nxt)
            path.append(nxt)
            curr = nxt

        latest = curr
        latest_map[old_s] = latest

        # Build former lineage for each intermediate node
        # path is [A, B, C] -> for B, former is [A]; for C, former is [A, B]
        for i in range(1, len(path)):
            node = path[i]
            prefix_formers = path[:i]
            if node not in former_map:
                former_map[node] = list(prefix_formers)
            else:
                # Merge maintaining chronological order without duplicates
                current_list = former_map[node]
                for p in prefix_formers:
                    if p not in current_list:
                        current_list.append(p)

    return RenameChains(
        latest_map=latest_map,
        former_map=former_map,
    )


def load_chains_from_db(session: Session) -> RenameChains:
    """Fetch all rows from symbol_changes and construct active RenameChains."""
    stmt = select(SymbolChange).order_by(SymbolChange.effective_date.asc())
    records = session.scalars(stmt).all()
    return build_rename_chains(records)


def issuer_code(isin: str | None) -> str | None:
    """The first 7 ISIN characters: country, 'E' for equity and the 4-character issuer code.

    Why not the whole ISIN: a company keeps its issuer code when NSE gives its shares a new ISIN
    suffix (after a face-value change, as NIITTECH -> COFORGE did), so the suffix may differ.
    """
    if not isin or len(isin) < 7:
        return None
    return isin[:7]


def canonical_symbol_map(chains: RenameChains, isins: Mapping[str, str | None]) -> dict[str, str]:
    """Former name -> current name, for every rename whose two names share an ISIN issuer code.

    ``isins`` holds one ISIN per symbol that has rows. A rename with rows under only one name has
    nothing to join and is skipped quietly. One that fails the check (another issuer, or no ISIN
    to compare) is logged and left out, so its names stay two separate series.
    """
    mapping: dict[str, str] = {}
    for old, current in sorted(chains.latest_map.items()):
        if old == current or old not in isins or current not in isins:
            continue
        old_issuer, new_issuer = issuer_code(isins.get(old)), issuer_code(isins.get(current))
        if old_issuer and old_issuer == new_issuer:
            mapping[old] = current
        else:
            logger.warning(
                "Rename %s -> %s not joined: ISIN issuer %s vs %s",
                old,
                current,
                old_issuer,
                new_issuer,
            )
    return mapping


def with_current_symbols(
    frame: pd.DataFrame, mapping: Mapping[str, str], chains: RenameChains
) -> pd.DataFrame:
    """A copy of ``frame`` (``symbol`` and ``date`` columns) with former names replaced by the
    current name, sorted by symbol and date. The input is never changed.

    If two names of one stock have a row on the same date, the later name wins (it has more
    former names in the chain) and a warning is logged.
    """
    if frame.empty or not mapping:
        return frame
    names = frame["symbol"]
    # How late a name is in its chain: A (no former names) 0, B 1, C 2.
    lateness = names.map({name: len(chains.get_former(name)) for name in names.unique()})
    joined = frame.assign(symbol=names.map(mapping).fillna(names), _lateness=lateness)
    joined = joined.sort_values(["symbol", "date", "_lateness"], kind="stable")
    clash = joined.duplicated(["symbol", "date"], keep="last")
    if clash.any():
        logger.warning(
            "%d row(s) on dates where two names of one stock both have a row; kept the later name",
            int(clash.sum()),
        )
    return joined[~clash].drop(columns="_lateness").reset_index(drop=True)


def join_renamed_stocks(
    prices: pd.DataFrame, events: pd.DataFrame, chains: RenameChains
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Copies of ``prices`` (with ``isin``) and ``events`` where every former name of a renamed
    stock carries its current name (ISIN-checked, see ``canonical_symbol_map``).

    The events move with the prices, so a split filed under the new name also adjusts the
    rows stored under the old name. Used by the indicator-cache build and the data health check.
    """
    # Every symbol with rows; None when none of its rows has an ISIN (then it is not joined).
    last_isin = prices.groupby("symbol")["isin"].last()
    isins = {symbol: (None if pd.isna(isin) else isin) for symbol, isin in last_isin.items()}
    mapping = canonical_symbol_map(chains, isins)
    return with_current_symbols(prices, mapping, chains), with_current_symbols(
        events, mapping, chains
    )
