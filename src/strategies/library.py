"""Read the strategy library folder: one JSON strategy file per entry."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import ValidationError

from src.strategies.spec import StrategySpec

logger = logging.getLogger(__name__)


def read_library(folder: Path) -> list[tuple[str, StrategySpec]]:
    """``(file stem, strategy)`` for every ``*.json`` file of ``folder``, sorted by file name.

    A file that cannot be read or is not a valid strategy is skipped with a warning. A folder
    that does not exist gives an empty list.
    """
    entries: list[tuple[str, StrategySpec]] = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            spec = StrategySpec.from_json(path)
        except (OSError, ValueError, ValidationError) as exc:
            logger.warning("Skipping strategy file %s: %s", path, exc)
            continue
        entries.append((path.stem, spec))
    return entries
