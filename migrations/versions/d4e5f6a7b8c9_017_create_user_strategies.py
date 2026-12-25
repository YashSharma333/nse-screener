"""017 create user_strategies table

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-25

Adds the ``user_strategies`` table accessed by the scoped ``nse_web`` MySQL user so each user
can save, edit, duplicate, and delete named backtest strategy presets. Market tables are untouched.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _id_type() -> sa.types.TypeEngine[int]:
    return sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    if "user_strategies" not in _tables():
        op.create_table(
            "user_strategies",
            sa.Column("id", _id_type(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                _id_type(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column(
                "description",
                sa.String(1000),
                nullable=False,
                server_default=sa.text("''"),
            ),
            sa.Column("strategy_json", sa.Text(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
        )
        op.create_index("ix_user_strategies_user_id", "user_strategies", ["user_id"])


def downgrade() -> None:
    if "user_strategies" in _tables():
        op.drop_table("user_strategies")
