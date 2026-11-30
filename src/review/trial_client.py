"""
Ask the trial run for an answer without importing the engine
============================================================
The review screen may not import ``src.etl`` (it must stay read-only), so it runs the trial as a
separate process, ``python -m scripts.trial_override ... --json``. That script only reads. Exit
code 1 means "the checks did not pass" and still prints the result; any other failure is an error.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date

from config import settings

TRIAL_TIMEOUT_SECONDS = 180  # the trial reads one stock and one NSE file; this is a safety net


class TrialError(Exception):
    """The trial could not run (bad input, no price row, database not reachable)."""


def build_command(symbol: str, event_date: date, action: str, factor: float | None) -> list[str]:
    """The command line for one trial."""
    command = [
        sys.executable,
        "-m",
        "scripts.trial_override",
        symbol,
        event_date.isoformat(),
        action,
    ]
    if action == "apply":
        command += ["--factor", repr(float(factor))]
    return [*command, "--json"]


def run_trial(symbol: str, event_date: date, action: str, factor: float | None) -> dict:
    """Run one trial and return its result as a dict (``passed``, ``checks``, ...)."""
    done = subprocess.run(
        build_command(symbol, event_date, action, factor),
        capture_output=True,
        text=True,
        cwd=settings.PROJECT_ROOT,
        timeout=TRIAL_TIMEOUT_SECONDS,
        check=False,
    )
    if done.returncode in (0, 1) and done.stdout.strip():
        return json.loads(done.stdout)
    lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    raise TrialError(lines[-1] if lines else f"the trial stopped with code {done.returncode}")
