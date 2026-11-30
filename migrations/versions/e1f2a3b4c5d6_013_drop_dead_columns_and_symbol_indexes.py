"""013 drop dead columns and the duplicate symbol indexes

Revision ID: e1f2a3b4c5d6
Revises: cb677f447f7b
Create Date: 2026-11-30

* ``securities.first_seen`` and ``securities.last_seen`` were never written (NULL in every row).
* ``adj_factors.ratio_kind`` held 'material' in every row; only material events are stored.
* ``ix_daily_prices_symbol`` and ``ix_adj_factors_symbol`` repeat the first column of the
  ``(symbol, date)`` unique keys, which already serve lookups by symbol. Dropping them saves disk
  and insert time.

No row is deleted or changed. The downgrade adds the columns back (dates empty, ``ratio_kind``
'material', true for every stored event) and recreates the two indexes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = "e1f2a3b4c5d6"
down_revision: str | Sequence[str] | None = "cb677f447f7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, index name) of the indexes that only repeat the unique key's first column.
SYMBOL_INDEXES = (
    ("daily_prices", "ix_daily_prices_symbol"),
    ("adj_factors", "ix_adj_factors_symbol"),
)


def _columns(table: str) -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for table, index in SYMBOL_INDEXES:
        if index in _indexes(table):
            op.drop_index(index, table_name=table)
    dead = [name for name in ("first_seen", "last_seen") if name in _columns("securities")]
    if dead:
        with op.batch_alter_table("securities") as batch:
            for name in dead:
                batch.drop_column(name)
    if "ratio_kind" in _columns("adj_factors"):
        with op.batch_alter_table("adj_factors") as batch:
            batch.drop_column("ratio_kind")


def downgrade() -> None:
    if "ratio_kind" not in _columns("adj_factors"):
        with op.batch_alter_table("adj_factors") as batch:
            batch.add_column(
                sa.Column(
                    "ratio_kind",
                    sa.String(20),
                    nullable=False,
                    server_default=sa.text("'material'"),
                )
            )
    missing = [name for name in ("first_seen", "last_seen") if name not in _columns("securities")]
    if missing:
        with op.batch_alter_table("securities") as batch:
            for name in missing:
                batch.add_column(sa.Column(name, sa.Date(), nullable=True))
    for table, index in SYMBOL_INDEXES:
        if index not in _indexes(table):
            op.create_index(index, table, ["symbol"])
