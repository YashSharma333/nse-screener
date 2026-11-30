"""
Securities list: NSE's two listing masters and a status that follows the data.

* ``EQUITY_L.csv`` lists the mainboard stocks (EQ, BE, BZ) and ``SME_EQUITY_L.csv`` the SME
  stocks (SM, ST). Both are upserted into ``securities`` with ``symbol`` as the key.
* The import never writes ``status``: a new row gets the default ``'active'`` and a stored value
  (also one set by hand) is never overwritten.
* ``refresh_security_status`` then derives ``active`` / ``inactive`` from the prices: active means
  a price in the last ``settings.SECURITY_ACTIVE_TRADING_DAYS`` trading dates. Only those two
  values are switched; any other value (for example ``'suspended'`` set by hand) is left alone.
* Rows are never deleted. Idempotent: repeated runs give the same table.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.common.symbols import normalise_symbol
from src.common.trading_calendar import get_trading_dates
from src.db.models import DailyPrice, Security
from src.db.upsert import upsert_rows
from src.ingestion import nse_files
from src.ingestion.corporate_actions import parse_listing_master, parse_sme_listing
from src.ingestion.nse_files import EQUITY_L_URL, SME_EQUITY_L_URL

logger = logging.getLogger(__name__)


def _security_rows(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Table rows from a parsed listing file. Blank symbols are skipped; no ``status`` key."""
    rows: list[dict[str, Any]] = []
    for item in frame.itertuples(index=False):
        symbol = normalise_symbol(item.symbol)
        if not symbol:
            continue
        rows.append(
            {
                "symbol": symbol,
                "isin": item.isin or None,
                "name": item.company or None,
                "series": normalise_symbol(item.series) or None,
                "listing_date": item.listing_date,
            }
        )
    return rows


def listing_rows(content: bytes) -> list[dict[str, Any]]:
    """Rows for ``securities`` from EQUITY_L.csv (read by the one strict parser)."""
    return _security_rows(parse_listing_master(content))


def sme_listing_rows(content: bytes) -> list[dict[str, Any]]:
    """Rows for ``securities`` from SME_EQUITY_L.csv."""
    return _security_rows(parse_sme_listing(content))


def _upsert_securities(session: Session | None, rows: list[dict[str, Any]], name: str) -> int:
    if not rows:
        logger.warning("No valid securities parsed from %s", name)
        return 0
    with use_session(session) as s:
        count = upsert_rows(session=s, model=Security, rows=rows, index_elements=["symbol"])
    logger.info("Upserted %d securities from %s", count, name)
    return count


def import_equity_l(session: Session | None = None) -> int:
    """Download EQUITY_L.csv (mainboard stocks) and upsert it into ``securities``."""
    return _upsert_securities(session, listing_rows(nse_files.fetch(EQUITY_L_URL)), "EQUITY_L.csv")


def import_sme_listing(session: Session | None = None) -> int:
    """Download SME_EQUITY_L.csv (SME stocks) and upsert it into ``securities``."""
    rows = sme_listing_rows(nse_files.fetch(SME_EQUITY_L_URL))
    return _upsert_securities(session, rows, "SME_EQUITY_L.csv")


def import_listings(session: Session | None = None) -> dict[str, int]:
    """Import both listing masters. Returns the rows upserted from each."""
    with use_session(session) as s:
        return {"mainboard": import_equity_l(session=s), "sme": import_sme_listing(session=s)}


def refresh_security_status(session: Session | None = None) -> dict[str, int]:
    """Set ``active`` / ``inactive`` from the prices; other (hand-set) values stay as they are.

    Returns how many securities were switched each way.
    """
    with use_session(session) as s:
        days = get_trading_dates(s)
        if not days:
            return {"activated": 0, "deactivated": 0}
        cutoff = days[-min(settings.SECURITY_ACTIVE_TRADING_DAYS, len(days))]
        trading = select(DailyPrice.symbol).where(DailyPrice.date >= cutoff).distinct()
        activated = s.execute(
            update(Security)
            .where(Security.status == "inactive", Security.symbol.in_(trading))
            .values(status="active")
        ).rowcount
        deactivated = s.execute(
            update(Security)
            .where(Security.status == "active", Security.symbol.not_in(trading))
            .values(status="inactive")
        ).rowcount
    logger.info("Security status: %d activated, %d deactivated", activated, deactivated)
    return {"activated": activated, "deactivated": deactivated}
