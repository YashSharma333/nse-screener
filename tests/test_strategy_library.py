"""The library reader: every strategy file of a folder, broken ones skipped."""

from __future__ import annotations

from pathlib import Path

from config import settings
from src.strategies.library import read_library


def test_read_library_returns_stem_and_spec_in_file_order() -> None:
    entries = read_library(settings.STRATEGY_LIBRARY_DIR)

    stems = [stem for stem, _spec in entries]
    assert stems == sorted(stems)
    assert entries
    assert all(spec.name for _stem, spec in entries)


def test_read_library_skips_a_broken_file(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{not json")

    assert read_library(tmp_path) == []


def test_read_library_of_a_missing_folder_is_empty(tmp_path: Path) -> None:
    assert read_library(tmp_path / "nope") == []
