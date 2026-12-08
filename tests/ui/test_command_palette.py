from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    LibraryLocation,
    Movie,
    MovieCollection,
    Playlist,
    SmartPlaylist,
    Track,
)
from meloreel.ui.command_palette import CommandPalette, PaletteEntry


def _seed_palette_library(database: Database, root: Path) -> None:
    music_location = LibraryLocation(
        path=str(root / "music"),
        media_type="music",
        is_enabled=True,
    )
    movie_location = LibraryLocation(
        path=str(root / "movies"),
        media_type="movie",
        is_enabled=True,
    )
    with database.session() as session:
        session.add_all((music_location, movie_location))
        session.flush()

        artist = Artist(name="Palette Artist", name_key="palette artist")
        session.add(artist)
        session.flush()

        album = Album(
            title="Palette Album",
            identity_key="palette-album-artist",
            artist_id=artist.id,
        )
        session.add(album)
        session.flush()

        session.add_all(
            (
                Track(
                    library_location_id=music_location.id,
                    path=str(root / "music" / "palette-track.flac"),
                    file_size=1024,
                    modified_at_ns=1,
                    title="Palette Track",
                    artist_id=artist.id,
                    album_id=album.id,
                ),
                Movie(
                    library_location_id=movie_location.id,
                    path=str(root / "movies" / "palette-film.mp4"),
                    file_size=2048,
                    modified_at_ns=2,
                    title="Palette Film",
                    metadata_signature="palette-film-signature",
                ),
                Playlist(name="Palette Playlist", name_key="palette playlist"),
                SmartPlaylist(
                    name="Palette Smart Mix",
                    name_key="palette smart mix",
                    rules_json="{}",
                    match_all=True,
                ),
                MovieCollection(
                    name="Palette Collection",
                    name_key="palette collection",
                ),
            )
        )


@pytest.mark.ui
def test_command_palette_searches_all_supported_local_library_types(
    qtbot, tmp_path: Path
) -> None:
    database = Database.from_path(tmp_path / "command-palette.db")
    database.initialize()
    try:
        _seed_palette_library(database, tmp_path)
        palette = CommandPalette(database, ())
        qtbot.addWidget(palette)

        results = palette._search_library("Palette")
        found = {(entry.kind, entry.title) for entry in results}

        assert ("track", "Palette Track") in found
        assert ("artist", "Palette Artist") in found
        assert ("album", "Palette Album") in found
        assert ("movie", "Palette Film") in found
        assert ("playlist", "Palette Playlist") in found
        assert ("smart_playlist", "Palette Smart Mix") in found
        assert ("collection", "Palette Collection") in found
        assert all(entry.entity_id is not None for entry in results)
    finally:
        database.close()


@pytest.mark.ui
def test_command_palette_filters_commands_and_exposes_search_focus(
    qtbot, tmp_path: Path
) -> None:
    database = Database.from_path(tmp_path / "palette-commands.db")
    database.initialize()
    commands = (
        PaletteEntry(
            kind="command",
            title="Search Music",
            subtitle="Focus the Music search field",
            action="search_music",
            keywords="find tracks",
        ),
        PaletteEntry(
            kind="command",
            title="Resume Last Movie",
            subtitle="Continue the most recent movie",
            action="resume_movie",
            keywords="continue cinema",
        ),
    )
    palette = CommandPalette(database, commands)
    qtbot.addWidget(palette)
    try:
        assert [item.title for item in palette._matching_commands("resume movie")] == [
            "Resume Last Movie"
        ]

        palette.prepare_to_open()
        assert palette.isVisible()
        assert palette.focusProxy() is palette.search_edit
        assert palette.search_edit.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert palette.results_list.count() == len(commands)
    finally:
        palette.close()
        database.close()
