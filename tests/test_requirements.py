"""Tests for requirements.txt and requirements-dev.txt: what a server install gets (issue #173)."""

from __future__ import annotations

from pathlib import Path

from config.settings import PROJECT_ROOT


def _pinned_names(path: Path) -> set[str]:
    """Lower-case package names pinned with '==' in one requirements file (comments skipped)."""
    names = set()
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "==" in line:
            names.add(line.split("==", 1)[0].strip().lower())
    return names


def test_alembic_is_a_runtime_requirement() -> None:
    # A server installs only requirements.txt and must still be able to run the migrations.
    assert "alembic" in _pinned_names(PROJECT_ROOT / "requirements.txt")


def test_no_package_pinned_in_both_files() -> None:
    # requirements-dev.txt includes requirements.txt, so a second pin could only disagree.
    runtime = _pinned_names(PROJECT_ROOT / "requirements.txt")
    dev = _pinned_names(PROJECT_ROOT / "requirements-dev.txt")
    assert runtime & dev == set()
