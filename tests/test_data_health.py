"""scripts/data_health.py: read-only data checks, each proven with one injected defect.

The clean world: 3 stocks (AAA, BBB, CCC) on 30 calendar days in March 2024 (every day counts
as a trading day here), one 2:1 split for AAA, all five benchmark indices on every day, market
cap on every EQ row, and an indicator cache built by the real code. On it every check passes.
Each defect test breaks one thing and expects exactly that check to FAIL.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from config import settings
from scripts import data_health
from src.db.data_service import compute_market_indicators, get_db_cache_metadata
from src.db.models import AdjFactor, Base, BenchmarkPrice, DailyPrice, Security, SymbolChange
from src.etl.adjusted_prices import adjusted_prices
from src.ingestion.benchmark import INDEX_NAME_NORMALIZATION
from src.ingestion.renames import join_renamed_stocks, load_chains_from_db

SYMBOLS = ["AAA", "BBB", "CCC"]
DAYS = [date(2024, 3, 1) + timedelta(days=i) for i in range(30)]
SPLIT_DAY = DAYS[10]


def add_prices(session: Session, symbol: str, days: list[date], base: float = 100.0) -> None:
    for i, day in enumerate(days):
        close = base + i
        if symbol == "AAA" and day < SPLIT_DAY:
            close *= 2  # raw prices before the 2:1 split are twice as high
        session.add(
            DailyPrice(
                symbol=symbol, date=day, series="EQ", isin=f"INE{symbol}01010",
                open=close, high=close + 1, low=close - 1, close=close, prev_close=close,
                volume=1000 + i, market_cap=1_000_000 + i,
            )
        )  # fmt: skip


def build_cache(session: Session) -> None:
    """Build the indicator cache exactly as the pipeline does: raw rows, events, indicators."""
    conn = session.connection()
    raw = pd.read_sql(text("SELECT * FROM daily_prices"), conn)
    raw["date"] = pd.to_datetime(raw["date"]).dt.date
    for column in ["open", "high", "low", "close", "prev_close", "volume", "market_cap"]:
        raw[column] = raw[column].astype(float)  # MySQL gives decimals; SQLite whole numbers
    events = pd.read_sql(text("SELECT symbol, date, factor FROM adj_factors"), conn)
    events["date"] = pd.to_datetime(events["date"]).dt.date
    events["factor"] = events["factor"].astype(float)
    raw, events = join_renamed_stocks(raw, events, load_chains_from_db(session))  # as the pipeline
    table = compute_market_indicators(adjusted_prices(raw, events))
    settings.INDICATORS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(settings.INDICATORS_CACHE_PATH, index=False)
    meta = get_db_cache_metadata(conn)
    settings.INDICATORS_CACHE_PATH.with_suffix(".meta.json").write_text(json.dumps(meta))


@pytest.fixture
def session():
    """The clean world described in the module docstring."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for symbol in SYMBOLS:
            db.add(Security(symbol=symbol, isin=f"INE{symbol}01010", series="EQ"))
            add_prices(db, symbol, DAYS)
        for index_code in INDEX_NAME_NORMALIZATION.values():
            for day in DAYS:
                db.add(BenchmarkPrice(index_code=index_code, date=day, close=1000, source="t"))
        db.add(AdjFactor(symbol="AAA", date=SPLIT_DAY, factor=0.5))
        db.commit()
        build_cache(db)
        yield db
    engine.dispose()  # close the SQLite connections (no ResourceWarning)


def statuses(session: Session) -> dict[str, str]:
    return {r.name: r.status for r in data_health.run_checks(session)}


def test_clean_data_has_no_fail_and_exit_code_0(session: Session) -> None:
    results = statuses(session)
    assert "FAIL" not in results.values(), results
    assert set(results) >= {
        "duplicate_rows", "ohlc", "volume", "rows_per_date", "benchmark_dates", "calendar_gaps",
        "symbol_gaps", "cache_meta", "cache_prices", "cache_indicators", "market_cap",
        "stale_securities", "orphan_prices", "isin_text", "adj_continuity",
    }  # fmt: skip
    assert data_health.main(session=session) == 0
    report = pd.read_csv(settings.REPORTS_DIR / "data_health.csv")
    assert set(report["status"]) <= {"PASS", "WARN", "INFO"}


# --- one defect per check -------------------------------------------------------------------


def duplicate_row(db: Session) -> None:
    """SQLite enforces the unique key; copy the table without it to fake a broken database."""
    db.execute(text("ALTER TABLE daily_prices RENAME TO old_prices"))
    db.execute(text("CREATE TABLE daily_prices AS SELECT * FROM old_prices"))
    db.execute(text("INSERT INTO daily_prices SELECT * FROM old_prices WHERE id = 1"))


