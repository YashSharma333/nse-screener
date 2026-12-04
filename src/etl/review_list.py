"""
The review list: where our adjusted prices need the owner's eyes
================================================================
NSE adjusts only for splits, bonuses and rights, and we follow NSE. When our adjusted price does
not agree with NSE, or an adjustment still looks wrong, the stock goes on one list with the exact
event date and the reason. The list never changes a price; the owner decides what to do with each
item (later: a review screen writes proposals, and a separate command applies approved ones).

Three reasons, in one table:

* ``week52_mismatch``: NSE's 52-week file gives the day of a stock's high or low. On that day our
  adjusted price must equal NSE's. It is listed only when a split, bonus or rights event lies
  AFTER that day (otherwise raw and adjusted are the same number, so there is nothing to
  adjust) and our adjusted price is off by more than ``CROSSCHECK_TOLERANCE_PCT``. The detail
  says whether NSE's number equals our RAW price (NSE did not adjust, we did) or neither.
* ``gap_no_nse_action``: the open gapped far from the previous close and NSE lists no action.
  Upward gaps within the circuit limit (``REVIEW_CIRCUIT_UP_MAX_GAP``) are real moves and skipped.
* ``continuity``: after applying an event, the adjusted ex-day move is still too big.
"""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, DailyPrice, JumpFlag
from src.etl.continuity import continuity_suspects
from src.ingestion.renames import RenameChains, family, load_chains_from_db
from src.review.history import REVIEW_COLUMNS, update_history

logger = logging.getLogger(__name__)

REASON_WEEK52 = "week52_mismatch"
REASON_GAP = "gap_no_nse_action"
REASON_CONTINUITY = "continuity"


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=REVIEW_COLUMNS)


def _events_up_to(session: Session, file_date: date) -> pd.DataFrame:
    """Applied events (``adj_factors``) up to ``file_date``: NSE's file knows no later ones."""
    rows = session.execute(
        select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor).where(
            AdjFactor.date <= file_date
        )
    ).all()
    events = pd.DataFrame(rows, columns=["symbol", "event_date", "factor"])
    events["factor"] = events["factor"].astype(float)
    return events


def _nse_extremes(official: pd.DataFrame) -> pd.DataFrame:
    """NSE's file as one row per stock and kind (HIGH or LOW): price and the day it happened."""
    parts = []
    for kind, price_col, day_col in (
        ("high", "official_high", "high_date"),
        ("low", "official_low", "low_date"),
    ):
        part = official[["symbol", price_col, day_col]].copy()
        part.columns = ["nse_symbol", "nse_price", "day"]
        part["kind"] = kind
        parts.append(part)
    both = pd.concat(parts, ignore_index=True)
    return both[both["day"].notna() & (both["nse_price"] > 0)]


def nse_day_rows(
    session: Session,
    official: pd.DataFrame,
    file_date: date,
    chains: RenameChains,
    events: pd.DataFrame | None = None,
    only_with_events: bool = True,
) -> pd.DataFrame:
    """NSE's extreme days next to our raw and adjusted price on that same day.

    One row per stock, kind (``high`` or ``low``) and NSE day, with ``nse_price``, ``our_raw``,
    ``factor`` (the product of the events AFTER that day, 1.0 when none), ``event_date`` (the
    first of them), ``our_adjusted``, ``off`` (adjusted price farther from NSE than the
    tolerance) and ``raw_ok`` (our raw price is within the tolerance of NSE).

    ``events`` (``symbol, event_date, factor``) defaults to the stored material events up to
    ``file_date``; the trial run passes its own. With ``only_with_events`` only days that have a
    later event are returned (a day without one cannot disagree: raw and adjusted are equal).
    A renamed stock is found under every name it has had.
    """
    extremes = _nse_extremes(official) if not official.empty else official
    if extremes.empty:
        return pd.DataFrame()
    name_to_nse: dict[str, str] = {}
    for symbol in official["symbol"]:
        for name in family(symbol, chains):
            name_to_nse.setdefault(name, symbol)

    if events is None:
        events = _events_up_to(session, file_date)
    events = events[
        events["symbol"].isin(name_to_nse) & (events["event_date"] > extremes["day"].min())
    ]
    names = list(name_to_nse) if not only_with_events else events["symbol"].unique().tolist()
    if not names or (only_with_events and events.empty):
        return pd.DataFrame()

    # Rows are read only on NSE's days (and, normally, only for stocks that have events).
    days = sorted(set(extremes["day"]))
    price_rows = session.execute(
        select(DailyPrice.symbol, DailyPrice.date, DailyPrice.high, DailyPrice.low).where(
            DailyPrice.symbol.in_(names), DailyPrice.date.in_(days)
        )
    ).all()
    prices = pd.DataFrame(price_rows, columns=["symbol", "day", "high", "low"])
    if prices.empty:
        return pd.DataFrame()
    prices[["high", "low"]] = prices[["high", "low"]].astype(float)

    # Every (price row, later event) pair: the row's adjustment is the product of those factors.
    pairs = prices.reset_index().merge(events, on="symbol")
    pairs = pairs[pairs["event_date"] > pairs["day"]]
    grouped = pairs.groupby("index").agg(
        factor=("factor", "prod"), event_date=("event_date", "min")
    )
    prices = prices.join(grouped, how="inner" if only_with_events else "left")
    prices["factor"] = prices["factor"].fillna(1.0)
    prices["nse_symbol"] = prices["symbol"].map(name_to_nse)

    merged = extremes.merge(prices, on=["nse_symbol", "day"])
    merged["our_raw"] = merged["high"].where(merged["kind"] == "high", merged["low"])
    merged["our_adjusted"] = merged["our_raw"] * merged["factor"]
    tolerance = settings.CROSSCHECK_TOLERANCE_PCT / 100
    merged["off"] = (merged["our_adjusted"] - merged["nse_price"]).abs() / merged[
        "nse_price"
    ] > tolerance
    merged["raw_ok"] = (merged["our_raw"] - merged["nse_price"]).abs() / merged[
        "nse_price"
    ] <= tolerance
    return merged.drop_duplicates(["nse_symbol", "kind", "day"]).reset_index(drop=True)


