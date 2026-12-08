"""SQLAlchemy ORM models registered with the declarative base."""

from meloreel.database.models.album import Album
from meloreel.database.models.app_setting import AppSetting
from meloreel.database.models.artist import Artist
from meloreel.database.models.base import Base
from meloreel.database.models.genre import Genre, TrackGenre
from meloreel.database.models.library_location import LibraryLocation
from meloreel.database.models.listening_session import ListeningSession
from meloreel.database.models.movie import Movie
from meloreel.database.models.movie_watch_session import MovieWatchSession
from meloreel.database.models.movie_collection import MovieCollection, MovieCollectionItem
from meloreel.database.models.playlist import Playlist, PlaylistTrack
from meloreel.database.models.smart_playlist import SmartPlaylist
from meloreel.database.models.track import Track

__all__ = [
    "Album", "AppSetting", "Artist", "Base", "Genre", "LibraryLocation",
    "ListeningSession", "Movie", "MovieWatchSession", "MovieCollection", "MovieCollectionItem", "Playlist", "PlaylistTrack", "SmartPlaylist", "Track", "TrackGenre"
]