def high_below_low(db: Session) -> None:
    db.execute(text("UPDATE daily_prices SET high = 1, low = 5 WHERE id = 3"))


def negative_volume(db: Session) -> None:
    db.execute(text("UPDATE daily_prices SET volume = -5 WHERE id = 4"))


def half_empty_day(db: Session) -> None:
    db.execute(
        text("DELETE FROM daily_prices WHERE date = :d AND symbol != 'AAA'"), {"d": DAYS[25]}
    )


def missing_index_day(db: Session) -> None:
    db.execute(
        text("DELETE FROM benchmark_prices WHERE index_code = 'NIFTY MIDCAP 150' AND date = :d"),
        {"d": DAYS[12]},
    )


def missing_trading_day(db: Session) -> None:
    db.execute(text("DELETE FROM daily_prices WHERE date = :d"), {"d": DAYS[15]})
    db.execute(text("DELETE FROM benchmark_prices WHERE date = :d"), {"d": DAYS[15]})


def stale_cache_meta(db: Session) -> None:
    meta_path = settings.INDICATORS_CACHE_PATH.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text())
    meta["db_max_date"] = "2024-03-05"
    meta_path.write_text(json.dumps(meta))


def _edit_cache(change: Callable[[pd.DataFrame], None]) -> None:
    table = pd.read_parquet(settings.INDICATORS_CACHE_PATH)
    change(table)
    table.to_parquet(settings.INDICATORS_CACHE_PATH, index=False)


def wrong_cached_price(db: Session) -> None:
    def double_first_aaa_close(t: pd.DataFrame) -> None:
        t.loc[t.index[t["symbol"] == "AAA"][0], "close"] *= 2

    _edit_cache(double_first_aaa_close)


def wrong_cached_indicator(db: Session) -> None:
    def bump_last_sma(t: pd.DataFrame) -> None:
        t.loc[t.index[-1], "sma_close_20"] += 1.0

    _edit_cache(bump_last_sma)


def market_cap_lost_but_in_pr_bundle(db: Session) -> None:
    day = DAYS[20]
    db.execute(
        text("UPDATE daily_prices SET market_cap = NULL WHERE symbol = 'BBB' AND date = :d"),
        {"d": day},
    )
    settings.MCAP_DIR.mkdir(parents=True, exist_ok=True)
    pr_bundle = pd.DataFrame(
        {"date": [day], "symbol": ["BBB"], "series": ["EQ"], "market_cap": [123.0]}
    )
    pr_bundle.to_parquet(settings.MCAP_DIR / f"{day.isoformat()}.parquet", index=False)


def security_stopped_trading(db: Session) -> None:
    db.add(Security(symbol="DDD", isin="INEDDD01010", series="EQ"))  # status defaults to active
    add_prices(db, "DDD", DAYS[:5])


def recent_prices_without_security(db: Session) -> None:
    add_prices(db, "EEE", DAYS)


def isin_written_as_nan(db: Session) -> None:
    db.execute(text("UPDATE securities SET isin = 'nan' WHERE symbol = 'CCC'"))


DEFECTS = {
    "duplicate_rows": duplicate_row,
    "ohlc": high_below_low,
    "volume": negative_volume,
    "rows_per_date": half_empty_day,
    "benchmark_dates": missing_index_day,
    "calendar_gaps": missing_trading_day,
    "cache_meta": stale_cache_meta,
    "cache_prices": wrong_cached_price,
    "cache_indicators": wrong_cached_indicator,
    "market_cap": market_cap_lost_but_in_pr_bundle,
    "stale_securities": security_stopped_trading,
    "orphan_prices": recent_prices_without_security,
    "isin_text": isin_written_as_nan,
}


@pytest.mark.parametrize("check", DEFECTS)
def test_each_injected_defect_fails_its_check(session: Session, check: str) -> None:
    DEFECTS[check](session)
    session.commit()

    results = data_health.run_checks(session)
    failed = next(r for r in results if r.name == check)

    assert failed.status == "FAIL", failed
    assert failed.count >= 1
    assert data_health.main(session=session) == 1


def test_failing_checks_show_sample_rows(session: Session) -> None:
    high_below_low(session)
    session.commit()
    ohlc = next(r for r in data_health.run_checks(session) if r.name == "ohlc")
    assert ohlc.sample is not None and len(ohlc.sample) == 1
    assert {"symbol", "date", "high", "low"} <= set(ohlc.sample.columns)


