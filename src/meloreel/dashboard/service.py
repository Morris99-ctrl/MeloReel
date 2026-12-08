"""Read-only collection summaries and recent activity for the Home dashboard."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, func, select

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    LibraryLocation,
    ListeningSession,
    Movie,
    Playlist,
    Track,
)


@dataclass(frozen=True, slots=True)
class DashboardSummary:
    """Collection counts for the current local database."""

    tracks: int
    artists: int
    albums: int
    movies: int
    playlists: int
    music_folders: int
    movie_folders: int


@dataclass(frozen=True, slots=True)
class RecentlyAddedTrack:
    """A recently indexed audio track with its current catalogue identity."""

    title: str
    artist: str
    album: str
    added_at: datetime
    track_id: int | None = None


@dataclass(frozen=True, slots=True)
class RecentlyAddedMovie:
    """A recently indexed local movie with its current catalogue identity."""

    title: str
    year: int | None
    added_at: datetime
    movie_id: int | None = None


@dataclass(frozen=True, slots=True)
class RecentListeningItem:
    """A recent listening-session snapshot and optional playable library track."""

    title: str
    artist: str
    started_at: datetime
    listened_seconds: float
    qualified_play: bool
    track_id: int | None = None


@dataclass(frozen=True, slots=True)
class ContinueWatchingMovie:
    """An available unfinished movie with a saved player checkpoint."""

    movie_id: int
    title: str
    year: int | None
    position_seconds: float
    runtime_seconds: float | None
    last_watched_at: datetime | None


@dataclass(frozen=True, slots=True)
class HomeDashboardData:
    """One consistent read of counts and recent activity for the Home page."""

    summary: DashboardSummary
    recently_added_tracks: tuple[RecentlyAddedTrack, ...]
    recently_added_movies: tuple[RecentlyAddedMovie, ...]
    recent_listening: tuple[RecentListeningItem, ...]
    continue_watching: tuple[ContinueWatchingMovie, ...]


class HomeDashboardService:
    """Query existing Music, Cinema and analytics records without mutating them."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def load(self, *, limit: int = 5) -> HomeDashboardData:
        """Return a compact dashboard snapshot, ordered newest first.

        Collection counts include only currently available media. Recently added
        records are also restricted to available media. Listening history uses
        the durable descriptive snapshot, so it remains visible if a source track
        later becomes unavailable.
        """

        if limit < 1:
            raise ValueError("limit must be at least 1")

        with self.database.session() as session:
            tracks = int(
                session.scalar(
                    select(func.count(Track.id)).where(Track.is_available.is_(True))
                )
                or 0
            )
            artists = int(
                session.scalar(
                    select(func.count(func.distinct(Track.artist_id))).where(
                        Track.is_available.is_(True), Track.artist_id.is_not(None)
                    )
                )
                or 0
            )
            albums = int(
                session.scalar(
                    select(func.count(func.distinct(Track.album_id))).where(
                        Track.is_available.is_(True), Track.album_id.is_not(None)
                    )
                )
                or 0
            )
            movies = int(
                session.scalar(
                    select(func.count(Movie.id)).where(Movie.is_available.is_(True))
                )
                or 0
            )
            playlists = int(session.scalar(select(func.count(Playlist.id))) or 0)
            music_folders = int(
                session.scalar(
                    select(func.count(LibraryLocation.id)).where(
                        LibraryLocation.media_type == "music",
                        LibraryLocation.is_enabled.is_(True),
                    )
                )
                or 0
            )
            movie_folders = int(
                session.scalar(
                    select(func.count(LibraryLocation.id)).where(
                        LibraryLocation.media_type == "movie",
                        LibraryLocation.is_enabled.is_(True),
                    )
                )
                or 0
            )

            track_rows = session.execute(
                select(
                    Track.id,
                    Track.title,
                    Artist.name,
                    Album.title,
                    Track.added_at,
                )
                .select_from(Track)
                .outerjoin(Artist, Track.artist_id == Artist.id)
                .outerjoin(Album, Track.album_id == Album.id)
                .where(Track.is_available.is_(True))
                .order_by(Track.added_at.desc(), Track.id.desc())
                .limit(limit)
            ).all()
            movie_rows = session.execute(
                select(Movie.id, Movie.title, Movie.year, Movie.added_at)
                .where(Movie.is_available.is_(True))
                .order_by(Movie.added_at.desc(), Movie.id.desc())
                .limit(limit)
            ).all()
            listening_rows = session.execute(
                select(
                    ListeningSession.track_title,
                    ListeningSession.artist_name,
                    ListeningSession.started_at,
                    ListeningSession.listened_seconds,
                    ListeningSession.qualified_play,
                    case(
                        (Track.is_available.is_(True), Track.id),
                        else_=None,
                    ),
                )
                .select_from(ListeningSession)
                .outerjoin(Track, ListeningSession.track_id == Track.id)
                .where(ListeningSession.listened_seconds > 0)
                .order_by(ListeningSession.started_at.desc(), ListeningSession.id.desc())
                .limit(limit)
            ).all()
            continue_watching_rows = session.execute(
                select(
                    Movie.id,
                    Movie.title,
                    Movie.year,
                    Movie.last_position_seconds,
                    Movie.runtime_seconds,
                    Movie.last_watched_at,
                )
                .where(
                    Movie.is_available.is_(True),
                    Movie.is_watched.is_(False),
                    Movie.last_position_seconds > 0,
                )
                .order_by(
                    func.coalesce(Movie.last_watched_at, Movie.updated_at).desc(),
                    Movie.id.desc(),
                )
                .limit(limit)
            ).all()

        return HomeDashboardData(
            summary=DashboardSummary(
                tracks=tracks,
                artists=artists,
                albums=albums,
                movies=movies,
                playlists=playlists,
                music_folders=music_folders,
                movie_folders=movie_folders,
            ),
            recently_added_tracks=tuple(
                RecentlyAddedTrack(
                    title=row[1],
                    artist=row[2] or "Unknown Artist",
                    album=row[3] or "Unknown Album",
                    added_at=row[4],
                    track_id=int(row[0]) if row[0] is not None else None,
                )
                for row in track_rows
            ),
            recently_added_movies=tuple(
                RecentlyAddedMovie(
                    title=row[1],
                    year=row[2],
                    added_at=row[3],
                    movie_id=int(row[0]) if row[0] is not None else None,
                )
                for row in movie_rows
            ),
            recent_listening=tuple(
                RecentListeningItem(
                    title=row[0],
                    artist=row[1] or "Unknown Artist",
                    started_at=row[2],
                    listened_seconds=max(0.0, float(row[3] or 0.0)),
                    qualified_play=bool(row[4]),
                    track_id=int(row[5]) if row[5] is not None else None,
                )
                for row in listening_rows
            ),
            continue_watching=tuple(
                ContinueWatchingMovie(
                    movie_id=int(row[0]),
                    title=row[1],
                    year=row[2],
                    position_seconds=max(0.0, float(row[3] or 0.0)),
                    runtime_seconds=(
                        max(0.0, float(row[4])) if row[4] is not None else None
                    ),
                    last_watched_at=row[5],
                )
                for row in continue_watching_rows
            ),
        )
