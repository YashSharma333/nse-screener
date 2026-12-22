"""015 create backtest_jobs queue table

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-22

Adds the ``backtest_jobs`` queue table accessed by the scoped ``nse_web`` MySQL user and the
single-job backtest worker (Phase 7B). Market tables are untouched.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _id_type() -> sa.types.TypeEngine[int]:
    return sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    existing = _tables()
    if "backtest_jobs" not in existing:
        op.create_table(
            "backtest_jobs",
            sa.Column("id", _id_type(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                _id_type(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("strategy_json", sa.Text(), nullable=False),
            sa.Column("params_json", sa.Text(), nullable=False),
            sa.Column(
                "status",
                sa.String(20),
                nullable=False,
                server_default=sa.text("'queued'"),
            ),
            sa.Column("run_id", sa.String(12), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_backtest_jobs_user_id", "backtest_jobs", ["user_id"])
        op.create_index(
            "ix_backtest_jobs_status_created", "backtest_jobs", ["status", "created_at"]
        )


def downgrade() -> None:
    existing = _tables()
    if "backtest_jobs" in existing:
        op.drop_index("ix_backtest_jobs_status_created", table_name="backtest_jobs")
        op.drop_index("ix_backtest_jobs_user_id", table_name="backtest_jobs")
        op.drop_table("backtest_jobs")
