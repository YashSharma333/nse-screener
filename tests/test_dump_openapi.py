"""web/openapi.json must equal the live API schema, so the TypeScript types cannot drift."""

from __future__ import annotations

from pathlib import Path

from config.settings import PROJECT_ROOT
from scripts.dump_openapi import dump


def test_committed_openapi_is_current(tmp_path: Path) -> None:
    fresh = tmp_path / "openapi.json"
    dump(fresh)
    committed = PROJECT_ROOT / "web" / "openapi.json"
    assert committed.exists(), "run: python -m scripts.dump_openapi"
    assert committed.read_text() == fresh.read_text(), (
        "API changed: run python -m scripts.dump_openapi and npm run types"
    )
