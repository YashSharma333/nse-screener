"""RS Rating (1 to 99): a stock's 12-month strength ranked against every other stock that day."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.computation import cache_reader
from src.computation.rs_rating import attach_rs_rating, rs_rating, rs_score
from src.conditions import evaluate, parse_condition
from src.conditions.nodes import ConditionError
from src.conditions.scan import scan
from src.db.data_service import build_rs_rating_cache

DAYS = list(pd.bdate_range("2024-01-01", periods=300).date)
LAST = DAYS[-1]


def _closes(symbol: str, drift: float, seed: int, days: int = 300) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, 0.01, days)))
    return pd.DataFrame({"symbol": symbol, "date": DAYS[:days], "close": close})


def _market(n_eq: int = 130, n_sm: int = 3) -> pd.DataFrame:
    frames = []
    for number in range(n_eq):
        frame = _closes(f"E{number:03d}", 0.0004 * (number - n_eq / 2) / 10, seed=number)
        frame["series"] = "EQ"
        frames.append(frame)
    for number in range(n_sm):
        frame = _closes(f"M{number:03d}", 0.01, seed=900 + number)
        frame["series"] = "SM"
        frames.append(frame)
    table = pd.concat(frames, ignore_index=True)
    table["open"] = table["high"] = table["low"] = table["close"]
    table["volume"] = 1000.0
    table["market_cap"] = 1e10
    return table.sort_values(["symbol", "date"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# rs_score
# ---------------------------------------------------------------------------
def test_the_score_is_the_weighted_return_over_four_windows() -> None:
    frame = _closes("AAA", 0.001, seed=1)
    close = frame["close"].to_numpy()
    last = len(close) - 1
    expected = sum(
        weight * (close[last] / close[last - length] - 1)
        for length, weight in ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))
    )
    assert rs_score(frame).iloc[-1] == pytest.approx(expected)


def test_a_stock_has_no_score_before_its_253rd_close() -> None:
    score = rs_score(_closes("AAA", 0.001, seed=1))
    assert score.iloc[:252].isna().all()
    assert score.iloc[252:].notna().all()


def test_the_score_looks_back_inside_each_stock_only() -> None:
    first = _closes("AAA", 0.001, seed=1)
    second = _closes("BBB", 0.002, seed=2, days=100)  # a young stock listed after AAA's rows
    both = pd.concat([first, second], ignore_index=True)
    score = rs_score(both)
    assert score[both["symbol"] == "BBB"].isna().all()  # 100 closes: no score, not AAA's history


def test_the_score_on_a_day_ignores_later_days() -> None:
    frame = _closes("AAA", 0.001, seed=1)
    full = rs_score(frame)
    cut = rs_score(frame.iloc[:280])
    pd.testing.assert_series_equal(cut, full.iloc[:280])


# ---------------------------------------------------------------------------
# rs_rating
# ---------------------------------------------------------------------------
def _scores(values: list[float], day: date = LAST) -> pd.DataFrame:
    return pd.DataFrame(
        {"symbol": [f"S{i:03d}" for i in range(len(values))], "date": day, "score": values}
    )


def test_the_weakest_stock_gets_1_and_the_strongest_99() -> None:
    frame = _scores(list(np.linspace(-0.5, 2.0, 200)))
    rating = rs_rating(frame)
    assert rating.iloc[0] == pytest.approx(1.0)
    assert rating.iloc[-1] == pytest.approx(99.0)
    assert rating.between(1, 99).all()
    assert rating.is_monotonic_increasing


def test_equal_scores_get_the_same_rating() -> None:
    values = list(np.linspace(0, 1, 150))
    values[10] = values[11] = values[12] = 0.5
    rating = rs_rating(_scores(values))
    assert rating.iloc[10] == rating.iloc[11] == rating.iloc[12]


def test_all_stocks_tied_get_a_rating_in_the_middle_not_1_or_99() -> None:
    rating = rs_rating(_scores([0.3] * 120))
    assert (rating == 50.0).all()


def test_a_day_with_fewer_than_the_minimum_stocks_gets_no_rating() -> None:
    assert rs_rating(_scores(list(np.linspace(0, 1, 99)))).isna().all()
    assert rs_rating(_scores(list(np.linspace(0, 1, 100)))).notna().all()


def test_stocks_without_a_score_get_none_and_do_not_count_as_ranked() -> None:
    values = list(np.linspace(0, 1, 100)) + [float("nan")] * 50
    rating = rs_rating(_scores(values))
    assert rating.iloc[:100].notna().all()
    assert rating.iloc[100:].isna().all()
    assert rating.iloc[0] == pytest.approx(1.0)  # the 50 empty ones did not push it up


def test_each_day_is_ranked_on_its_own() -> None:
    first = _scores(list(np.linspace(0, 1, 100)), day=DAYS[0])
    second = _scores(list(np.linspace(5, 6, 100))[::-1], day=DAYS[1])
    rating = rs_rating(pd.concat([first, second], ignore_index=True))
    assert rating.iloc[0] == pytest.approx(1.0)  # lowest on day one
    assert rating.iloc[100] == pytest.approx(99.0)  # highest on day two


def test_the_minimum_must_be_at_least_two() -> None:
    with pytest.raises(ValueError, match="min_stocks"):
        rs_rating(_scores([1.0, 2.0]), min_stocks=1)


# ---------------------------------------------------------------------------
# the file: build, read, attach
# ---------------------------------------------------------------------------
@pytest.fixture
def market_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> pd.DataFrame:
    table = _market()
    path = tmp_path / "indicators.parquet"
    pq.write_table(pa.Table.from_pandas(table, preserve_index=False), path, row_group_size=4000)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "RS_RATING_CACHE_PATH", tmp_path / "rs_rating.parquet")
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "benchmarks.parquet")
    return table


def test_the_build_ranks_only_eq_stocks_and_saves_one_row_per_scored_day(market_cache) -> None:
    path = build_rs_rating_cache()
    assert path == settings.RS_RATING_CACHE_PATH
    rs = cache_reader.read_rs_rating()
    assert list(rs.columns) == ["symbol", "date", "rs_rating"]
    assert not rs["symbol"].str.startswith("M").any()  # the SM stocks are not ranked
    assert rs["rs_rating"].between(1, 99).all()
    assert rs["date"].min() == DAYS[252]  # nothing before a 253rd close
    last_day = rs[rs["date"] == LAST]
    assert len(last_day) == 130
    assert last_day["rs_rating"].min() == pytest.approx(1.0)
    assert last_day["rs_rating"].max() == pytest.approx(99.0)


def test_the_build_gives_the_same_file_twice(market_cache) -> None:
    build_rs_rating_cache()
    first = cache_reader.read_rs_rating()
    build_rs_rating_cache()
    pd.testing.assert_frame_equal(first, cache_reader.read_rs_rating())


def test_a_cache_with_too_few_eq_stocks_writes_no_rating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = _market(n_eq=50, n_sm=0)
    path = tmp_path / "indicators.parquet"
    pq.write_table(pa.Table.from_pandas(table, preserve_index=False), path)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "RS_RATING_CACHE_PATH", tmp_path / "rs_rating.parquet")
    assert build_rs_rating_cache() is None
    assert cache_reader.read_rs_rating().empty


def test_reading_a_missing_file_gives_an_empty_table() -> None:
    rs = cache_reader.read_rs_rating()
    assert rs.empty
    assert list(rs.columns) == ["symbol", "date", "rs_rating"]


def test_attach_adds_the_rating_by_symbol_and_day_and_keeps_the_row_order() -> None:
    table = pd.DataFrame(
        {"symbol": ["A", "A", "B"], "date": [DAYS[1], DAYS[2], DAYS[1]], "close": [1.0, 2.0, 3.0]}
    )
    rs = pd.DataFrame({"symbol": ["A", "B"], "date": [DAYS[2], DAYS[1]], "rs_rating": [80.0, 40.0]})
    out = attach_rs_rating(table, rs)
    assert out["rs_rating"].isna().tolist() == [True, False, False]
    assert out["rs_rating"].dropna().tolist() == [80.0, 40.0]
    assert out["symbol"].tolist() == ["A", "A", "B"]
    assert "rs_rating" not in table.columns  # the caller's table is not changed


# ---------------------------------------------------------------------------
# the condition engine
# ---------------------------------------------------------------------------
STRONG = parse_condition(
    {
        "type": "compare",
        "op": ">=",
        "left": {"type": "field", "name": "rs_rating"},
        "right": {"type": "number", "value": 90},
    }
)


def test_a_condition_can_read_the_rating_as_a_field() -> None:
    assert STRONG.left.name == "rs_rating"


def test_evaluate_without_the_rating_column_says_how_to_build_it() -> None:
    table = pd.DataFrame({"symbol": ["A"], "date": [LAST], "close": [1.0]})
    with pytest.raises(ConditionError, match="RS Rating is not built"):
        evaluate(STRONG, table)


def test_days_ago_on_the_rating_looks_back_inside_each_stock() -> None:
    node = parse_condition(
        {
            "type": "compare",
            "op": ">=",
            "left": {"type": "field", "name": "rs_rating", "days_ago": 1},
            "right": {"type": "number", "value": 50},
        }
    )
    table = pd.DataFrame(
        {
            "symbol": ["A", "A", "B", "B"],
            "date": [DAYS[0], DAYS[1], DAYS[0], DAYS[1]],
            "rs_rating": [60.0, 10.0, 20.0, 99.0],
        }
    )
    assert evaluate(node, table).tolist() == [False, True, False, False]


def test_a_scan_keeps_the_stocks_above_the_rating(market_cache) -> None:
    build_rs_rating_cache()
    result = scan(STRONG, on_day=LAST)
    rs = cache_reader.read_rs_rating()
    expected = set(rs[(rs["date"] == LAST) & (rs["rs_rating"] >= 90)]["symbol"])
    assert set(result.rows["symbol"]) == expected
    assert 0 < len(expected) < 130


def test_a_scan_without_the_file_stops_with_the_build_hint(market_cache) -> None:
    with pytest.raises(ConditionError, match="RS Rating is not built"):
        scan(STRONG, on_day=LAST)


def test_the_rating_is_the_same_on_a_past_day_whatever_comes_after(market_cache) -> None:
    build_rs_rating_cache()
    past = DAYS[270]
    first = set(scan(STRONG, on_day=past).rows["symbol"])
    rs = cache_reader.read_rs_rating()
    assert first == set(rs[(rs["date"] == past) & (rs["rs_rating"] >= 90)]["symbol"])


def test_the_web_catalog_does_not_offer_the_rating_until_the_web_app_accepts_it() -> None:
    from api.catalog import build_catalog

    assert "rs_rating" not in build_catalog()["fields"]  # web FIELD_NAMES would reject the node
    assert "close" in build_catalog()["fields"]


# ---------------------------------------------------------------------------
# review fixes: cache token, a failed build, one lookup per scan, only the symbols asked for
# ---------------------------------------------------------------------------
def test_the_cache_token_changes_when_the_rating_file_changes(market_cache) -> None:
    import os

    before = cache_reader.cache_token()
    build_rs_rating_cache()
    built = cache_reader.cache_token()
    assert built != before
    path = settings.RS_RATING_CACHE_PATH
    stamp = path.stat().st_mtime_ns + 5_000_000_000
    os.utime(path, ns=(stamp, stamp))
    assert cache_reader.cache_token() != built


def test_a_failed_rating_build_removes_the_old_file_instead_of_leaving_it_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.db import data_service

    stale = tmp_path / "rs_rating.parquet"
    stale.write_bytes(b"old ratings")
    monkeypatch.setattr(settings, "RS_RATING_CACHE_PATH", stale)

    def boom() -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(data_service, "build_rs_rating_cache", boom)
    data_service.refresh_rs_rating_cache()  # must not raise
    assert not stale.exists()


def test_a_prepared_lookup_gives_the_same_column_as_the_table() -> None:
    from src.computation.rs_rating import prepare_rs_rating

    table = pd.DataFrame(
        {"symbol": ["A", "A", "B"], "date": [DAYS[1], DAYS[2], DAYS[1]], "close": [1.0, 2.0, 3.0]}
    )
    rs = pd.DataFrame({"symbol": ["A", "B"], "date": [DAYS[2], DAYS[1]], "rs_rating": [80.0, 40.0]})
    pd.testing.assert_frame_equal(
        attach_rs_rating(table, rs), attach_rs_rating(table, prepare_rs_rating(rs))
    )


def test_a_scan_prepares_the_rating_lookup_once_not_once_per_batch(
    market_cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.conditions.scan as scan_module

    build_rs_rating_cache()
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    calls = []
    real = scan_module.prepare_rs_rating
    monkeypatch.setattr(scan_module, "prepare_rs_rating", lambda rs: calls.append(1) or real(rs))
    scan(STRONG, on_day=LAST)
    assert calls == [1]


def test_the_rating_file_can_be_read_for_some_symbols_only(market_cache) -> None:
    build_rs_rating_cache()
    rs = cache_reader.read_rs_rating(symbols=["E000", "E001"])
    assert set(rs["symbol"]) == {"E000", "E001"}
    assert len(rs) > 0


def test_explaining_one_stock_reads_only_that_stocks_ratings(
    market_cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.conditions.scan import explain

    build_rs_rating_cache()
    seen = []
    real = cache_reader.read_rs_rating
    monkeypatch.setattr(
        cache_reader, "read_rs_rating", lambda symbols=None: seen.append(symbols) or real(symbols)
    )
    history = market_cache[market_cache["symbol"] == "E005"]
    lines = explain(STRONG, history)
    assert lines
    assert [sorted(s) for s in seen] == [["E005"]]


def test_explaining_a_stock_without_ratings_says_not_passed_instead_of_not_built(
    market_cache,
) -> None:
    from src.conditions.scan import explain

    build_rs_rating_cache()  # M000 is an SM stock: ranked never
    lines = explain(STRONG, market_cache[market_cache["symbol"] == "M000"])
    assert [line["passed"] for line in lines] == [False]
