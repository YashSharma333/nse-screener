"""The five extra NSE indices (NEXT 50, 200, MIDCAP 100, SMALLCAP 100, TOTAL MARKET) and --refetch."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from src.ingestion import benchmark
from src.ingestion.benchmark import NSEIndexSource, canonical_index_code, load_benchmarks

FIXTURE_PATH = Path("tests/fixtures/ind_close_all_sample.csv")
DAY = date(2024, 10, 25)
NEW_CODES = {
    "NIFTY NEXT 50": 72738.85,
    "NIFTY 200": 14516.55,
    "NIFTY MIDCAP 100": 61866.15,
    "NIFTY SMALLCAP 100": 19659.15,
    "NIFTY TOTAL MARKET": 13519.7,
}


def serve(monkeypatch: pytest.MonkeyPatch, text: str) -> list[str]:
    asked: list[str] = []

    def fake_fetch(url, **kwargs):
        asked.append(url)
        return text.encode("utf-8")

    monkeypatch.setattr("src.ingestion.nse_files.fetch", fake_fetch)
    return asked


@pytest.mark.parametrize(
    ("spelling", "code"),
    [
        ("Nifty Next 50", "NIFTY NEXT 50"),
        ("Nifty 200", "NIFTY 200"),
        ("NIFTY Midcap 100", "NIFTY MIDCAP 100"),
        ("NIFTY Smallcap 100", "NIFTY SMALLCAP 100"),
        ("Nifty Total Market", "NIFTY TOTAL MARKET"),
        ("NIFTY_NEXT_50", "NIFTY NEXT 50"),
    ],
)
def test_nses_spelling_of_each_new_index_gets_one_code(spelling: str, code: str) -> None:
    assert canonical_index_code(spelling) == code
    assert code in benchmark.INDEX_NAME_NORMALIZATION.values()


def test_a_days_file_gives_all_ten_indices(tmp_path: Path, monkeypatch) -> None:
    serve(monkeypatch, FIXTURE_PATH.read_text())
    with patch("src.ingestion.benchmark._ensure_cache_dir", return_value=tmp_path):
        prices = NSEIndexSource().fetch_prices(DAY)
    assert prices is not None
    assert len(prices) == 10
    for code, close in NEW_CODES.items():
        assert prices[code] == close


def test_an_index_missing_from_a_days_file_has_no_value_that_day(
    tmp_path: Path, monkeypatch
) -> None:
    header, nifty_50, *_ = FIXTURE_PATH.read_text().splitlines()
    serve(monkeypatch, "\n".join([header, nifty_50]) + "\n")
    with patch("src.ingestion.benchmark._ensure_cache_dir", return_value=tmp_path):
        prices = NSEIndexSource().fetch_prices(DAY)
    assert prices == {"NIFTY 50": 24180.8}  # no zero, no copy of an older value


def test_refetch_ignores_the_day_cache_and_widens_it(tmp_path: Path, monkeypatch) -> None:
    old = pd.DataFrame(
        [{"index_code": "NIFTY 50", "close": 1.0, "date": DAY}]  # a day cached with 1 index
    )
    old.to_parquet(tmp_path / f"{DAY.isoformat()}.parquet", index=False)
    asked = serve(monkeypatch, FIXTURE_PATH.read_text())
    with patch("src.ingestion.benchmark._ensure_cache_dir", return_value=tmp_path):
        source = NSEIndexSource()
        assert source.fetch_prices(DAY) == {"NIFTY 50": 1.0}  # the cache answers
        assert asked == []
        widened = source.fetch_prices(DAY, refetch=True)
    assert widened is not None
    assert len(widened) == 10
    assert len(asked) == 1
    assert len(pd.read_parquet(tmp_path / f"{DAY.isoformat()}.parquet")) == 10


def test_load_benchmarks_passes_refetch_to_the_source_only_when_asked() -> None:
    calls: list[dict] = []

    class FakeSource:
        def fetch_prices(self, d, **kwargs):
            calls.append(kwargs)
            return None

    load_benchmarks([DAY], source=FakeSource(), delay=0)
    load_benchmarks([DAY], source=FakeSource(), delay=0, refetch=True)
    assert calls == [{}, {"refetch": True}]


def test_load_benchmark_range_passes_refetch_on(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    monkeypatch.setattr(benchmark, "load_non_trading_days", lambda kind: set())
    monkeypatch.setattr(
        benchmark,
        "load_benchmarks",
        lambda dates, session=None, refetch=False: seen.append(refetch) or 0,
    )
    benchmark.load_benchmark_range(DAY, DAY, refetch=True)
    benchmark.load_benchmark_range(DAY, DAY)
    assert seen == [True, False]
