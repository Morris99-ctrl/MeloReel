from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from meloreel.ui.icons import available_icon_names, svg_icon
from meloreel.ui.main_window import MainWindow
from meloreel.ui.theme import (
    ANALYTICS_PALETTE,
    CINEMA_PALETTE,
    MUSIC_PALETTE,
    STUDIO_PALETTE,
    apply_workspace_theme,
    build_application_stylesheet,
    install_application_theme,
    palette_for_workspace,
)


@pytest.mark.ui
def test_application_theme_uses_velvet_vault_tokens(qtbot) -> None:
    app = QApplication.instance()
    assert app is not None

    install_application_theme(app)

    stylesheet = app.styleSheet()
    assert "#0B0A10" in stylesheet
    assert "#14121D" in stylesheet
    assert "rgba(255, 255, 255, 0.08)" in stylesheet
    assert "#FF6B4A" in stylesheet
    assert "#FFB347" in stylesheet
    assert "#8B5CF6" in stylesheet
    assert "#38BDF8" in stylesheet


def test_workspace_palettes_keep_music_studio_and_cinema_accents_distinct() -> None:
    assert palette_for_workspace("music") == MUSIC_PALETTE
    assert palette_for_workspace("studio") == STUDIO_PALETTE
    assert palette_for_workspace("cinema") == CINEMA_PALETTE
    assert palette_for_workspace("analytics") == ANALYTICS_PALETTE
    assert MUSIC_PALETTE.accent == "#FF6B4A"
    assert STUDIO_PALETTE.accent == "#FFB347"
    assert CINEMA_PALETTE.accent == "#8B5CF6"
    assert ANALYTICS_PALETTE.accent == "#38BDF8"


def test_unknown_workspace_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported MeloReel workspace"):
        palette_for_workspace("unknown")


@pytest.mark.ui
def test_workspace_theme_tags_widget_without_local_stylesheet(qtbot) -> None:
    widget = QWidget()
    qtbot.addWidget(widget)

    apply_workspace_theme(widget, "cinema")

    assert widget.property("workspace") == "cinema"
    assert widget.styleSheet() == ""


@pytest.mark.ui
def test_bundled_svg_icons_render_and_are_tintable(qtbot) -> None:
    names = available_icon_names()
    assert {"home", "music", "cinema", "analytics", "settings", "search"} <= set(names)

    music_icon = svg_icon("music", color="#FF6B4A", size=24)
    cinema_icon = svg_icon("cinema", color="#8B5CF6", size=32)

    assert not music_icon.isNull()
    assert not cinema_icon.isNull()
    assert not music_icon.pixmap(24, 24).isNull()
    assert not cinema_icon.pixmap(32, 32).isNull()


def test_svg_icon_rejects_unknown_names_and_invalid_sizes() -> None:
    with pytest.raises(ValueError, match="Unknown MeloReel icon"):
        svg_icon("not-a-real-icon")

    with pytest.raises(ValueError, match="Icon size"):
        svg_icon("home", size=8)


def test_stylesheet_builder_is_stable_and_workspace_aware() -> None:
    stylesheet = build_application_stylesheet()

    assert 'QWidget#musicLibraryPage[workspace="music"]' in stylesheet
    assert 'QWidget#cinemaPage[workspace="cinema"]' in stylesheet
    assert 'QMainWindow[activeWorkspace="cinema"]' in stylesheet


def test_toolbutton_and_menu_controls_use_velvet_vault_styles() -> None:
    stylesheet = build_application_stylesheet()

    assert "QPushButton, QToolButton, QComboBox, QLineEdit" in stylesheet
    assert "QToolButton:hover" in stylesheet
    assert "QMenu::item:selected" in stylesheet
    assert "background: #1B1826" in stylesheet


@pytest.mark.ui
def test_main_window_switches_workspace_accent_without_retheming_player(qtbot, tmp_path) -> None:
    window = MainWindow(tmp_path / "velvet-vault.db")
    qtbot.addWidget(window)

    assert window.property("activeWorkspace") == "home"
    assert window.player_bar.property("workspace") == "music"

    window._show_page("Music")
    assert window.property("activeWorkspace") == "music"
    assert window.music_page is not None
    assert window.music_page.property("workspace") == "music"

    window._show_page("Cinema")
    assert window.property("activeWorkspace") == "cinema"
    assert window.cinema_page is not None
    assert window.cinema_page.property("workspace") == "cinema"
    assert window.player_bar.property("workspace") == "music"


@pytest.mark.ui
def test_main_window_exposes_velvet_vault_header_and_live_audio_focus(qtbot, tmp_path) -> None:
    window = MainWindow(tmp_path / "velvet-vault-header.db")
    qtbot.addWidget(window)

    assert window.top_bar.objectName() == "topBar"
    assert window.command_center_button.accessibleName() == "Open Command Center"
    assert window.audio_focus_owner_label.text() == "Idle"

    window._on_music_playback_state_changed("playing")
    assert window.audio_focus_owner_label.text() == "Music"

    window._on_music_playback_state_changed("paused")
    assert window.audio_focus_owner_label.text() == "Idle"

    window._on_cinema_audio_state_changed("playing")
    assert window.audio_focus_owner_label.text() == "Cinema"

    window._on_studio_playback_started()
    assert window.audio_focus_owner_label.text() == "Studio"

    window._on_studio_playback_stopped()
    assert window.audio_focus_owner_label.text() == "Idle"
