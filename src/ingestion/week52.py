"""
NSE's daily adjusted 52-week High/Low file (``CM_52_wk_High_low_DDMMYYYY.csv``)
===============================================================================
What the file holds: for every stock, the highest high and lowest low of about the last year,
adjusted by NSE for splits, bonuses and rights issues (not dividends), AND the day each one
happened. That makes it the one official answer key we have for adjusted prices: NSE publishes
no adjusted daily prices, but on the day of an extreme its adjusted price must equal ours.

This module only parses the file and reads its own date; ``scripts/crosscheck_52w.py`` downloads
it, checks that date against the requested day and compares the levels with our prices.
"""

from __future__ import annotations

import io
import logging
import re
from datetime import date, datetime

import pandas as pd

from config.settings import REGULAR_SERIES

logger = logging.getLogger(__name__)

# The file's own date on line 2, e.g. "Effective for 27-Nov-2026" or "Effective Date : 27-Nov-2026".
FILE_DATE_PATTERN = re.compile(r"(\d{2}-[A-Za-z]{3}-\d{4})")


def file_date(content: bytes | str) -> date | None:
    """The day the file says it is for (its second line); None when that line has no date.

    Why: NSE can answer a request with another day's file, so the caller compares this date
    with the day it asked for before trusting the numbers.
    """
    text = content.decode("utf-8-sig", errors="replace") if isinstance(content, bytes) else content
    lines = text.strip().splitlines()
    match = FILE_DATE_PATTERN.search(lines[1]) if len(lines) > 1 else None
    if match is None:
        return None
    return datetime.strptime(match.group(1), "%d-%b-%Y").date()


def _parse_day(df: pd.DataFrame, column: str) -> pd.Series:
    """The day of an extreme (``10-Mar-2026``) as a date; ``-`` or a missing column is NaT."""
    if column not in df.columns:
        return pd.Series(pd.NaT, index=df.index)
    return pd.to_datetime(df[column].str.strip(), format="%d-%b-%Y", errors="coerce").dt.date


def parse_52_wk_csv(content: bytes | str) -> pd.DataFrame:
    """Parse CM_52_wk_High_low_DDMMYYYY.csv content into a standardized DataFrame.

    Skips disclaimer and effective-date header lines, filters to regular series, and returns
    numeric official high and low columns plus the day each happened (``high_date``, ``low_date``).
    Both header spellings NSE has used are accepted.
    """
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    lines = text.strip().splitlines()
    if len(lines) < 3:
        return pd.DataFrame(
            columns=["symbol", "series", "official_high", "official_low", "high_date", "low_date"]
        )

    # Line 0 is disclaimer, Line 1 is effective date, Line 2 is CSV header
    data_stream = io.StringIO("\n".join(lines[2:]))
    df = pd.read_csv(data_stream, dtype=str)
    df.columns = [c.strip().replace('"', "") for c in df.columns]

    # NSE renamed "Adjusted 52_Week_High" to "Adjusted_52_Week_High" (around Sep 2025): read both.
    df.columns = [c.replace("Adjusted_52_Week", "Adjusted 52_Week") for c in df.columns]

    req_cols = ["SYMBOL", "SERIES", "Adjusted 52_Week_High", "Adjusted 52_Week_Low"]
    missing = [c for c in req_cols if c not in df.columns]
    if missing:
        raise ValueError(f"52-week file missing required columns: {missing}")

    df = df[df["SERIES"].isin(REGULAR_SERIES)].copy()
    df["symbol"] = df["SYMBOL"].str.strip().str.upper()
    df["series"] = df["SERIES"].str.strip()
    df["official_high"] = pd.to_numeric(
        df["Adjusted 52_Week_High"].str.strip().str.replace(",", ""), errors="coerce"
    )
    df["official_low"] = pd.to_numeric(
        df["Adjusted 52_Week_Low"].str.strip().str.replace(",", ""), errors="coerce"
    )
    df["high_date"] = _parse_day(df, "52_Week_High_Date")
    df["low_date"] = _parse_day(df, "52_Week_Low_DT")

    valid = df["symbol"].notna() & (df["symbol"] != "") & (df["official_high"] > 0)
    return df[valid][
        ["symbol", "series", "official_high", "official_low", "high_date", "low_date"]
    ].reset_index(drop=True)
