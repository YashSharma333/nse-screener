"""RS Rating (1 to 99): a stock's 12-month strength ranked against every other stock that day.

The score is the IBD-style weighted return over four windows (``settings.RS_RATING_WEIGHTS``).
Every window looks back inside ONE stock's own rows, so a young stock has no score until it has
enough closes, and the score on day ``t`` uses closes up to ``t`` only (no look-ahead). The rating
is the rank of the score among all stocks that have a score on that day, scaled to 1 (weakest)
to 99 (strongest); a day with too few scored stocks gets no rating (``RS_RATING_MIN_STOCKS``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings


def rs_score(df: pd.DataFrame) -> pd.Series:
    """The weighted return of each row of ``df`` (``symbol``, ``date``, ``close``; sorted by
    symbol, then date). NaN until the stock has a close for every window."""
    close = df["close"].astype(float)
    grouped = close.groupby(df["symbol"], sort=False)
    score = pd.Series(0.0, index=df.index)
    for length, weight in settings.RS_RATING_WEIGHTS:
        score = score + weight * (close / grouped.shift(length) - 1.0)
    return score.replace([np.inf, -np.inf], np.nan)


def rs_rating(frame: pd.DataFrame, min_stocks: int | None = None) -> pd.Series:
    """The 1 to 99 rating of each row of ``frame`` (``date``, ``score``), ranked per day.

    Equal scores share a rating (average rank). Rows without a score, and every row of a day
    with fewer than ``min_stocks`` scored rows, get NaN.
    """
    minimum = settings.RS_RATING_MIN_STOCKS if min_stocks is None else min_stocks
    if minimum < 2:
        raise ValueError("min_stocks must be at least 2: one stock cannot be ranked")
    per_day = frame["score"].groupby(frame["date"])
    ranked = per_day.transform("count")
    rank = per_day.rank(method="average")
    rating = 1.0 + 98.0 * (rank - 1.0) / (ranked - 1.0)
    return rating.where(ranked >= minimum)


def prepare_rs_rating(rs: pd.DataFrame) -> pd.Series:
    """``rs`` (``symbol``, ``date``, ``rs_rating``) as a lookup by (symbol, day). Build it once
    per scan and pass it to ``attach_rs_rating`` for every batch."""
    ratings = pd.Series(
        rs["rs_rating"].to_numpy(dtype=float),
        index=pd.MultiIndex.from_arrays([rs["symbol"], pd.to_datetime(rs["date"])]),
    )
    return ratings[~ratings.index.duplicated(keep="last")]


def attach_rs_rating(table: pd.DataFrame, rs: pd.DataFrame | pd.Series) -> pd.DataFrame:
    """A copy of ``table`` with the ``rs_rating`` column looked up by symbol and day (NaN where
    there is none). ``rs`` is the file's table, or the lookup from ``prepare_rs_rating`` (cheaper
    when many tables are attached). Row order is kept."""
    ratings = rs if isinstance(rs, pd.Series) else prepare_rs_rating(rs)
    keys = pd.MultiIndex.from_arrays([table["symbol"], pd.to_datetime(table["date"])])
    out = table.copy()
    out["rs_rating"] = ratings.reindex(keys).to_numpy()
    return out
