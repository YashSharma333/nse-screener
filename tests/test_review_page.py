"""The review page draws, lists the open items and saves only a proposal file."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.review import history, proposals

PAGE = str(Path(__file__).resolve().parent.parent / "ui" / "pages" / "Review.py")


def _items() -> pd.DataFrame:
    row = {
        "symbol": "OLAELEC",
        "event_date": "2026-10-13",
        "reason": "week52_mismatch",
        "detail": "52-week high on 2026-06-09: NSE did not adjust",
        "nse_price": 49.05,
        "our_raw": 49.05,
        "our_adjusted": 48.17,
        "factor": 0.98,
    }
    return pd.DataFrame([row])


def test_page_without_items_says_nothing_to_review() -> None:
    at = AppTest.from_file(PAGE, default_timeout=30).run()

    assert not at.exception
    assert any("Nothing to review" in info.value for info in at.info)


def test_page_lists_the_open_items() -> None:
    history.update_history(_items(), date(2026, 11, 27))

    at = AppTest.from_file(PAGE, default_timeout=30).run()

    assert not at.exception
    assert at.dataframe[0].value["symbol"].tolist() == ["OLAELEC"]


def test_a_decided_item_leaves_the_open_list_and_shows_in_saved_proposals() -> None:
    history.update_history(_items(), date(2026, 11, 27))
    proposals.add_proposal(
        "OLAELEC", date(2026, 10, 13), "ignore", None, "NSE did not adjust", True
    )

    at = AppTest.from_file(PAGE, default_timeout=30).run()

    assert not at.exception
    assert any("Nothing to review" in info.value for info in at.info)
    assert at.dataframe[0].value["symbol"].tolist() == ["OLAELEC"]  # now under saved proposals