def week52_mismatches(
    session: Session, official: pd.DataFrame, file_date: date, chains: RenameChains
) -> pd.DataFrame:
    """Stocks where an event lies after NSE's extreme day and our adjusted price there is off.

    ``official`` is the parsed 52-week file (``week52.parse_52_wk_csv``).
    """
    rows = nse_day_rows(session, official, file_date, chains)
    if rows.empty:
        return _empty()
    merged = rows[rows["off"]]
    if merged.empty:
        return _empty()

    verdict = merged["raw_ok"].map(
        {
            True: "NSE did not adjust (its price equals our raw price)",
            False: "neither our raw nor our adjusted price matches NSE",
        }
    )
    out = pd.DataFrame(
        {
            "symbol": merged["nse_symbol"],
            "event_date": pd.to_datetime(merged["event_date"]).dt.date,
            "reason": REASON_WEEK52,
            "detail": "52-week "
            + merged["kind"]
            + " on "
            + merged["day"].astype(str)
            + ": "
            + verdict,
            "nse_price": merged["nse_price"],
            "our_raw": merged["our_raw"],
            "our_adjusted": merged["our_adjusted"],
            "factor": merged["factor"],
        }
    )
    return _one_row_per_event(out[REVIEW_COLUMNS])


def _one_row_per_event(rows: pd.DataFrame) -> pd.DataFrame:
    """Merge a stock's high and low rows for the same event into one item.

    Why: the owner decides once per event (proposals are keyed on symbol and date), and the
    review history needs (symbol, event_date, reason) to be unique. Both details are kept,
    joined with "; "; the prices shown are those of the first detail (the high when both are off).
    """
    rows = rows.sort_values(["symbol", "event_date", "detail"])
    key = ["symbol", "event_date"]
    details = rows.groupby(key, sort=False)["detail"].agg("; ".join)
    merged = rows.drop_duplicates(key).set_index(key)
    merged["detail"] = details
    return merged.reset_index()[REVIEW_COLUMNS].reset_index(drop=True)


def unexplained_gaps(session: Session) -> pd.DataFrame:
    """Gap flags where NSE was asked and lists no action near the gap.

    Upward gaps up to ``REVIEW_CIRCUIT_UP_MAX_GAP`` are left out: they are circuit-limit moves.
    """
    flags = session.scalars(select(JumpFlag).where(JumpFlag.status == "no_action")).all()
    # Why: an upward gap within the circuit limit is a real move; only a down gap can be a missing
    # split or bonus (see REVIEW_CIRCUIT_UP_MAX_GAP).
    flags = [f for f in flags if not 0 < float(f.gap) <= settings.REVIEW_CIRCUIT_UP_MAX_GAP]
    if not flags:
        return _empty()
    return pd.DataFrame(
        {
            "symbol": [f.symbol for f in flags],
            "event_date": [f.date for f in flags],
            "reason": REASON_GAP,
            "detail": [
                f"open gapped {float(f.gap):+.1%} from the previous close; NSE lists no action"
                for f in flags
            ],
            "nse_price": float("nan"),
            "our_raw": [float(f.open) for f in flags],
            "our_adjusted": float("nan"),
            "factor": float("nan"),
        }
    )[REVIEW_COLUMNS]


def continuity_items(session: Session) -> pd.DataFrame:
    """Applied events whose adjusted ex-day move is still too big."""
    flagged, _checked = continuity_suspects(session)
    if flagged.empty:
        return _empty()
    return pd.DataFrame(
        {
            "symbol": flagged["symbol"],
            "event_date": flagged["date"],
            "reason": REASON_CONTINUITY,
            "detail": [
                f"after applying factor {factor:g} the ex-day move is still {ret:+.1%}"
                for factor, ret in zip(flagged["factor"], flagged["adjusted_return"], strict=True)
            ],
            "nse_price": float("nan"),
            "our_raw": flagged["close"],
            "our_adjusted": float("nan"),
            "factor": flagged["factor"],
        }
    )[REVIEW_COLUMNS]


def build_review_list(session: Session, official: pd.DataFrame, file_date: date) -> pd.DataFrame:
    """All review items, one table: NSE disagreements, unexplained gaps, continuity suspects."""
    parts = [
        week52_mismatches(session, official, file_date, load_chains_from_db(session)),
        unexplained_gaps(session),
        continuity_items(session),
    ]
    parts = [part for part in parts if not part.empty]
    if not parts:
        return _empty()
    return pd.concat(parts, ignore_index=True).sort_values(["reason", "symbol", "event_date"])


def write_review_list(session: Session, official: pd.DataFrame, file_date: date) -> int:
    """Build the list and save it to ``data/review/review_list.csv``. Returns the item count."""
    result = build_review_list(session, official, file_date).reset_index(drop=True)
    path = settings.REVIEW_DIR / "review_list.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(path, index=False)
    kept = update_history(result, file_date)
    logger.info(
        "Review list: %d item(s) written to %s (%d in the history)", len(result), path, kept
    )
    return len(result)
