"""Persist smart playlist rules separately from manual playlists."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_smart_playlists"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "smart_playlists",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_key", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("match_all", sa.Boolean(), nullable=False),
        sa.Column("rules_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key"),
    )
    op.create_index(
        "ix_smart_playlists_name",
        "smart_playlists",
        ["name"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_smart_playlists_name", table_name="smart_playlists")
    op.drop_table("smart_playlists")
