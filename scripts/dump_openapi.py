"""Write the API's OpenAPI schema to web/openapi.json (the source of the web app's types).

Run from the repo root after any API change, then run ``npm run types`` in ``web/``:
``python -m scripts.dump_openapi``. A test fails when the committed file is out of date.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from api.main import app
from config.settings import PROJECT_ROOT

DEFAULT_PATH = PROJECT_ROOT / "web" / "openapi.json"


def dump(path: Path = DEFAULT_PATH) -> None:
    """Write the live schema to ``path``: sorted keys and a final newline, so diffs are stable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")


def main() -> int:
    dump()
    print(f"wrote {DEFAULT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
