"""Central design tokens and application-wide styling for the Velvet Vault UI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtWidgets import QApplication, QWidget


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Semantic colours used by one MeloReel workspace."""

    canvas: str
    surface: str
    surface_raised: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_text: str


BASE_PALETTE: Final = ThemePalette(
    canvas="#0B0A10", surface="#14121D", surface_raised="#1B1826",
    border="rgba(255, 255, 255, 0.08)", text="#F4F3F8", text_muted="#A1A1AA",
    accent="#FFB347", accent_hover="#FFC66E", accent_soft="#3A2A17",
    accent_text="#160F08",
)

MUSIC_PALETTE: Final = ThemePalette(
    canvas=BASE_PALETTE.canvas, surface=BASE_PALETTE.surface,
    surface_raised=BASE_PALETTE.surface_raised, border=BASE_PALETTE.border,
    text=BASE_PALETTE.text, text_muted=BASE_PALETTE.text_muted,
    accent="#FF6B4A", accent_hover="#FF947D", accent_soft="#3A1D1A",
    accent_text="#190D0A",
)

STUDIO_PALETTE: Final = ThemePalette(
    canvas=BASE_PALETTE.canvas, surface=BASE_PALETTE.surface,
    surface_raised=BASE_PALETTE.surface_raised, border=BASE_PALETTE.border,
    text=BASE_PALETTE.text, text_muted=BASE_PALETTE.text_muted,
    accent="#FFB347", accent_hover="#FFD080", accent_soft="#3A2A17",
    accent_text="#160F08",
)

CINEMA_PALETTE: Final = ThemePalette(
    canvas=BASE_PALETTE.canvas, surface=BASE_PALETTE.surface,
    surface_raised=BASE_PALETTE.surface_raised, border=BASE_PALETTE.border,
    text=BASE_PALETTE.text, text_muted=BASE_PALETTE.text_muted,
    accent="#8B5CF6", accent_hover="#A78BFA", accent_soft="#281D45",
    accent_text="#FFFFFF",
)

ANALYTICS_PALETTE: Final = ThemePalette(
    canvas=BASE_PALETTE.canvas, surface=BASE_PALETTE.surface,
    surface_raised=BASE_PALETTE.surface_raised, border=BASE_PALETTE.border,
    text=BASE_PALETTE.text, text_muted=BASE_PALETTE.text_muted,
    accent="#38BDF8", accent_hover="#7DD3FC", accent_soft="#133044",
    accent_text="#07131B",
)

WORKSPACE_PALETTES: Final[dict[str, ThemePalette]] = {
    "home": BASE_PALETTE, "music": MUSIC_PALETTE, "studio": STUDIO_PALETTE,
    "cinema": CINEMA_PALETTE, "analytics": ANALYTICS_PALETTE,
    "settings": BASE_PALETTE, "shell": BASE_PALETTE,
}


def palette_for_workspace(workspace: str) -> ThemePalette:
    """Return a workspace palette or raise for an unsupported workspace."""

    try:
        return WORKSPACE_PALETTES[workspace]
    except KeyError as exc:
        supported = ", ".join(sorted(WORKSPACE_PALETTES))
        raise ValueError(
            f"Unsupported MeloReel workspace {workspace!r}. Expected one of: {supported}."
        ) from exc


