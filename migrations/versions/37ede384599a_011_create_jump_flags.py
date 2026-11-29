"""011 create jump_flags

Revision ID: 37ede384599a
Revises: 5e2b8c4d7a10
Create Date: 2026-11-29 01:49:22.364876

Adds ``jump_flags``: stocks whose open gapped 20% or more from the previous close, and what NSE
said when we looked them up by symbol (NSE's date-window download hides actions that have a
record date but no ex-date). Nothing existing is changed or deleted.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "37ede384599a"
down_revision: str | Sequence[str] | None = "5e2b8c4d7a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jump_flags",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer, "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("prev_close", sa.Numeric(14, 4), nullable=False),
        sa.Column("open", sa.Numeric(14, 4), nullable=False),
        sa.Column("gap", sa.Numeric(14, 6), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'new'")),
        sa.Column("check_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("symbol", "date", name="uq_jump_flags_symbol_date"),
    )
    op.create_index("ix_jump_flags_symbol", "jump_flags", ["symbol"])


def downgrade() -> None:
    op.drop_index("ix_jump_flags_symbol", table_name="jump_flags")
    op.drop_table("jump_flags")
