"""Number helpers shared by the readers."""

from __future__ import annotations

import math
from typing import Any

__all__ = ["finite_number"]


def finite_number(value: Any) -> float | None:
    """A plain float, or None for a missing, NaN or infinite number (JSON cannot hold those)."""
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None
