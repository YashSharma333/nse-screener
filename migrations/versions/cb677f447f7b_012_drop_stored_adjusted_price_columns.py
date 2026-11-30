"""012 drop stored adjusted price columns

Revision ID: cb677f447f7b
Revises: 37ede384599a
Create Date: 2026-11-30

Adjusted prices are no longer stored. ``src.etl.adjusted_prices`` computes them from the raw
prices and ``adj_factors`` when the indicator cache is built (proved identical on every one of
4,931,435 real rows before this migration). The raw columns and ``adj_factors`` are untouched.

The downgrade adds the five columns back EMPTY (nullable); nothing in the code reads them.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = "cb677f447f7b"
down_revision: str | Sequence[str] | None = "37ede384599a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADJUSTED_COLUMNS = ("adj_open", "adj_high", "adj_low", "adj_close", "adj_volume")


def upgrade() -> None:
    existing = {c["name"] for c in inspect(op.get_bind()).get_columns("daily_prices")}
    present = [name for name in ADJUSTED_COLUMNS if name in existing]
    if not present:
        return
    with op.batch_alter_table("daily_prices") as batch:
        for name in present:
            batch.drop_column(name)


def downgrade() -> None:
    existing = {c["name"] for c in inspect(op.get_bind()).get_columns("daily_prices")}
    with op.batch_alter_table("daily_prices") as batch:
        for name in ADJUSTED_COLUMNS:
            if name not in existing:
                kind = sa.BigInteger() if name == "adj_volume" else sa.Numeric(14, 4)
                batch.add_column(sa.Column(name, kind, nullable=True))
