"""Baseline snapshot of the MeloReel 0.6.0 database schema.

This revision establishes a stable starting point for future migrations. The
Cinema tables in this snapshot represent the currently implemented 0.6.0
feature set; they are not a declaration that the Cinema architecture is
complete. Subsequent Cinema design changes must be introduced in later,
focused revisions.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "library_locations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("path", sa.String(length=2048), nullable=False),
        sa.Column("media_type", sa.String(length=20), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("last_scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path"),
    )

    op.create_table(
        "artists",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("name_key", sa.String(length=512), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_artists_name_key", "artists", ["name_key"], unique=True)

    op.create_table(
        "genres",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("name_key", sa.String(length=160), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_genres_name_key", "genres", ["name_key"], unique=True)

    op.create_table(
        "albums",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("identity_key", sa.String(length=1100), nullable=False),
        sa.Column("artist_id", sa.Integer(), nullable=True),
        sa.Column("release_year", sa.Integer(), nullable=True),
        sa.Column("artwork_path", sa.String(length=4096), nullable=True),
        sa.ForeignKeyConstraint(["artist_id"], ["artists.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_albums_identity_key", "albums", ["identity_key"], unique=True)

    op.create_table(
        "tracks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("library_location_id", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(length=4096), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("modified_at_ns", sa.Integer(), nullable=False),
        sa.Column("metadata_version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=1024), nullable=False),
        sa.Column("artist_id", sa.Integer(), nullable=True),
        sa.Column("album_id", sa.Integer(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("track_number", sa.Integer(), nullable=True),
        sa.Column("disc_number", sa.Integer(), nullable=True),
        sa.Column("release_year", sa.Integer(), nullable=True),
        sa.Column("bitrate_kbps", sa.Float(), nullable=True),
        sa.Column("sample_rate_hz", sa.Integer(), nullable=True),
        sa.Column("channels", sa.Integer(), nullable=True),
        sa.Column("codec", sa.String(length=80), nullable=True),
        sa.Column("mime_type", sa.String(length=160), nullable=True),
        sa.Column("is_lossless", sa.Boolean(), nullable=True),
        sa.Column("artwork_path", sa.String(length=4096), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("is_available", sa.Boolean(), nullable=False),
        sa.Column("genre_classification_status", sa.String(length=24), nullable=True),
        sa.Column("genre_model_id", sa.String(length=200), nullable=True),
        sa.Column("genre_classified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("genre_classification_error", sa.Text(), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["album_id"], ["albums.id"]),
        sa.ForeignKeyConstraint(["artist_id"], ["artists.id"]),
        sa.ForeignKeyConstraint(
            ["library_location_id"], ["library_locations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path"),
    )
    op.create_index("ix_tracks_title", "tracks", ["title"], unique=False)
    op.create_index("ix_tracks_artist_id", "tracks", ["artist_id"], unique=False)
    op.create_index("ix_tracks_album_id", "tracks", ["album_id"], unique=False)
    op.create_index(
        "ix_tracks_location_available",
        "tracks",
        ["library_location_id", "is_available"],
        unique=False,
    )

    op.create_table(
        "track_genres",
        sa.Column("track_id", sa.Integer(), nullable=False),
        sa.Column("genre_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model_id", sa.String(length=200), nullable=True),
        sa.Column("classified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["genre_id"], ["genres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("track_id", "genre_id"),
    )

    op.create_table(
        "listening_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("track_id", sa.Integer(), nullable=True),
        sa.Column("track_title", sa.String(length=1024), nullable=False),
        sa.Column("artist_name", sa.String(length=512), nullable=True),
        sa.Column("album_title", sa.String(length=512), nullable=True),
        sa.Column("genres_json", sa.Text(), nullable=False),
        sa.Column("path_snapshot", sa.String(length=4096), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("listened_seconds", sa.Float(), nullable=False),
        sa.Column("last_position_ms", sa.Integer(), nullable=False),
        sa.Column("qualified_play", sa.Boolean(), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_listening_sessions_started_at", "listening_sessions", ["started_at"], unique=False
    )
    op.create_index(
        "ix_listening_sessions_track_id", "listening_sessions", ["track_id"], unique=False
    )
    op.create_index(
        "ix_listening_sessions_qualified",
        "listening_sessions",
        ["qualified_play"],
        unique=False,
    )

    op.create_table(
        "playlists",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_key", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key"),
    )
    op.create_index("ix_playlists_name", "playlists", ["name"], unique=False)

    op.create_table(
        "playlist_tracks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("playlist_id", sa.Integer(), nullable=False),
        sa.Column("track_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["playlist_id"], ["playlists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("playlist_id", "track_id", name="uq_playlist_track"),
    )
    op.create_index(
        "ix_playlist_tracks_order",
        "playlist_tracks",
        ["playlist_id", "position"],
        unique=False,
    )

    op.create_table(
        "movies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("library_location_id", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(length=4096), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("modified_at_ns", sa.Integer(), nullable=False),
        sa.Column("metadata_version", sa.Integer(), nullable=False),
        sa.Column("metadata_signature", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=1024), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("runtime_seconds", sa.Float(), nullable=True),
        sa.Column("genres_json", sa.Text(), nullable=False),
        sa.Column("external_id", sa.String(length=120), nullable=True),
        sa.Column("poster_path", sa.String(length=4096), nullable=True),
        sa.Column("user_rating", sa.Float(), nullable=True),
        sa.Column("is_watchlisted", sa.Boolean(), nullable=False),
        sa.Column("is_watched", sa.Boolean(), nullable=False),
        sa.Column("last_position_seconds", sa.Float(), nullable=False),
        sa.Column("last_watched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_available", sa.Boolean(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "user_rating IS NULL OR (user_rating >= 0 AND user_rating <= 10)",
            name="ck_movies_rating_range",
        ),
        sa.CheckConstraint(
            "last_position_seconds >= 0", name="ck_movies_position_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["library_location_id"], ["library_locations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path"),
    )
    op.create_index("ix_movies_title", "movies", ["title"], unique=False)
    op.create_index(
        "ix_movies_location_available",
        "movies",
        ["library_location_id", "is_available"],
        unique=False,
    )
    op.create_index(
        "ix_movies_watchlist", "movies", ["is_watchlisted"], unique=False
    )

    op.create_table(
        "movie_watch_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("position_start_seconds", sa.Float(), nullable=False),
        sa.Column("position_end_seconds", sa.Float(), nullable=False),
        sa.Column("watched_seconds", sa.Float(), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["movie_id"], ["movies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_movie_watch_sessions_movie_started",
        "movie_watch_sessions",
        ["movie_id", "started_at"],
        unique=False,
    )
    op.create_index(
        "ix_movie_watch_sessions_started",
        "movie_watch_sessions",
        ["started_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove the baseline schema in reverse dependency order."""
    op.drop_table("movie_watch_sessions")
    op.drop_table("movies")
    op.drop_index("ix_playlist_tracks_order", table_name="playlist_tracks")
    op.drop_table("playlist_tracks")
    op.drop_index("ix_playlists_name", table_name="playlists")
    op.drop_table("playlists")
    op.drop_index("ix_listening_sessions_qualified", table_name="listening_sessions")
    op.drop_index("ix_listening_sessions_track_id", table_name="listening_sessions")
    op.drop_index("ix_listening_sessions_started_at", table_name="listening_sessions")
    op.drop_table("listening_sessions")
    op.drop_table("track_genres")
    op.drop_index("ix_tracks_location_available", table_name="tracks")
    op.drop_index("ix_tracks_album_id", table_name="tracks")
    op.drop_index("ix_tracks_artist_id", table_name="tracks")
    op.drop_index("ix_tracks_title", table_name="tracks")
    op.drop_table("tracks")
    op.drop_index("ix_albums_identity_key", table_name="albums")
    op.drop_table("albums")
    op.drop_index("ix_genres_name_key", table_name="genres")
    op.drop_table("genres")
    op.drop_index("ix_artists_name_key", table_name="artists")
    op.drop_table("artists")
    op.drop_table("library_locations")
    op.drop_table("app_settings")
