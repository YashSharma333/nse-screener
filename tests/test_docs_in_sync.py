"""README.md stays in step with the code: every run_pipeline.py flag is documented, none removed."""

from __future__ import annotations

import re
import subprocess
import sys

from config.settings import PROJECT_ROOT


def test_readme_command_list_matches_help() -> None:
    """Every flag in `run_pipeline.py --help` is in the README; removed flags are not."""
    readme_text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    help_text = subprocess.run(
        [sys.executable, "run_pipeline.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    cli_flags = set(re.findall(r"^\s+(--[a-z0-9][a-z0-9-]*)", help_text, flags=re.MULTILINE))

    # The daily and loading commands must really exist (guards against an empty parse).
    assert {"--update", "--load-prices", "--benchmarks", "--adjustment-reports"} <= cli_flags

    for flag in sorted(cli_flags - {"--help"}):
        assert flag in readme_text, f"{flag} is in run_pipeline.py --help but not in README.md"

    # Flags of the removed old ETL must not come back in the docs as commands.
    removed = [
        "--import-universe",
        "--apply-symbol-aliases",
        "--fill-missing-symbols",
        "--purge-bogus-sessions",
        "--backfill",
        "--incremental",
        "--detect-renames",
    ]
    for flag in removed:
        assert f"python run_pipeline.py {flag}" not in readme_text, f"{flag} was removed in D13"
