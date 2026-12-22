"""014 create user tables (users, user_scans, user_watchlists)

Revision ID: a1b2c3d4e5f6
Revises: e1f2a3b4c5d6
Create Date: 2026-12-22

Adds the three user-owned tables accessed by the scoped ``nse_web`` MySQL user (Phase 2).
Market tables are untouched. ``downgrade()`` drops the three tables in reverse foreign-key order.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "e1f2a3b4c5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _id_type() -> sa.types.TypeEngine[int]:
    return sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    existing = _tables()
    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", _id_type(), primary_key=True, autoincrement=True),
            sa.Column("google_sub", sa.String(255), nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("avatar_url", sa.String(500), nullable=True),
            sa.Column(
                "role",
                sa.String(20),
                nullable=False,
                server_default=sa.text("'user'"),
            ),
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column("last_login_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("google_sub", name="uq_users_google_sub"),
            sa.UniqueConstraint("email", name="uq_users_email"),
        )
    if "user_scans" not in existing:
        op.create_table(
            "user_scans",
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
            sa.Column("condition_json", sa.Text(), nullable=False),
            sa.Column(
                "series_default",
                sa.String(50),
                nullable=False,
                server_default=sa.text("'EQ'"),
            ),
            sa.Column("source_key", sa.String(100), nullable=True),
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
            sa.UniqueConstraint("user_id", "source_key", name="uq_user_scans_user_source_key"),
        )
        op.create_index("ix_user_scans_user_id", "user_scans", ["user_id"])
    if "user_watchlists" not in existing:
        op.create_table(
            "user_watchlists",
            sa.Column("id", _id_type(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                _id_type(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("symbol", sa.String(20), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.UniqueConstraint("user_id", "symbol", name="uq_user_watchlists_user_symbol"),
        )


def downgrade() -> None:
    existing = _tables()
    if "user_watchlists" in existing:
        op.drop_table("user_watchlists")
    if "user_scans" in existing:
        op.drop_index("ix_user_scans_user_id", table_name="user_scans")
        op.drop_table("user_scans")
    if "users" in existing:
        op.drop_table("users")
