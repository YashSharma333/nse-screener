"""One-time idempotent seeder for the owner's private scans (Phase 2).

Copies each strategy entry condition from ``strategies/library/`` into ``user_scans`` owned by
``OWNER_EMAIL`` (with ``role='owner'``). Existing rows with the same ``(user_id, source_key)`` are
left untouched so edits or deletions by the owner are never overwritten.

Usage:
    python -m scripts.seed_owner_scans [--email yashvant333@gmail.com] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.conditions import condition_to_dict
from src.db.models import User, UserScan
from src.strategies.library import read_library

logger = logging.getLogger(__name__)


def _ensure_owner(session: Session, email: str) -> User:
    user = session.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is not None:
        if user.role != "owner":
            user.role = "owner"
        return user
    # Placeholder google_sub lets Phase 3 OAuth attach the real immutable sub by verified email.
    user = User(
        google_sub=f"pending:{email}",
        email=email,
        name=email.split("@", 1)[0],
        role="owner",
    )
    session.add(user)
    session.flush()
    return user


def seed_owner_scans(
    session: Session | None = None,
    *,
    email: str | None = None,
    library_dir: Path | None = None,
    dry_run: bool = False,
) -> tuple[list[str], list[str]]:
    """Seed private strategy scans into ``user_scans`` for the owner account.

    Returns ``(inserted_keys, skipped_keys)``. The caller commits when passing an open session.
    """
    owner_email = (email or settings.OWNER_EMAIL).strip().lower()
    folder = Path(library_dir if library_dir is not None else settings.STRATEGY_LIBRARY_DIR)
    entries = read_library(folder)
    if not entries:
        return ([], [])

    inserted: list[str] = []
    skipped: list[str] = []
    with use_session(session) as db:
        user = db.execute(select(User).where(User.email == owner_email)).scalar_one_or_none()
        existing_keys: set[str] = set()
        if user is not None:
            found = db.execute(
                select(UserScan.source_key).where(UserScan.user_id == user.id)
            ).scalars()
            existing_keys = {k for k in found if k is not None}
        if dry_run:
            for stem, _spec in entries:
                (skipped if stem in existing_keys else inserted).append(stem)
            return (inserted, skipped)

        owner = _ensure_owner(db, owner_email)
        for stem, spec in entries:
            if stem in existing_keys:
                skipped.append(stem)
                continue
            payload = json.dumps(condition_to_dict(spec.entry.condition), sort_keys=True)
            db.add(
                UserScan(
                    user_id=owner.id,
                    name=spec.name,
                    description=spec.description,
                    condition_json=payload,
                    series_default="EQ",
                    source_key=stem,
                )
            )
            inserted.append(stem)
        db.flush()
    return (inserted, skipped)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Seed private owner scans into user_scans.")
    parser.add_argument(
        "--email",
        default=settings.OWNER_EMAIL,
        help="Owner email address (defaults to OWNER_EMAIL setting).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be inserted/skipped without writing to MySQL.",
    )
    args = parser.parse_args()
    inserted, skipped = seed_owner_scans(email=args.email, dry_run=args.dry_run)
    prefix = "[dry-run] " if args.dry_run else ""
    logger.info("%sInserted: %s | Skipped: %s", prefix, inserted or "none", skipped or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
