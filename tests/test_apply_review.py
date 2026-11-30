"""``--apply-review`` copies pending proposals into the override file; nothing else.

Only a proposal whose trial passed, or that the owner recorded anyway, is copied. The result is
checked with the same reader the pipeline uses, so a bad row can never reach it.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

import run_pipeline
from src.etl import apply_review
from src.etl.adjust import load_adjustment_overrides
from src.review import proposals

DAY = date(2026, 6, 1)
HEADER = "symbol,date,action,factor,reason\n"
OLD_ROW = 'ADFFOODS,2023-09-11,apply,0.20000000,"tier B: price fell 4.44x, ex-day volume 42x"\n'


@pytest.fixture
def overrides(tmp_path: Path) -> Path:
    path = tmp_path / "adjustment_overrides.csv"
    path.write_text(HEADER + OLD_ROW)
    return path


def test_a_passed_proposal_is_appended_and_marked_applied(overrides: Path) -> None:
    proposals.add_proposal("OLAELEC", DAY, "ignore", None, "NSE did not adjust, 0.98 rights", True)
    proposals.add_proposal("TEMBO", DAY, "apply", 0.1, "split, NSE lags", True)

    result = apply_review.apply_proposals(overrides_path=overrides)

    assert result == {"applied": 2, "skipped": 0}
    rows = load_adjustment_overrides(overrides).set_index("symbol")
    assert set(rows.index) == {"ADFFOODS", "OLAELEC", "TEMBO"}
    assert rows.loc["OLAELEC", "action"] == "ignore"
    assert rows.loc["TEMBO", "factor"] == pytest.approx(0.1)
    assert overrides.read_text().startswith(HEADER + OLD_ROW)  # earlier rows are untouched
    assert set(proposals.load_proposals()["status"]) == {"applied"}


def test_a_failed_trial_is_skipped_unless_recorded_anyway(overrides: Path) -> None:
    proposals.add_proposal("FAILED", DAY, "ignore", None, "x", False)
    proposals.add_proposal("FORCED", DAY, "ignore", None, "owner decided", False, True)

    result = apply_review.apply_proposals(overrides_path=overrides)

    assert result == {"applied": 1, "skipped": 1}
    assert set(load_adjustment_overrides(overrides)["symbol"]) == {"ADFFOODS", "FORCED"}
    status = proposals.load_proposals().set_index("symbol")["status"]
    assert status["FAILED"] == "pending" and status["FORCED"] == "applied"


def test_an_existing_override_for_the_same_event_is_replaced(overrides: Path) -> None:
    proposals.add_proposal("ADFFOODS", date(2023, 9, 11), "ignore", None, "was wrong", True)

    apply_review.apply_proposals(overrides_path=overrides)

    rows = load_adjustment_overrides(overrides)
    assert list(rows["symbol"]) == ["ADFFOODS"]
    assert rows.iloc[0]["action"] == "ignore"


def test_nothing_pending_changes_nothing(overrides: Path) -> None:
    before = overrides.read_text()

    assert apply_review.apply_proposals(overrides_path=overrides) == {"applied": 0, "skipped": 0}
    assert overrides.read_text() == before


def test_a_missing_override_file_is_created_with_its_header(tmp_path: Path) -> None:
    target = tmp_path / "new_overrides.csv"
    proposals.add_proposal("AAA", DAY, "apply", 0.5, "bonus 1:1", True)

    apply_review.apply_proposals(overrides_path=target)

    assert target.read_text().startswith(HEADER)
    assert load_adjustment_overrides(target).iloc[0]["factor"] == pytest.approx(0.5)


def test_the_command_applies_then_refreshes_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        apply_review,
        "apply_proposals",
        lambda **kw: calls.append("apply") or {"applied": 1, "skipped": 0},
    )
    monkeypatch.setattr(run_pipeline, "refresh_indicator_cache", lambda: calls.append("cache"))

    run_pipeline.run_apply_review_command(None)

    assert calls == ["apply", "cache"]


def test_the_command_does_not_rebuild_when_nothing_was_applied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(apply_review, "apply_proposals", lambda **kw: {"applied": 0, "skipped": 2})
    monkeypatch.setattr(run_pipeline, "refresh_indicator_cache", lambda: calls.append("cache"))

    run_pipeline.run_apply_review_command(None)

    assert calls == []
