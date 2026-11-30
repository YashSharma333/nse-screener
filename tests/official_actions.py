"""Small helpers for tests that need official corporate actions and price rows in SQLite."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db.models import AdjFactor, CorporateAction, DailyPrice
from src.etl.adjusted_prices import adjusted_prices


def add_official_action(
    session: Session,
    symbol: str,
    ex_date: date,
    factor: float | None = 0.5,
    action_type: str = "SPLIT",
    parse_status: str = "exact",
    part_no: int = 0,
) -> None:
    """Insert one row of the official ``corporate_actions`` table (like the CA1 downloader)."""
    session.add(
        CorporateAction(
            symbol=symbol,
            ex_date=ex_date,
            series="EQ",
            action_type=action_type,
            part_no=part_no,
            subject=f"test {action_type}",
            subject_hash=f"{symbol}-{ex_date}-{action_type}-{part_no}",
            price_factor=factor,
            parse_status=parse_status,
        )
    )
    session.flush()


def add_rights_action(
    session: Session, symbol: str, ex_date: date, subject: str, face_value: float = 10.0
) -> None:
    """Insert one RIGHTS row as the downloader stores it: status needs_review, no factor."""
    session.add(
        CorporateAction(
            symbol=symbol,
            ex_date=ex_date,
            series="EQ",
            action_type="RIGHTS",
            part_no=0,
            subject=subject,
            subject_hash=f"{symbol}-{ex_date}-rights",
            face_value=face_value,
            parse_status="needs_review",
        )
    )
    session.flush()


def add_placeholder_action(session: Session) -> None:
    """Make the official table non-empty without any price effect (a dividend for no stock)."""
    add_official_action(
        session,
        "NOSUCHSTOCK",
        date(2000, 1, 1),
        factor=None,
        action_type="DIVIDEND",
        parse_status="info",
    )


def add_prices(
    session: Session, symbol: str, closes: list[float], start: date = date(2024, 1, 1)
) -> list[date]:
    """Insert one daily row per close (open = high = low = close). Returns the dates used."""
    days = [start + timedelta(days=i) for i in range(len(closes))]
    for i, (day, close) in enumerate(zip(days, closes, strict=True)):
        session.add(
            DailyPrice(
                symbol=symbol,
                date=day,
                open=close,
                high=close,
                low=close,
                close=close,
                prev_close=closes[max(i - 1, 0)],
                volume=1000,
            )
        )
    session.flush()
    return days


def adjusted_frame(session: Session) -> pd.DataFrame:
    """Adjusted prices of every stored row, computed like production does: raw prices plus the
    applied events in ``adj_factors`` (run ``refresh_adjustment_events`` first)."""
    columns = ["symbol", "date", "open", "high", "low", "close", "volume"]
    raw = pd.DataFrame(
        session.execute(
            select(*[getattr(DailyPrice, name) for name in columns]).order_by(
                DailyPrice.symbol, DailyPrice.date
            )
        ).all(),
        columns=columns,
    )
    raw[["open", "high", "low", "close", "volume"]] = raw[
        ["open", "high", "low", "close", "volume"]
    ].astype(float)
    events = pd.DataFrame(
        session.execute(
            select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor, AdjFactor.ratio_kind)
        ).all(),
        columns=["symbol", "date", "factor", "ratio_kind"],
    )
    events["factor"] = events["factor"].astype(float)
    return adjusted_prices(raw, events).reset_index(drop=True)


def adjusted_closes(session: Session, symbol: str | None = None) -> list[float]:
    """Adjusted closes, oldest first (all symbols, or one)."""
    frame = adjusted_frame(session)
    if symbol is not None:
        frame = frame[frame["symbol"] == symbol]
    return frame["close"].tolist()
