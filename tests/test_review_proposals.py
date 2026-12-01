"""Proposals, the review history and the trial client: the plain-file side of the review screen.

None of this touches the database or real prices; the screen only saves proposals as text files.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date

import pandas as pd
import pytest

from config import settings
from src.review import history, proposals, trial_client

DAY = date(2026, 6, 1)
TODAY = date(2026, 11, 27)


def item(symbol: str, event_day: str = "2026-06-01", reason: str = "week52_mismatch") -> dict:
    return {
        "symbol": symbol,
        "event_date": event_day,
        "reason": reason,
        "detail": "d",
        "nse_price": 1.0,
        "our_raw": 2.0,
        "our_adjusted": 3.0,
        "factor": 0.5,
    }


# --- history -----------------------------------------------------------------------------------
def test_history_keeps_an_item_that_left_the_latest_list() -> None:
    history.update_history(pd.DataFrame([item("AAA"), item("BBB")]), date(2026, 11, 26))

    history.update_history(pd.DataFrame([item("BBB")]), TODAY)

    saved = history.load_history().set_index("symbol")
    assert set(saved.index) == {"AAA", "BBB"}
    assert saved.loc["AAA", "last_seen"] == "2026-11-26"  # not seen today, kept as it was
    assert saved.loc["BBB", "first_seen"] == "2026-11-26"
    assert saved.loc["BBB", "last_seen"] == "2026-11-27"


def test_history_with_an_empty_list_changes_nothing() -> None:
    history.update_history(pd.DataFrame([item("AAA")]), date(2026, 11, 26))

    history.update_history(pd.DataFrame(columns=history.REVIEW_COLUMNS), TODAY)

    assert list(history.load_history()["symbol"]) == ["AAA"]


def test_open_items_hide_what_has_a_proposal() -> None:
    history.update_history(pd.DataFrame([item("AAA"), item("BBB")]), TODAY)
    proposals.add_proposal("AAA", DAY, "ignore", None, "NSE did not adjust", True)

    assert list(proposals.open_items()["symbol"]) == ["BBB"]


# --- proposals ---------------------------------------------------------------------------------
def test_a_proposal_is_saved_and_replaces_an_older_one_for_the_same_event() -> None:
    proposals.add_proposal("AAA", DAY, "apply", 0.25, "first try", False)
    proposals.add_proposal("AAA", DAY, "apply", 0.5, "second try", True, now=TODAY)

    saved = proposals.load_proposals()

    assert len(saved) == 1
    row = saved.iloc[0]
    assert (row["action"], row["factor"], row["reason"]) == ("apply", 0.5, "second try")
    assert row["trial_passed"] and not row["recorded_anyway"] and row["status"] == "pending"
    assert list(saved.columns) == proposals.PROPOSAL_COLUMNS


def test_a_failed_trial_is_recorded_anyway_only_when_said_so() -> None:
    proposals.add_proposal(
        "AAA", DAY, "ignore", None, "owner decision", False, recorded_anyway=True
    )

    assert bool(proposals.load_proposals().iloc[0]["recorded_anyway"]) is True


@pytest.mark.parametrize(
    ("action", "factor", "message"),
    [("bonus", 0.5, "action"), ("apply", None, "factor"), ("apply", -2.0, "factor")],
)
def test_bad_proposals_are_refused(action: str, factor: float | None, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        proposals.add_proposal("AAA", DAY, action, factor, "x", True)

    assert proposals.load_proposals().empty


def test_a_pending_proposal_can_be_removed_but_an_applied_one_stays() -> None:
    proposals.add_proposal("AAA", DAY, "ignore", None, "x", True)
    proposals.add_proposal("BBB", DAY, "ignore", None, "x", True)
    proposals.mark_applied([("BBB", DAY)])

    proposals.remove_proposal("AAA", DAY)
    proposals.remove_proposal("BBB", DAY)

    assert list(proposals.load_proposals()["symbol"]) == ["BBB"]


# --- the trial client --------------------------------------------------------------------------
def test_trial_command_for_each_action() -> None:
    apply_cmd = trial_client.build_command("AAA", DAY, "apply", 0.2)
    assert apply_cmd[3:] == ["AAA", "2026-06-01", "apply", "--factor", "0.2", "--json"]
    ignore_cmd = trial_client.build_command("AAA", DAY, "ignore", None)
    assert ignore_cmd[3:] == ["AAA", "2026-06-01", "ignore", "--json"]


def test_run_trial_reads_the_json_even_when_the_trial_did_not_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {"passed": False, "checks": []}
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 1, stdout=json.dumps(payload), stderr=""),
    )

    assert trial_client.run_trial("AAA", DAY, "ignore", None) == payload


def test_run_trial_reports_an_error_in_plain_words(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(
            a, 2, stdout="", stderr="ValueError: no price row for AAA on 2026-06-01"
        ),
    )

    with pytest.raises(trial_client.TrialError, match="no price row"):
        trial_client.run_trial("AAA", DAY, "ignore", None)


def test_review_files_live_in_the_review_folder() -> None:
    assert proposals.proposals_path().parent == settings.REVIEW_DIR
    assert history.history_path().parent == settings.REVIEW_DIR


def test_history_with_a_duplicate_item_in_the_old_file_still_updates() -> None:
    """Regression: an old history holding one item twice made ``reindex`` raise
    'cannot handle a non-unique multi-index' and stopped --update at step 9."""
    duplicate = pd.DataFrame([item("AAA"), item("AAA")])
    duplicate["first_seen"] = "2026-11-26"
    duplicate["last_seen"] = "2026-11-26"
    history.history_path().parent.mkdir(parents=True, exist_ok=True)
    duplicate.to_csv(history.history_path(), index=False)

    kept = history.update_history(pd.DataFrame([item("AAA")]), TODAY)

    saved = history.load_history()
    assert kept == 1 and list(saved["symbol"]) == ["AAA"]
    assert saved.loc[0, "first_seen"] == "2026-11-26"  # the first sighting is kept


def test_history_keeps_one_row_when_todays_list_repeats_an_item() -> None:
    history.update_history(pd.DataFrame([item("AAA"), item("AAA")]), TODAY)

    assert len(history.load_history()) == 1
