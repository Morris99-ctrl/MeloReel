"""Add persistent user-curated movie collections."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_movie_collections"
down_revision = "0002_smart_playlists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "movie_collections",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_key", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key"),
    )
    op.create_index(
        "ix_movie_collections_name",
        "movie_collections",
        ["name"],
        unique=False,
    )
    op.create_table(
        "movie_collection_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["collection_id"], ["movie_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["movie_id"], ["movies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("collection_id", "movie_id", name="uq_movie_collection_movie"),
    )
    op.create_index(
        "ix_movie_collection_items_order",
        "movie_collection_items",
        ["collection_id", "position"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_movie_collection_items_order", table_name="movie_collection_items")
    op.drop_table("movie_collection_items")
    op.drop_index("ix_movie_collections_name", table_name="movie_collections")
    op.drop_table("movie_collections")
