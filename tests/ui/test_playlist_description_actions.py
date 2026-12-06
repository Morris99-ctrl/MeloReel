from pathlib import Path

import pytest
from PySide6.QtWidgets import QInputDialog

from meloreel.database.connection import Database
from meloreel.ui.music.library_page import MusicLibraryPage


@pytest.mark.ui
def test_playlist_description_can_be_edited_displayed_and_cleared(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    playlist_id = page.playlist_service.create_playlist("Late Night Mix")
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))

    assert page.edit_playlist_description_button.isEnabled()
    assert (
        page.playlist_description_label.text()
        == "No description yet. Choose Edit Description to add one."
    )

    monkeypatch.setattr(
        QInputDialog,
        "getMultiLineText",
        lambda *_args, **_kwargs: ("  Warm synths\r\nfor the late drive.  ", True),
    )
    page.edit_playlist_description_button.click()

    expected = "Warm synths\nfor the late drive."
    assert page.playlist_service.list_playlists()[0].description == expected
    assert page.playlist_description_label.text() == expected
    assert page.playlist_description_label.toolTip() == expected
    assert page.playlist_combo.currentData() == playlist_id
    assert page.status_label.text() == "Playlist description updated."

    monkeypatch.setattr(
        QInputDialog,
        "getMultiLineText",
        lambda *_args, **_kwargs: ("  \r\n ", True),
    )
    page.edit_playlist_description_button.click()

    assert page.playlist_service.list_playlists()[0].description is None
    assert (
        page.playlist_description_label.text()
        == "No description yet. Choose Edit Description to add one."
    )
    assert page.status_label.text() == "Playlist description cleared."
    database.close()
