"""Benchmark performance tests for corporate actions adjustment engine (G7)."""

from __future__ import annotations

import time
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.db.models import Base
from src.etl.adjust import refresh_adjustment_events
from tests.official_actions import add_official_action, adjusted_frame


@pytest.mark.perf
def test_adjust_benchmark_sqlite_timing():
    """Time the events refresh and the adjusted-price calculation on 15,000 rows (SQLite).

    Synthetic dataset of 50 symbols x 300 days (small enough for every test run). Adjusted prices
    are computed, never stored, so the work is: refresh the events (reads only each symbol's first
    and last day) and apply them.
    """
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    n_symbols = 50
    n_days = 300
    split_day = 150
    start_date = date(2014, 1, 1)
    symbols = [f"SYM_{i:04d}" for i in range(n_symbols)]

    # Generate dates
    dates = [start_date + timedelta(days=i) for i in range(n_days)]

    # Fast bulk insertion using raw SQLite connection
    conn = engine.raw_connection()
    cursor = conn.cursor()

    # Pre-generate rows
    # 5 symbols have a 1:2 split at split_day
    split_symbols = set(symbols[:5])

    records = []
    for s_idx, sym in enumerate(symbols):
        base_price = 100.0 + (s_idx % 50) * 10.0
        has_split = sym in split_symbols
        for d_idx, d in enumerate(dates):
            if has_split and d_idx == split_day:
                prev_c = base_price * 0.5
                c = base_price * 0.5
            else:
                prev_c = base_price
                c = base_price

            records.append(
                (
                    sym,
                    d.isoformat(),
                    float(base_price),
                    float(base_price * 1.01),
                    float(base_price * 0.99),
                    float(c),
                    float(prev_c),
                    10000,
                )
            )

    cursor.executemany(
        """
        INSERT INTO daily_prices (
            symbol, date, open, high, low, close, prev_close, volume
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        records,
    )
    conn.commit()

    with Session(engine) as session:
        # The official list holds the 5 splits (ex-date = split_day)
        for sym in sorted(split_symbols):
            add_official_action(session, sym, dates[split_day], factor=0.5)
        session.commit()

        t0 = time.perf_counter()
        changed = refresh_adjustment_events(session=session)
        session.commit()
        events_seconds = time.perf_counter() - t0
        assert changed == len(split_symbols)

        t1 = time.perf_counter()
        adjusted = adjusted_frame(session)
        adjust_seconds = time.perf_counter() - t1

        # Rows before the split day are halved (raw 100 -> 50); the rest and every other
        # symbol are unchanged. (The synthetic raw price returns to 100 after the split day.)
        split_rows = adjusted[adjusted["symbol"] == symbols[0]].reset_index(drop=True)
        assert split_rows["close"].iloc[0] == 50.0
        assert split_rows["close"].iloc[split_day - 1] == 50.0
        assert split_rows["close"].iloc[split_day + 50] == 100.0
        assert adjusted[adjusted["symbol"] == symbols[10]]["close"].nunique() == 1
        assert len(adjusted) == n_symbols * n_days
        # Generous limit: a sign of an accidental slow path (row-by-row SQL), not a benchmark.
        assert events_seconds + adjust_seconds < 10.0
        print(  # noqa: T201
            f"events refresh {events_seconds:.2f}s, adjusted prices for {len(adjusted):,} rows "
            f"{adjust_seconds:.2f}s"
        )
