"""
Trial run for an adjustment override: "what would happen if I set this event to X?"
===================================================================================
The review list shows where our adjusted prices need a decision. Before a decision is recorded it
is tried here, on a copy: nothing is stored or changed. A proposal is a stock, an ex-date and an
action (``apply`` with a factor, or ``ignore`` = no event, the same two actions as
``config/adjustment_overrides.csv``).

Two checks, the same ones we already use on real data:

* **ex-day move**: ``close / (previous close x factor) - 1`` must stay within
  ``CONTINUITY_MAX_MOVE`` (a normal day), see ``src/etl/continuity.py``.
* **NSE 52-week days**: on each extreme day in NSE's file that lies BEFORE the event, our adjusted
  price must equal NSE's (``CROSSCHECK_TOLERANCE_PCT``), see ``src/etl/review_list.py``. Days after
  the event are the same with or without it, so they are no evidence and are not counted.

``passed`` means no check failed and at least one succeeded. A check with no data is ``None``
("no evidence"), never a pass.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, DailyPrice
from src.etl.review_list import nse_day_rows
from src.ingestion.renames import family, load_chains_from_db

ACTIONS = ("apply", "ignore")
CHECK_MOVE = "ex-day move"
CHECK_NSE = "NSE 52-week days"


@dataclass(frozen=True)
class TrialCheck:
    """One check: ``ok`` is True, False, or None when there is nothing to check against."""

    name: str
    ok: bool | None
    before: str  # how it looks with today's events
    after: str  # how it looks with the proposal


@dataclass(frozen=True)
class TrialResult:
    """The outcome of one trial. ``symbol`` is the stored name that has the price row."""

    symbol: str
    event_date: date
    action: str
    factor: float | None
    checks: tuple[TrialCheck, ...]
    passed: bool

    def to_dict(self) -> dict:
        """Plain values, ready for JSON (dates as text)."""
        data = asdict(self)
        data["event_date"] = self.event_date.isoformat()
        data["checks"] = [asdict(check) for check in self.checks]
        return data


def ratio_to_factor(kind: str, first: float, second: float) -> float:
    """The factor older prices are multiplied by, from the ratio as people say it.

    * ``split``: ``first`` old share(s) become ``second`` new ones (1 and 5: a 1:5 split, 0.2).
    * ``bonus``: ``second`` free share(s) for every ``first`` held (1 and 1: 0.5).
    * ``consolidation``: ``first`` old shares become ``second`` (10 and 1: factor 10).
    Rights issues are not a plain ratio (they depend on the issue price), so they are not here.
    """
    if not (first > 0 and second > 0):
        raise ValueError("both numbers of a ratio must be above 0")
    if kind in ("split", "consolidation"):
        return first / second
    if kind == "bonus":
        return first / (first + second)
    raise ValueError(f"ratio kind must be split, bonus or consolidation, got '{kind}'")


def _ex_day_closes(
    session: Session, names: set[str], event_date: date
) -> tuple[str, float, float | None]:
    """The stored name with a price row on ``event_date``, its close, and the previous close."""
    rows = session.execute(
        select(DailyPrice.symbol, DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.symbol.in_(names), DailyPrice.date <= event_date)
        .order_by(DailyPrice.date.desc())
    ).all()
    on_day = [row for row in rows if row.date == event_date]
    if not on_day:
        raise ValueError(f"no price row for {sorted(names)} on {event_date}")
    symbol = on_day[0].symbol
    earlier = [row for row in rows if row.symbol == symbol and row.date < event_date]
    prior = float(earlier[0].close) if earlier else None
    return symbol, float(on_day[0].close), prior


def _move(close: float, prior: float | None, factor: float) -> float | None:
    """The adjusted ex-day return for ``factor`` (None without a previous close)."""
    return None if prior is None else close / (prior * factor) - 1


def _fmt(move: float | None) -> str:
    return "no previous close" if move is None else f"{move:+.1%}"


def _move_check(close: float, prior: float | None, before: float, after: float) -> TrialCheck:
    new_move = _move(close, prior, after)
    ok = None if new_move is None else abs(new_move) <= settings.CONTINUITY_MAX_MOVE
    return TrialCheck(CHECK_MOVE, ok, _fmt(_move(close, prior, before)), _fmt(new_move))


def _nse_check(
    session: Session,
    official: pd.DataFrame | None,
    file_date: date | None,
    names: set[str],
    symbol: str,
    event_date: date,
    action: str,
    factor: float | None,
) -> TrialCheck:
    """Our adjusted price vs NSE on NSE's extreme days before the event, now and trial."""
    if official is None or official.empty or file_date is None:
        return TrialCheck(CHECK_NSE, None, "no NSE file", "no NSE file")
    chains = load_chains_from_db(session)
    ours = official[official["symbol"].map(lambda s: bool(names & family(s, chains)))]

    rows = session.execute(
        select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor).where(
            AdjFactor.symbol.in_(names),
            AdjFactor.ratio_kind == "material",
            AdjFactor.date <= file_date,
        )
    ).all()
    now = pd.DataFrame(rows, columns=["symbol", "event_date", "factor"])
    now["factor"] = now["factor"].astype(float)
    trial = now[~((now["symbol"] == symbol) & (now["event_date"] == event_date))]
    if action == "apply":
        proposal = pd.DataFrame([{"symbol": symbol, "event_date": event_date, "factor": factor}])
        trial = pd.concat([trial, proposal], ignore_index=True)

    def matches(events: pd.DataFrame) -> tuple[int, int]:
        found = nse_day_rows(session, ours, file_date, chains, events, only_with_events=False)
        if found.empty:
            return 0, 0
        affected = found[found["day"] < event_date]
        return int((~affected["off"]).sum()), len(affected)

    ok_now, total = matches(now)
    ok_trial, total_trial = matches(trial)
    if total_trial == 0:
        note = "no NSE extreme day before this event"
        return TrialCheck(CHECK_NSE, None, note, note)
    return TrialCheck(
        CHECK_NSE,
        ok_trial == total_trial,
        f"{ok_now} of {total} match",
        f"{ok_trial} of {total_trial} match",
    )


def trial_override(
    session: Session,
    symbol: str,
    event_date: date,
    action: str,
    factor: float | None = None,
    official: pd.DataFrame | None = None,
    file_date: date | None = None,
) -> TrialResult:
    """Run the checks for one proposal. Reads only; nothing is stored.

    ``official`` and ``file_date`` are NSE's parsed 52-week file and its date (without them only
    the ex-day move is checked). Raises ``ValueError`` for a bad action or factor, or when the
    stock has no price row on ``event_date`` (an override needs one).
    """
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {ACTIONS}, got '{action}'")
    if action == "apply" and not (factor is not None and factor > 0):
        raise ValueError(f"'apply' needs a factor above 0, got {factor}")
    if action == "ignore":
        factor = None

    names = family(symbol, load_chains_from_db(session))
    stored, close, prior = _ex_day_closes(session, names, event_date)

    current = session.scalar(
        select(AdjFactor.factor).where(
            AdjFactor.symbol == stored,
            AdjFactor.date == event_date,
            AdjFactor.ratio_kind == "material",
        )
    )
    now_factor = float(current) if current is not None else 1.0
    proposed = float(factor) if action == "apply" else 1.0

    checks = (
        _move_check(close, prior, now_factor, proposed),
        _nse_check(session, official, file_date, names, stored, event_date, action, factor),
    )
    passed = all(c.ok is not False for c in checks) and any(c.ok is True for c in checks)
    return TrialResult(stored, event_date, action, factor, checks, passed)
