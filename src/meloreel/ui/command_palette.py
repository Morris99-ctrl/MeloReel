"""Offline command palette for navigating and searching the local MeloReel library."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from sqlalchemy import func, or_, select

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    Movie,
    MovieCollection,
    Playlist,
    SmartPlaylist,
    Track,
)

logger = logging.getLogger("meloreel.ui.command_palette")


@dataclass(frozen=True, slots=True)
class PaletteEntry:
    """One command or local-library result shown by the command palette."""

    kind: str
    title: str
    subtitle: str
    entity_id: int | None = None
    location_id: int | None = None
    action: str | None = None
    keywords: str = ""


class CommandPalette(QDialog):
    """Search local music, movies, playlists and collections without network access."""

    entry_selected = Signal(object)

    def __init__(
        self,
        database: Database,
        commands: tuple[PaletteEntry, ...],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.commands = commands
        self.setObjectName("commandPalette")
        self.setWindowTitle("MeloReel Command Center")
        self.setModal(True)
        self.setMinimumWidth(560)
        self.resize(680, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        heading = QLabel("COMMAND CENTER")
        heading.setObjectName("commandPaletteHeading")
        layout.addWidget(heading)

        self.search_edit = QLineEdit(self)
        self.search_edit.setObjectName("commandPaletteSearch")
        self.search_edit.setPlaceholderText(
            "Search tracks, artists, albums, movies, playlists or commands…"
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaxLength(160)
        self.search_edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocusProxy(self.search_edit)
        self.search_edit.installEventFilter(self)
        self.search_edit.textChanged.connect(self._schedule_refresh)
        layout.addWidget(self.search_edit)

        self.results_list = QListWidget(self)
        self.results_list.setObjectName("commandPaletteResults")
        self.results_list.setSpacing(4)
        self.results_list.setUniformItemSizes(True)
        self.results_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.results_list.itemActivated.connect(self._activate_item)
        layout.addWidget(self.results_list, 1)

        hint = QLabel("↑ ↓ Navigate     Enter Open     Esc Close")
        hint.setObjectName("commandPaletteHint")
        layout.addWidget(hint)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(100)
        self._refresh_timer.timeout.connect(self._refresh_results)
        self._refresh_results()

    def prepare_to_open(self) -> None:
        """Reset the query and present the palette with keyboard focus."""
        self.search_edit.clear()
        self._refresh_results()
        self.show()
        self.raise_()
        self.activateWindow()
        self._focus_search_edit()
        QTimer.singleShot(0, self._focus_search_edit)

    def _focus_search_edit(self) -> None:
        if self.isVisible():
            self.search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _schedule_refresh(self, _value: str = "") -> None:
        self._refresh_timer.start()

    def _refresh_results(self) -> None:
        query = self.search_edit.text().strip()
        entries = self._matching_commands(query)
        if query:
            try:
                entries.extend(self._search_library(query))
            except Exception:
                logger.exception("Command palette library search failed")

        self.results_list.clear()
        for entry in entries:
            category = {
                "command": "ACTION",
                "track": "TRACK",
                "artist": "ARTIST",
                "album": "ALBUM",
                "movie": "MOVIE",
                "playlist": "PLAYLIST",
                "smart_playlist": "SMART PLAYLIST",
                "collection": "COLLECTION",
            }.get(entry.kind, entry.kind.upper())
            item = QListWidgetItem(
                f"{category}   ·   {entry.title}\n{entry.subtitle}"
            )
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(entry.subtitle)
            item.setSizeHint(QSize(0, 58))
            self.results_list.addItem(item)

        if not entries:
            empty = QListWidgetItem(
                "No matching commands or library items. Try a different search."
            )
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            empty.setSizeHint(QSize(0, 48))
            self.results_list.addItem(empty)
        elif self.results_list.count():
            self.results_list.setCurrentRow(0)

    def _matching_commands(self, query: str) -> list[PaletteEntry]:
        if not query:
            return list(self.commands)
        tokens = query.casefold().split()
        matches = []
        for command in self.commands:
            searchable = (
                f"{command.title} {command.subtitle} {command.keywords}"
            ).casefold()
            if all(token in searchable for token in tokens):
                matches.append(command)
        return matches

    def _search_library(self, query: str) -> list[PaletteEntry]:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        results: list[PaletteEntry] = []
        with self.database.session() as session:
            track_rows = session.execute(
                select(Track.id, Track.title, Artist.name, Album.title, Track.library_location_id)
                .outerjoin(Artist, Track.artist_id == Artist.id)
                .outerjoin(Album, Track.album_id == Album.id)
                .where(
                    Track.is_available.is_(True),
                    or_(
                        Track.title.ilike(pattern, escape="\\"),
                        Track.path.ilike(pattern, escape="\\"),
                        Artist.name.ilike(pattern, escape="\\"),
                        Album.title.ilike(pattern, escape="\\"),
                    ),
                )
                .order_by(func.lower(Track.title), Track.id)
                .limit(6)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="track",
                    title=str(title),
                    subtitle=f"{artist or 'Unknown Artist'} · {album or 'Unknown Album'}",
                    entity_id=int(track_id),
                    location_id=int(location_id),
                )
                for track_id, title, artist, album, location_id in track_rows
            )

            artist_rows = session.execute(
                select(Artist.id, Artist.name, func.min(Track.library_location_id))
                .join(Track, Track.artist_id == Artist.id)
                .where(
                    Track.is_available.is_(True),
                    Artist.name.ilike(pattern, escape="\\"),
                )
                .group_by(Artist.id, Artist.name)
                .order_by(func.lower(Artist.name))
                .limit(4)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="artist",
                    title=str(name),
                    subtitle="Browse this artist in Music",
                    entity_id=int(artist_id),
                    location_id=int(location_id),
                )
                for artist_id, name, location_id in artist_rows
            )

            album_rows = session.execute(
                select(Album.id, Album.title, Artist.name, func.min(Track.library_location_id))
                .join(Track, Track.album_id == Album.id)
                .outerjoin(Artist, Album.artist_id == Artist.id)
                .where(
                    Track.is_available.is_(True),
                    Album.title.ilike(pattern, escape="\\"),
                )
                .group_by(Album.id, Album.title, Artist.name)
                .order_by(func.lower(Album.title))
                .limit(4)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="album",
                    title=str(title),
                    subtitle=f"Album · {artist or 'Unknown Artist'}",
                    entity_id=int(album_id),
                    location_id=int(location_id),
                )
                for album_id, title, artist, location_id in album_rows
            )

            movie_rows = session.execute(
                select(Movie.id, Movie.title, Movie.year)
                .where(
                    Movie.is_available.is_(True),
                    or_(
                        Movie.title.ilike(pattern, escape="\\"),
                        Movie.path.ilike(pattern, escape="\\"),
                    ),
                )
                .order_by(func.lower(Movie.title), Movie.id)
                .limit(6)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="movie",
                    title=str(title),
                    subtitle=f"Cinema · {year}" if year else "Cinema · Local movie",
                    entity_id=int(movie_id),
                )
                for movie_id, title, year in movie_rows
            )

            playlist_rows = session.execute(
                select(Playlist.id, Playlist.name)
                .where(Playlist.name.ilike(pattern, escape="\\"))
                .order_by(func.lower(Playlist.name))
                .limit(4)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="playlist",
                    title=str(name),
                    subtitle="Open this music playlist",
                    entity_id=int(playlist_id),
                )
                for playlist_id, name in playlist_rows
            )

            smart_playlist_rows = session.execute(
                select(SmartPlaylist.id, SmartPlaylist.name)
                .where(SmartPlaylist.name.ilike(pattern, escape="\\"))
                .order_by(func.lower(SmartPlaylist.name))
                .limit(4)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="smart_playlist",
                    title=str(name),
                    subtitle="Open this saved smart playlist",
                    entity_id=int(playlist_id),
                )
                for playlist_id, name in smart_playlist_rows
            )

            collection_rows = session.execute(
                select(MovieCollection.id, MovieCollection.name)
                .where(MovieCollection.name.ilike(pattern, escape="\\"))
                .order_by(func.lower(MovieCollection.name))
                .limit(4)
            ).all()
            results.extend(
                PaletteEntry(
                    kind="collection",
                    title=str(name),
                    subtitle="Open this Cinema collection",
                    entity_id=int(collection_id),
                )
                for collection_id, name in collection_rows
            )
        return results

    def _activate_current(self) -> None:
        item = self.results_list.currentItem()
        if item is not None:
            self._activate_item(item)

    def _activate_item(self, item: QListWidgetItem) -> None:
        entry = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry, PaletteEntry):
            return
        self._refresh_timer.stop()
        self.accept()
        self.entry_selected.emit(entry)

    def eventFilter(self, watched, event):  # noqa: N802 - Qt virtual method name
        if watched is self.search_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Down:
                if self.results_list.count():
                    self.results_list.setFocus()
                    self.results_list.setCurrentRow(
                        max(self.results_list.currentRow(), 0)
                    )
                return True
            if key == Qt.Key.Key_Up:
                if self.results_list.count():
                    self.results_list.setFocus()
                    self.results_list.setCurrentRow(self.results_list.count() - 1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._activate_current()
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(watched, event)
