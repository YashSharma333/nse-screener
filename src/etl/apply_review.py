"""
Apply the owner's proposals: copy them into ``config/adjustment_overrides.csv``
==============================================================================
The review screen only saves proposals (``data/review/proposals.csv``). This is the one place that
turns them into overrides, and it is run on purpose (``--apply-review``). A pending proposal is
copied when its trial passed or the owner recorded it anyway; the others stay pending. A row for
an event that already has an override replaces it. The file is checked afterwards with the reader
the pipeline uses, so a bad row is caught here and not in the next ``--update``.
"""

from __future__ import annotations

import csv
import logging
from datetime import date
from pathlib import Path

from config import settings
from src.etl.adjust import load_adjustment_overrides
from src.review import proposals

logger = logging.getLogger(__name__)

OVERRIDE_COLUMNS = ["symbol", "date", "action", "factor", "reason"]


def _override_row(proposal) -> list[str]:
    factor = f"{proposal.factor:.8f}" if proposal.action == "apply" else ""
    return [proposal.symbol, proposal.date, proposal.action, factor, proposal.reason]


def _write_overrides(path: Path, new_rows: list[list[str]]) -> None:
    """Add ``new_rows``. Earlier rows are kept byte for byte unless one is replaced."""
    replaced = {(row[0], row[1]) for row in new_rows}
    lines: list[str] = []
    if path.exists():
        with path.open(newline="") as handle:
            existing = list(csv.reader(handle))
        header, body = existing[0], existing[1:]
        if any((row[0], row[1]) in replaced for row in body):
            body = [row for row in body if (row[0], row[1]) not in replaced]
            with path.open("w", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow(header)
                writer.writerows(body)
        elif not path.read_text().endswith("\n"):
            lines.append("\n")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="") as handle:
            csv.writer(handle, lineterminator="\n").writerow(OVERRIDE_COLUMNS)
    with path.open("a", newline="") as handle:
        handle.writelines(lines)
        csv.writer(handle, lineterminator="\n").writerows(new_rows)


def apply_proposals(
    proposals_path: Path | None = None, overrides_path: Path | None = None
) -> dict[str, int]:
    """Copy the pending proposals that may be applied. Returns how many were applied and skipped."""
    target = overrides_path or settings.ADJUSTMENT_OVERRIDES_FILE
    pending = proposals.load_proposals(proposals_path)
    pending = pending[pending["status"] == "pending"]
    allowed = pending[pending["trial_passed"] | pending["recorded_anyway"]]
    skipped = len(pending) - len(allowed)
    if allowed.empty:
        logger.info("No proposal to apply (%d pending but not passed).", skipped)
        return {"applied": 0, "skipped": skipped}

    _write_overrides(target, [_override_row(p) for p in allowed.itertuples()])
    load_adjustment_overrides(target)  # raises with the row number if anything is wrong
    keys = [(p.symbol, date.fromisoformat(p.date)) for p in allowed.itertuples()]
    proposals.mark_applied(keys, proposals_path)
    logger.info("Applied %d proposal(s) to %s (%d left pending).", len(allowed), target, skipped)
    return {"applied": len(allowed), "skipped": skipped}
