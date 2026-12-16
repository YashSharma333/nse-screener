"""The time limit of one scan, used by the API."""

from __future__ import annotations

import pytest

from config import settings
from src.common.scan_limit import scan_time_limit


@pytest.mark.parametrize(
    ("setting", "used"), [(75, 75.0), (30, 60.0)], ids=["as set", "never below the minimum"]
)
def test_scan_time_limit_reads_settings_and_has_a_floor(
    monkeypatch: pytest.MonkeyPatch, setting: int, used: float
) -> None:
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", setting)
    assert scan_time_limit() == used
