"""The time limit of one scan, shared by the Streamlit page and the API (no UI imports)."""

from __future__ import annotations

import logging

from config import settings

logger = logging.getLogger(__name__)


def scan_time_limit() -> float:
    """The time limit per scan in seconds, read from settings when a scan runs.

    A value below ``SCAN_TIME_LIMIT_MIN_SECONDS`` is raised to it, so a typo cannot make every
    scan stop at once.
    """
    limit = float(settings.SCAN_TIME_LIMIT_SECONDS)
    if limit < settings.SCAN_TIME_LIMIT_MIN_SECONDS:
        logger.warning(
            "SCAN_TIME_LIMIT_SECONDS=%g is below the minimum; using %g s",
            limit,
            settings.SCAN_TIME_LIMIT_MIN_SECONDS,
        )
        return float(settings.SCAN_TIME_LIMIT_MIN_SECONDS)
    return limit
