"""web/e2e/fixtures/*.json must equal what the real API answers on the fake cache."""

from __future__ import annotations

from pathlib import Path

from config.settings import PROJECT_ROOT
from scripts.record_e2e_fixtures import record

COMMITTED = PROJECT_ROOT / "web" / "e2e" / "fixtures"


def test_fixtures_are_current(tmp_path: Path) -> None:
    written = record(tmp_path)
    assert written, "the recorder wrote nothing"
    fresh = {path.name: path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json")}
    committed = {path.name: path.read_text(encoding="utf-8") for path in COMMITTED.glob("*.json")}
    assert sorted(fresh) == sorted(committed), "run: python -m scripts.record_e2e_fixtures"
    for name, text in fresh.items():
        assert committed[name] == text, (
            f"{name} is out of date: run python -m scripts.record_e2e_fixtures and commit"
        )


def test_fixtures_hold_no_version_dependent_text() -> None:
    """Status phrases differ between Pythons (422 changed in 3.13): never record them."""
    for path in COMMITTED.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "Unprocessable" not in text, path.name
        assert str(PROJECT_ROOT) not in text, path.name