def build_application_stylesheet() -> str:
    """Build the shared Qt stylesheet from semantic design tokens."""

    palette = BASE_PALETTE
    return f"""
        QWidget {{
            color: {palette.text};
            font-family: "Segoe UI";
            font-size: 10pt;
        }}
        QMainWindow, QStackedWidget#pageStack,
        QWidget#homeDashboardPage, QWidget#musicLibraryPage,
        QWidget#cinemaPage, QWidget#analyticsPage, QWidget#settingsPage {{
            background: {palette.canvas};
        }}
        QFrame#topBar {{
            background: #11101A;
            border-bottom: 1px solid {palette.border};
        }}
        QLabel#brandMark {{
            color: #FFFFFF;
            background: qlineargradient(x1:0, y1:1, x2:1, y2:0,
                stop:0 #FF6B4A, stop:0.52 #FFB347, stop:1 #8B5CF6);
            border: 1px solid rgba(255,255,255,0.14);
            border-radius: 11px;
            font-size: 24px;
            font-weight: 700;
        }}
        QLabel#topBarBrandName {{ color: #FFFFFF; font-size: 16px; font-weight: 750; }}
        QLabel#topBarTagline {{ color: #858193; font-size: 8px; font-weight: 700; letter-spacing: 1px; }}
        QPushButton#commandCenterButton {{
            min-height: 36px; background: #1B1826; color: #C7C3D1;
            border: 1px solid rgba(255,255,255,0.09); border-radius: 11px;
            padding: 7px 14px; text-align: left; font-size: 10px;
        }}
        QPushButton#commandCenterButton:hover {{ background: #242033; border-color: #8B6BC7; color: #FFFFFF; }}
        QFrame#audioFocusBadge {{ background: #191624; border: 1px solid rgba(255,255,255,0.09); border-radius: 15px; }}
        QLabel#audioFocusCaption {{ color: #858193; font-size: 8px; font-weight: 700; letter-spacing: 0.8px; }}
        QLabel#audioFocusOwnerLabel {{ color: #F4F3F8; font-size: 10px; font-weight: 700; }}
        QLabel#audioFocusDot {{ color: #707080; font-size: 13px; }}
        QLabel#audioFocusDot[owner="music"] {{ color: #FF6B4A; }}
        QLabel#audioFocusDot[owner="studio"] {{ color: #FFB347; }}
        QLabel#audioFocusDot[owner="cinema"] {{ color: #A78BFA; }}
        QLabel#audioFocusDot[owner="idle"] {{ color: #707080; }}
        QScrollArea, QScrollArea > QWidget > QWidget {{
            background: transparent;
            border: none;
        }}
        QFrame#sidebar {{
            background: {palette.surface};
            border-right: 1px solid {palette.border};
        }}
        QLabel#brand {{
            color: #FFFFFF;
            font-size: 25px;
            font-weight: 700;
        }}
        QLabel#tagline, QLabel#sectionLabel, QLabel#eyebrow,
        QLabel#cardEyebrow, QLabel#homeEyebrow, QLabel#analyticsEyebrow,
        QLabel#settingsEyebrow, QLabel#homeMetricCaption,
        QLabel#analyticsMetricCaption, QLabel#analyticsSectionHeading,
        QLabel#settingsSectionHeading {{
            color: #8995A5;
            font-size: 9px;
            font-weight: 700;
            letter-spacing: 1.1px;
        }}
        QLabel#pageTitle, QLabel#homeTitle, QLabel#analyticsTitle,
        QLabel#settingsTitle {{
            color: #FFFFFF;
            font-size: 29px;
            font-weight: 700;
        }}
        QLabel#pageSubtitle, QLabel#homeSubtitle, QLabel#homeFolderSummary,
        QLabel#analyticsSubtitle, QLabel#settingsSubtitle,
        QLabel#settingsDescription, QLabel#musicStatusLabel,
        QLabel#genreAiNote, QLabel#musicTrackCountLabel,
        QLabel#movieStatusLabel, QLabel#movieStatsLabel {{
            color: {palette.text_muted};
            font-size: 11px;
        }}
        QFrame#featureCard, QFrame#statusCard, QFrame#placeholderCard,
        QFrame#homeMetricCard, QFrame#homePanel,
        QFrame#analyticsMetricCard, QFrame#analyticsPanel,
        QFrame#settingsCard, QFrame#musicTableFrame,
        QFrame#movieTableFrame, QFrame#movieDetailFrame {{
            background: {palette.surface};
            border: 1px solid {palette.border};
            border-radius: 11px;
        }}
        QLabel#cardHeading {{
            color: #F4F6F8;
            font-size: 17px;
            font-weight: 600;
        }}
        QLabel#cardDescription, QLabel#placeholderText {{
            color: {palette.text_muted};
            font-size: 12px;
        }}
        QLabel#statusValue, QLabel#homeMetricValue,
        QLabel#volumeValueLabel {{
            color: {palette.accent}; font-size: 20px; font-weight: 700;
        }}
        QLabel#analyticsMetricValue {{
            color: {ANALYTICS_PALETTE.accent}; font-size: 20px; font-weight: 700;
        }}
        QLabel#homeSectionHeading {{
            color: #AAB5C3;
            font-size: 9px;
            font-weight: 700;
            letter-spacing: 1px;
        }}
        QLabel#homeSubtitle, QLabel#homeEmptyState {{
            color: {palette.text_muted};
            font-size: 11px;
        }}
        QLabel#musicBrowseHintLabel, QLabel#playlistDescriptionLabel,
        QLabel#musicEmptyStateLabel {{
            color: #8995A5;
            font-size: 11px;
        }}
        QLabel#musicCollectionSummaryLabel {{
            color: {MUSIC_PALETTE.accent};
            font-size: 12px;
            font-weight: 600;
        }}
        QFrame#musicCollectionSummaryFrame {{
            background: {MUSIC_PALETTE.accent_soft};
            border: 1px solid {palette.border};
            border-radius: 8px;
        }}
        QPushButton, QToolButton, QComboBox, QLineEdit {{
            background: {palette.surface_raised};
            color: {palette.text};
            border: 1px solid {palette.border};
            border-radius: 7px;
            padding: 8px 11px;
            min-height: 18px;
            selection-background-color: #4A3A55;
        }}
        QPushButton:hover, QToolButton:hover, QComboBox:hover {{
            background: #2B2537;
            border-color: #526173;
        }}
        QPushButton:disabled, QToolButton:disabled, QComboBox:disabled {{
            color: #687383;
            background: #171421;
            border-color: #30283D;
        }}
        QLineEdit:focus, QComboBox:focus, QPushButton:focus,
        QToolButton:focus, QSlider:focus {{
            border: 1px solid {MUSIC_PALETTE.accent};
        }}
        QPushButton#playSelectedButton, QPushButton#savePreferencesButton,
        QPushButton#refreshDashboardButton {{
            background: {MUSIC_PALETTE.accent};
            color: {MUSIC_PALETTE.accent_text};
            border: none;
            font-weight: 700;
        }}
        QPushButton#playSelectedButton:hover, QPushButton#savePreferencesButton:hover,
        QPushButton#refreshDashboardButton:hover {{
            background: {MUSIC_PALETTE.accent_hover};
        }}
        QPushButton#previousMonthButton, QPushButton#nextMonthButton {{
            min-width: 28px;
            min-height: 25px;
            font-size: 18px;
        }}
        QLabel#analyticsMonthLabel {{
            color: #E7EDF4;
            font-size: 12px;
            font-weight: 600;
            min-width: 112px;
        }}
        QLabel#settingsStatusLabel {{
            color: {MUSIC_PALETTE.accent};
            font-size: 11px;
        }}
        QLabel#homeEmptyState {{
            color: #758193;
        }}
        QPushButton#navigationButton {{
            background: transparent;
            color: #AEB7C4;
            border: none;
            border-radius: 8px;
            padding: 10px 12px;
            text-align: left;
            font-size: 12px;
        }}
        QPushButton#navigationButton:hover {{
            background: #2B2537;
            color: #FFFFFF;
        }}
        QPushButton#navigationButton:checked {{
            background: #202D37;
            color: #FFFFFF;
            font-weight: 600;
            border-left: 3px solid {MUSIC_PALETTE.accent};
            padding-left: 9px;
        }}
        QLabel#sidebarFooter {{
            color: #728092;
            font-size: 9px;
            letter-spacing: 0.8px;
        }}
        QTableWidget {{
            background: #12101A;
            alternate-background-color: #1B1725;
            color: {palette.text};
            gridline-color: transparent;
            border: none;
            selection-background-color: #342642;
            selection-color: #FFFFFF;
        }}
        QHeaderView::section {{
            background: #211B2A;
            color: #AEB7C4;
            padding: 8px;
            border: none;
            font-size: 9px;
            font-weight: 700;
        }}
        QTableWidget::item {{
            padding: 6px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.035);
        }}
        QTableWidget::item:hover {{
            background: #292336;
        }}
        QTabWidget#musicBrowseTabs::pane {{
            background: {palette.surface};
            border: 1px solid {palette.border};
            border-radius: 9px;
            top: -1px;
        }}
        QTabBar::tab {{
            background: {palette.surface};
            color: #A5AFBC;
            padding: 9px 18px;
            margin-right: 4px;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
        }}
        QTabBar::tab:selected {{
            background: #29213B;
            color: {MUSIC_PALETTE.accent};
        }}
        QProgressBar {{
            background: #2B2537;
            border: 1px solid {palette.border};
            border-radius: 5px;
            color: #EAF0F5;
            text-align: center;
            min-height: 8px;
        }}
        QProgressBar::chunk {{
            background: {MUSIC_PALETTE.accent};
            border-radius: 4px;
        }}
        QSlider::groove:horizontal {{
            height: 4px;
            background: #40384E;
            border-radius: 2px;
        }}
        QSlider::sub-page:horizontal {{
            background: {MUSIC_PALETTE.accent};
            border-radius: 2px;
        }}
        QSlider::handle:horizontal {{
            background: #E8F3EF;
            width: 11px;
            margin: -4px 0;
            border-radius: 5px;
        }}
        QFrame#playbackBar {{
            background: #14121D;
            border-top: 1px solid {palette.border};
        }}
        QLabel#playerArtwork {{
            background: #242033;
            color: {MUSIC_PALETTE.accent};
            border-radius: 7px;
            font-size: 23px;
        }}
        QLabel#playerTrackTitle {{
            color: #F4F6F8;
            font-size: 12px;
            font-weight: 600;
        }}
        QLabel#playerTrackArtist, QLabel#playerTimeLabel,
        QLabel#playerVolumeLabel {{
            color: #95A0AF;
            font-size: 10px;
        }}
        QFrame#playbackBar QPushButton {{
            color: #B9C2CE;
            background: transparent;
            border: none;
            padding: 5px 7px;
        }}
        QFrame#playbackBar QPushButton:hover {{
            color: #FFFFFF;
            background: #30283D;
            border-radius: 6px;
        }}
        QFrame#playbackBar QPushButton:checked,
        QPushButton#repeatButton[active="true"] {{
            color: {MUSIC_PALETTE.accent};
        }}
        QPushButton#playPauseButton {{
            background: {MUSIC_PALETTE.accent};
            color: {MUSIC_PALETTE.accent_text};
            border-radius: 17px;
            font-weight: 700;
        }}
        QPushButton#playPauseButton:hover {{
            background: {MUSIC_PALETTE.accent_hover};
        }}
        QLabel#moviePoster {{
            background: #292338;
            color: #718096;
            border-radius: 7px;
            font-size: 32px;
        }}
        QLabel#movieDetailTitle {{
            color: #FFFFFF;
            font-size: 17px;
            font-weight: 700;
        }}
        QLabel#movieDetailMeta, QLabel#movieDetailOverview {{
            color: #A5AFBC;
            font-size: 11px;
        }}
        QLabel#movieResumeProgressLabel {{
            color: {CINEMA_PALETTE.accent_hover};
            font-size: 11px;
        }}
        QFrame#cinemaVideoContainer {{
            background: #050608;
            border-radius: 8px;
        }}
        QLabel#cinemaSubtitleOverlay {{
            background: transparent;
            color: #FFFFFF;
            font-size: 19px;
        }}
        QFrame#cinemaPlaybackControls {{
            background: {palette.surface};
            border: 1px solid {palette.border};
            border-radius: 10px;
        }}
        QLabel#cinemaPlayerTitle {{
            color: #F4F6F8;
            font-size: 20px;
            font-weight: 700;
        }}
        QLabel#cinemaPlayerYear, QLabel#cinemaPlayerStatus {{
            color: #9AA6B5;
            font-size: 11px;
        }}
        QDialog#playbackQueueDialog {{
            background: {palette.canvas};
            color: {palette.text};
        }}
        QLabel#queueDialogHeading {{
            color: #8D98A8;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 1px;
        }}
        QStatusBar {{
            background: {palette.surface};
            color: #8893A1;
            border-top: 1px solid {palette.border};
        }}
        QToolTip {{
            background: #242033;
            color: #F2F4F7;
            border: 1px solid #514660;
            padding: 5px 7px;
        }}
        QMenu {{
            background: #1B1826;
            color: #F4F3F8;
            border: 1px solid rgba(255, 255, 255, 0.12);
            padding: 5px;
        }}
        QMenu::item {{
            padding: 7px 24px 7px 12px;
            border-radius: 5px;
        }}
        QMenu::item:selected {{
            background: #30283D;
            color: #FFFFFF;
        }}
        QMenu::item:disabled {{
            color: #687383;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 9px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background: #40384E;
            border-radius: 4px;
            min-height: 24px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}

        QWidget#musicLibraryPage[workspace="music"] QPushButton:hover,
        QWidget#musicLibraryPage[workspace="music"] QToolButton:hover,
        QWidget#musicLibraryPage[workspace="music"] QLineEdit:focus,
        QWidget#musicLibraryPage[workspace="music"] QComboBox:focus,
        QDialog#playbackQueueDialog[workspace="music"] QPushButton:hover {{
            border-color: {MUSIC_PALETTE.accent};
        }}
        QWidget#musicLibraryPage[workspace="music"] QProgressBar::chunk {{
            background: {MUSIC_PALETTE.accent};
        }}
        QFrame#playbackBar QSlider::sub-page:horizontal {{
            background: {MUSIC_PALETTE.accent};
        }}
        QWidget#cinemaPage[workspace="cinema"] QPushButton:hover,
        QWidget#cinemaPage[workspace="cinema"] QLineEdit:focus,
        QWidget#cinemaPage[workspace="cinema"] QComboBox:focus,
        QDialog#cinemaPlayerDialog[workspace="cinema"] QPushButton:hover {{
            border-color: {CINEMA_PALETTE.accent};
        }}
        QWidget#cinemaPage[workspace="cinema"] QProgressBar::chunk,
        QDialog#cinemaPlayerDialog[workspace="cinema"] QSlider::sub-page:horizontal {{
            background: {CINEMA_PALETTE.accent};
        }}
        QWidget#cinemaPage[workspace="cinema"] QPushButton#playMovieButton {{
            background: {CINEMA_PALETTE.accent};
            color: {CINEMA_PALETTE.accent_text};
            border-color: {CINEMA_PALETTE.accent};
            font-weight: 700;
        }}
        QWidget#cinemaPage[workspace="cinema"] QPushButton#playMovieButton:hover {{
            background: {CINEMA_PALETTE.accent_hover};
        }}
        QMainWindow[activeWorkspace="cinema"] QPushButton#navigationButton:checked {{
            background: {CINEMA_PALETTE.accent_soft};
            border-left-color: {CINEMA_PALETTE.accent};
        }}
        QMainWindow[activeWorkspace="music"] QPushButton#navigationButton:checked {{
            background: {MUSIC_PALETTE.accent_soft}; border-left-color: {MUSIC_PALETTE.accent};
        }}
        QMainWindow[activeWorkspace="studio"] QPushButton#navigationButton:checked {{
            background: {STUDIO_PALETTE.accent_soft}; border-left-color: {STUDIO_PALETTE.accent};
        }}
        QMainWindow[activeWorkspace="analytics"] QPushButton#navigationButton:checked {{
            background: {ANALYTICS_PALETTE.accent_soft}; border-left-color: {ANALYTICS_PALETTE.accent};
        }}
        QMainWindow[activeWorkspace="home"] QPushButton#navigationButton:checked,
        QMainWindow[activeWorkspace="settings"] QPushButton#navigationButton:checked {{
            background: {BASE_PALETTE.accent_soft}; border-left-color: {BASE_PALETTE.accent};
        }}
        QFrame#sidebar[collapsed="true"] QPushButton#navigationButton {{
            text-align: center;
            padding: 10px 0;
            border-left: 2px solid transparent;
        }}
        QFrame#sidebar[collapsed="true"] QPushButton#navigationButton:checked {{
            border-left-width: 2px;
            padding-left: 0;
        }}
        QPushButton#sidebarToggleButton {{
            background: transparent;
            border: 1px solid transparent;
            padding: 4px;
            min-width: 22px;
            min-height: 22px;
        }}
        QPushButton#sidebarToggleButton:hover {{
            background: #2B2537;
            border-color: {palette.border};
        }}
        QDialog#commandPalette {{
            background: {palette.surface};
            border: 1px solid #34404D;
            border-radius: 14px;
        }}
        QLabel#commandPaletteHeading {{
            color: {STUDIO_PALETTE.accent};
            font-size: 9px;
            font-weight: 700;
            letter-spacing: 1.4px;
        }}
        QLineEdit#commandPaletteSearch {{
            background: #0D0B13;
            border: 1px solid #354252;
            border-radius: 9px;
            padding: 13px 14px;
            font-size: 13px;
            min-height: 26px;
        }}
        QListWidget#commandPaletteResults {{
            background: #10161F;
            border: 1px solid {palette.border};
            border-radius: 9px;
            outline: none;
            padding: 5px;
        }}
        QListWidget#commandPaletteResults::item {{
            color: #E5EAF0;
            padding: 8px 10px;
            border-radius: 6px;
            border: 1px solid transparent;
        }}
        QListWidget#commandPaletteResults::item:hover {{
            background: #1A2632;
        }}
        QListWidget#commandPaletteResults::item:selected {{
            background: #29213B;
            border-color: {STUDIO_PALETTE.accent};
            color: #FFFFFF;
        }}
        QLabel#commandPaletteHint {{
            color: #788697;
            font-size: 9px;
        }}
        QFrame#statusToast {{
            background: #202B36;
            border: 1px solid #465568;
            border-radius: 10px;
        }}
        QLabel#statusToastMessage {{
            color: #F2F4F7;
            font-size: 10px;
        }}
    """


def install_application_theme(application: QApplication | None = None) -> None:
    """Install the shared stylesheet once an application instance exists."""

    target = application or QApplication.instance()
    if target is None:
        return
    stylesheet = build_application_stylesheet()
    if target.styleSheet() != stylesheet:
        target.setStyleSheet(stylesheet)


def apply_workspace_theme(widget: QWidget, workspace: str) -> None:
    """Tag a root widget so workspace-specific accent rules can be applied."""

    palette_for_workspace(workspace)
    install_application_theme()
    widget.setProperty("workspace", workspace)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()