def test_a_suspended_stock_is_a_warning_not_a_failure(session: Session) -> None:
    """Gaps inside one stock's history happen (suspensions): listed, never a FAIL."""
    session.execute(
        text("DELETE FROM daily_prices WHERE symbol = 'BBB' AND date = :d"), {"d": DAYS[8]}
    )
    session.commit()
    gaps = next(r for r in data_health.run_checks(session) if r.name == "symbol_gaps")
    assert gaps.status == "WARN"
    assert list(gaps.sample["symbol"]) == ["BBB"]


def test_a_recent_missing_day_is_a_warning_not_a_failure(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: a weekend just before a Monday load is not a FAIL (seen on 1 Dec 2026).

    A missing file from the last 3 days is never saved as a holiday (NSE may publish late),
    so such a day stays a gap until a later --update rechecks it. That is expected: WARN.
    """
    yesterday = date.today() - timedelta(days=1)
    # The test world lives in 2024, so the gap list is given directly (a real today row would
    # turn every day since 2024 into a gap).
    monkeypatch.setattr(data_health, "find_price_gaps", lambda s: [yesterday])

    gaps = data_health.check_calendar_gaps(session)

    assert gaps.status == "WARN", gaps
    assert list(gaps.sample["date"]) == [yesterday]


def test_an_old_missing_day_still_fails_next_to_a_recent_one(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the recent days are excused: an old unexplained gap stays a FAIL."""
    yesterday = date.today() - timedelta(days=1)
    monkeypatch.setattr(data_health, "find_price_gaps", lambda s: [DAYS[15], yesterday])

    gaps = data_health.check_calendar_gaps(session)

    assert gaps.status == "FAIL", gaps
    assert gaps.count == 1  # only the old day counts; the recent one is listed, not counted


def test_null_market_cap_not_in_the_pr_bundle_is_only_a_warning(session: Session) -> None:
    """NSE simply had no value: market cap stays NULL and is never guessed."""
    session.execute(text("UPDATE daily_prices SET market_cap = NULL WHERE id = 7"))
    session.commit()
    mcap = next(r for r in data_health.run_checks(session) if r.name == "market_cap")
    assert mcap.status == "WARN"


def test_old_delisted_prices_without_a_security_are_a_warning(session: Session) -> None:
    """A stock that stopped trading long ago may be missing from today's listing master."""
    add_prices(session, "OLD", DAYS[:3])
    session.commit()
    orphans = next(r for r in data_health.run_checks(session) if r.name == "orphan_prices")
    assert orphans.status == "WARN"


def test_the_checks_never_write_to_the_database(session: Session) -> None:
    before = session.execute(text("SELECT COUNT(*), SUM(close) FROM daily_prices")).one()
    data_health.run_checks(session)
    after = session.execute(text("SELECT COUNT(*), SUM(close) FROM daily_prices")).one()
    assert before == after
    assert not session.new and not session.dirty and not session.deleted


def test_data_health_flag_exits_1_when_a_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    import run_pipeline

    monkeypatch.setattr("scripts.data_health.main", lambda: 1)
    monkeypatch.setattr(run_pipeline, "setup_logging", lambda: None)
    with pytest.raises(SystemExit) as stopped:
        run_pipeline.main(["--data-health"])
    assert stopped.value.code == 1


def test_data_health_flag_exits_normally_when_all_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    import run_pipeline

    monkeypatch.setattr("scripts.data_health.main", lambda: 0)
    monkeypatch.setattr(run_pipeline, "setup_logging", lambda: None)
    run_pipeline.main(["--data-health"])  # no SystemExit


def test_settings_have_the_documented_defaults() -> None:
    assert settings.DATA_HEALTH_SAMPLE_SYMBOLS == 20
    assert settings.DATA_HEALTH_MIN_DAY_SHARE == 0.5
    assert settings.DATA_HEALTH_DAY_WINDOW == 20
    assert settings.DATA_HEALTH_SEED == 7
    assert settings.DATA_HEALTH_SAMPLE_ROWS == 5
    assert settings.DATA_HEALTH_CONTINUITY_MIN_PASS_PCT == 97.0
    assert settings.DATA_HEALTH_CONTINUITY_MIN_EVENTS == 10


def test_samples_are_capped_and_the_sampled_stocks_repeat(session: Session, monkeypatch) -> None:
    """The printed sample stops at DATA_HEALTH_SAMPLE_ROWS; the seed picks the same stocks."""
    monkeypatch.setattr(settings, "DATA_HEALTH_SAMPLE_ROWS", 1)
    session.execute(text("UPDATE daily_prices SET high = 1, low = 5 WHERE id IN (3, 4, 5)"))
    session.commit()
    ohlc = next(r for r in data_health.run_checks(session) if r.name == "ohlc")
    assert ohlc.count == 3 and len(ohlc.sample) == 1
    assert data_health._sample_symbols(session) == data_health._sample_symbols(session)


def test_a_symbol_that_stopped_trading_days_ago_is_a_warning(session: Session) -> None:
    """NSE drops a delisted stock or an expired rights ticker from its listing file at once;
    only a symbol with a price on the latest trading date is a real gap in securities."""
    add_prices(session, "GONE-RE", DAYS[20:28])  # stopped 2 days before the last date
    session.commit()
    orphans = next(r for r in data_health.run_checks(session) if r.name == "orphan_prices")
    assert orphans.status == "WARN"


def test_a_renamed_stock_is_checked_through_its_old_name(session: Session) -> None:
    """OLDX -> NEWX: the cache holds one NEWX series of 30 days; the price and indicator checks
    read the old rows through the rename and still pass."""
    add_prices(session, "OLDX", DAYS[:15], base=50.0)
    add_prices(session, "NEWX", DAYS[15:], base=65.0)
    session.add(SymbolChange(old_symbol="OLDX", new_symbol="NEWX", effective_date=DAYS[15]))
    session.add(Security(symbol="NEWX", isin="INENEWX01010", series="EQ"))
    session.execute(text("UPDATE daily_prices SET isin = 'INEOLDX01010' WHERE symbol = 'OLDX'"))
    session.execute(text("UPDATE daily_prices SET isin = 'INEOLDX01028' WHERE symbol = 'NEWX'"))
    session.commit()
    build_cache(session)

    cached = pd.read_parquet(settings.INDICATORS_CACHE_PATH, columns=["symbol"])
    assert (cached["symbol"] == "NEWX").sum() == 30 and "OLDX" not in set(cached["symbol"])
    results = statuses(session)
    assert results["cache_prices"] == "PASS" and results["cache_indicators"] == "PASS"


def test_continuity_is_reported_per_series_and_a_clean_world_passes(session: Session) -> None:
    result = next(r for r in data_health.run_checks(session) if r.name == "adj_continuity")
    assert result.status == "PASS"
    assert "EQ 1 events, 0 flagged (100.0% pass)" in result.detail


def test_a_series_below_the_pass_rate_is_a_warning_not_a_failure(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BBB has smooth raw prices, so a made-up 0.5 factor leaves a +100% adjusted jump."""
    monkeypatch.setattr(settings, "DATA_HEALTH_CONTINUITY_MIN_EVENTS", 2)
    session.add(AdjFactor(symbol="BBB", date=SPLIT_DAY, factor=0.5))
    session.commit()
    build_cache(session)  # a new event makes the cache stale; rebuild so only continuity differs

    result = next(r for r in data_health.run_checks(session) if r.name == "adj_continuity")

    assert result.status == "WARN" and result.count == 1
    assert "EQ 2 events, 1 flagged (50.0% pass)" in result.detail
    assert data_health.main(session=session) == 0  # a WARN never fails the run


def test_a_small_series_is_shown_but_not_judged(session: Session) -> None:
    session.add(AdjFactor(symbol="BBB", date=SPLIT_DAY, factor=0.5))  # 1 of 2 events bad
    session.commit()
    result = next(r for r in data_health.run_checks(session) if r.name == "adj_continuity")
    assert result.status == "PASS"  # only 2 events: below DATA_HEALTH_CONTINUITY_MIN_EVENTS
    assert "1 flagged" in result.detail


def test_an_index_that_starts_late_is_not_missing_the_days_before_it_started(
    session: Session,
) -> None:
    """NSE publishes some indices only from a later date: no close before it is not a gap."""
    session.execute(
        text("DELETE FROM benchmark_prices WHERE index_code = 'NIFTY MIDCAP 150' AND date < :d"),
        {"d": DAYS[10]},
    )
    session.commit()

    result = next(r for r in data_health.run_checks(session) if r.name == "benchmark_dates")

    assert result.status == "PASS", result


def test_an_index_with_no_closes_at_all_still_fails(session: Session) -> None:
    """With no first date there is nothing to excuse: every price day is missing."""
    session.execute(text("DELETE FROM benchmark_prices WHERE index_code = 'NIFTY MIDCAP 150'"))
    session.commit()

    result = next(r for r in data_health.run_checks(session) if r.name == "benchmark_dates")

    assert result.status == "FAIL", result
