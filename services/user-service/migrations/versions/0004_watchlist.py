"""Watchlist: movies a user saved for later.

`movie_id` is catalog-service's id and deliberately NOT a foreign key (that table lives in
another service's database). Names are wrapped in op.f() ("final"): without it the naming
convention would prefix them a second time, the bug 0003 repaired.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watchlist_items",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("movie_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("user_id", "movie_id", name=op.f("pk_watchlist_items")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_watchlist_items_user_id_users"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        op.f("ix_watchlist_items_user_id_added_at_movie_id"),
        "watchlist_items",
        ["user_id", "added_at", "movie_id"],
    )


def downgrade() -> None:
    op.drop_table("watchlist_items")  # its index goes with it
