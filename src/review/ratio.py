"""Turn a ratio as people say it into the factor older prices are multiplied by."""

from __future__ import annotations

RATIO_KINDS = ("split", "bonus", "consolidation")


def ratio_to_factor(kind: str, first: float, second: float) -> float:
    """The factor for a ratio.

    * ``split``: ``first`` old share(s) become ``second`` new ones (1 and 5: a 1:5 split, 0.2).
    * ``bonus``: ``second`` free share(s) for every ``first`` held (1 and 1: 0.5).
    * ``consolidation``: ``first`` old shares become ``second`` (10 and 1: factor 10).
    Rights issues are not a plain ratio (they depend on the issue price), so they are not here.
    """
    if not (first > 0 and second > 0):
        raise ValueError("both numbers of a ratio must be above 0")
    if kind in ("split", "consolidation"):
        return first / second
    if kind == "bonus":
        return first / (first + second)
    raise ValueError(f"ratio kind must be split, bonus or consolidation, got '{kind}'")
