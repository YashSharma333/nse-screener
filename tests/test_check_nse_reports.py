"""scripts/check_nse_reports.py offline: the live NSE health check with a fake downloader.

The real script talks to NSE and is never run by pytest. These tests prove the checks report
FAIL (exit code 1) on a download error or an odd-looking report, and PASS on good reports.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from scripts import check_nse_reports as check
from src.ingestion.corporate_actions import NSEDownloadError

FIXTURE = Path(__file__).parent / "fixtures" / "corporate_actions_sample.json"


class FakeDownloader:
    """Answers like NSEReportsDownloader; ``fail`` makes the corporate-actions call raise."""

    def __init__(self, fail: bool = False, renames: int = 600, listed: int = 2000) -> None:
        self.fail, self.renames, self.listed = fail, renames, listed

    def fetch_corporate_actions(self, start, end):
        if self.fail:
            raise NSEDownloadError("NSE did not answer")
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def fetch_symbol_changes(self):
        frame = pd.DataFrame(
            {"old_symbol": ["X"] * self.renames, "new_symbol": ["Y"] * self.renames}
        )
        frame.loc[0] = ["ICICIPRULI", "ICICILIFE"]
        return None, frame

    def fetch_listing_master(self):
        frame = pd.DataFrame(
            {"symbol": ["Z"] * self.listed, "isin": ["INE000000000"] * self.listed}
        )
        frame.loc[0] = ["360ONE", "INE466L01038"]
        return None, frame


@pytest.fixture(autouse=True)
def fresh_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """The script keeps failures in a module list; start every test with an empty one."""
    monkeypatch.setattr(check, "failures", [])
    monkeypatch.setattr(check, "setup_logging", lambda: None)


def run(monkeypatch: pytest.MonkeyPatch, downloader: FakeDownloader) -> int:
    monkeypatch.setattr(check, "NSEReportsDownloader", lambda: downloader)
    return check.main()


def test_download_error_is_a_fail_and_exit_code_1(monkeypatch, capsys) -> None:
    assert run(monkeypatch, FakeDownloader(fail=True)) == 1
    out = capsys.readouterr().out
    assert "FAIL  download and shape check  (NSE did not answer)" in out
    assert "PASS  known rename ICICIPRULI -> ICICILIFE present" in out
    assert "PASS  known ISIN for 360ONE" in out


def test_sample_passes_the_spot_checks_but_fails_row_count_and_wording(monkeypatch, capsys) -> None:
    """The 21-row sample holds the 3 spot-check events (exact factors) and some odd wording.

    Assumes the sample's unreadable share stays above CORP_ACTIONS_MAX_UNPARSED_SHARE.
    """
    assert run(monkeypatch, FakeDownloader()) == 1
    out = capsys.readouterr().out
    assert "FAIL  row count looks normal  (21 rows since 2023-01-01)" in out
    assert "PASS  no unknown new fields" in out
    assert "FAIL  split/bonus wording still readable" in out  # the sample holds odd wording
    for spot in ("HARDWYN 2023-06-05", "COCHINSHIP 2024-01-10", "AHCL 2026-04-24"):
        assert f"PASS  spot check {spot}" in out
    assert "RESULT: 2 check(s) FAILED" in out


def test_short_rename_and_listing_files_fail(monkeypatch, capsys) -> None:
    run(monkeypatch, FakeDownloader(renames=10, listed=10))
    out = capsys.readouterr().out
    assert "FAIL  row count looks normal  (10 rows)" in out


def test_all_good_reports_pass_with_exit_code_0(monkeypatch, capsys) -> None:
    """With the corporate-actions checks passing, the script says all checks passed."""
    monkeypatch.setattr(check, "check_corporate_actions", lambda downloader: None)
    assert run(monkeypatch, FakeDownloader()) == 0
    assert "RESULT: all checks passed" in capsys.readouterr().out
