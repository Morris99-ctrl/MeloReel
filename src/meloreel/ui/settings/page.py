"""Application preferences and local storage information."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from meloreel.core.preferences import (
    AppPreferences,
    AppPreferencesService,
    DEFAULT_START_PAGE,
    DEFAULT_VOLUME_PERCENT,
    START_PAGES,
)


class SettingsPage(QWidget):
    """Edit supported application preferences without changing media files."""

    preferences_saved = Signal(object)

    def __init__(
        self,
        preferences_service: AppPreferencesService,
        database_path: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.preferences_service = preferences_service
        self.database_path = database_path.expanduser().resolve()
        self.preferences = self.preferences_service.load()
        self._build_interface()
        self._apply_styles()
        self._populate_preferences(self.preferences)

    def _build_interface(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(42, 34, 42, 34)
        layout.setSpacing(17)

        eyebrow = QLabel("MELOREEL  /  PREFERENCES")
        eyebrow.setObjectName("settingsEyebrow")
        title = QLabel("Settings")
        title.setObjectName("settingsTitle")
        subtitle = QLabel("Choose how MeloReel opens and set your preferred music volume.")
        subtitle.setObjectName("settingsSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        startup_card = QFrame()
        startup_card.setObjectName("settingsCard")
        startup_layout = QVBoxLayout(startup_card)
        startup_layout.setContentsMargins(20, 18, 20, 18)
        startup_layout.setSpacing(10)
        startup_heading = QLabel("STARTUP")
        startup_heading.setObjectName("settingsSectionHeading")
        startup_description = QLabel("Choose the section shown when you launch MeloReel.")
        startup_description.setObjectName("settingsDescription")
        self.start_page_combo = QComboBox()
        self.start_page_combo.setObjectName("startupPageCombo")
        for page in START_PAGES:
            self.start_page_combo.addItem(page, page)
        self.start_page_combo.setMinimumWidth(220)
        startup_layout.addWidget(startup_heading)
        startup_layout.addWidget(startup_description)
        startup_layout.addWidget(self.start_page_combo, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(startup_card)

        playback_card = QFrame()
        playback_card.setObjectName("settingsCard")
        playback_layout = QVBoxLayout(playback_card)
        playback_layout.setContentsMargins(20, 18, 20, 18)
        playback_layout.setSpacing(10)
        playback_heading = QLabel("PLAYBACK")
        playback_heading.setObjectName("settingsSectionHeading")
        playback_description = QLabel(
            "Set the initial music playback volume. You can still adjust it from the player bar."
        )
        playback_description.setObjectName("settingsDescription")
        volume_row = QHBoxLayout()
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("defaultVolumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setMinimumWidth(260)
        self.volume_value_label = QLabel()
        self.volume_value_label.setObjectName("volumeValueLabel")
        self.volume_value_label.setMinimumWidth(44)
        self.volume_slider.valueChanged.connect(self._update_volume_label)
        volume_row.addWidget(self.volume_slider, 1)
        volume_row.addWidget(self.volume_value_label)
        playback_layout.addWidget(playback_heading)
        playback_layout.addWidget(playback_description)
        playback_layout.addLayout(volume_row)
        layout.addWidget(playback_card)

        storage_card = QFrame()
        storage_card.setObjectName("settingsCard")
        storage_layout = QVBoxLayout(storage_card)
        storage_layout.setContentsMargins(20, 18, 20, 18)
        storage_layout.setSpacing(10)
        storage_heading = QLabel("LOCAL DATA")
        storage_heading.setObjectName("settingsSectionHeading")
        storage_description = QLabel(
            "MeloReel keeps its catalogue and preferences on this computer. Original media files are not moved or edited."
        )
        storage_description.setObjectName("settingsDescription")
        storage_description.setWordWrap(True)
        details = QFormLayout()
        details.setHorizontalSpacing(18)
        details.setVerticalSpacing(8)
        self.database_path_label = QLabel(str(self.database_path))
        self.database_path_label.setObjectName("databasePathLabel")
        self.database_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.database_path_label.setWordWrap(True)
        self.database_size_label = QLabel(self._database_size_text())
        self.database_size_label.setObjectName("databaseSizeLabel")
        details.addRow("Database location", self.database_path_label)
        details.addRow("Database size", self.database_size_label)
        storage_layout.addWidget(storage_heading)
        storage_layout.addWidget(storage_description)
        storage_layout.addLayout(details)
        layout.addWidget(storage_card)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save Preferences")
        self.save_button.setObjectName("savePreferencesButton")
        self.save_button.clicked.connect(self._save_preferences)
        self.reset_button = QPushButton("Restore Defaults")
        self.reset_button.setObjectName("resetPreferencesButton")
        self.reset_button.clicked.connect(self._restore_defaults)
        self.status_label = QLabel("")
        self.status_label.setObjectName("settingsStatusLabel")
        self.status_label.setWordWrap(True)
        actions.addWidget(self.save_button)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget { background: #101318; color: #F2F4F7; }
            QLabel#settingsEyebrow, QLabel#settingsSectionHeading {
                color: #8D98A8; font-size: 9px; font-weight: 700; letter-spacing: 1.1px;
            }
            QLabel#settingsTitle { color: #FFFFFF; font-size: 28px; font-weight: 700; }
            QLabel#settingsSubtitle, QLabel#settingsDescription {
                color: #A5AFBC; font-size: 12px;
            }
            QFrame#settingsCard {
                background: #191F28; border: 1px solid #2A3340; border-radius: 9px;
            }
            QComboBox {
                background: #202833; color: #F2F4F7; border: 1px solid #3A4553;
                border-radius: 6px; padding: 7px 9px; min-height: 20px;
            }
            QSlider::groove:horizontal { height: 5px; background: #3A4553; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #63D6B0; border-radius: 2px; }
            QSlider::handle:horizontal { background: #E8F3EF; width: 12px; margin: -4px 0; border-radius: 6px; }
            QLabel#volumeValueLabel { color: #63D6B0; font-weight: 700; }
            QLabel#databasePathLabel, QLabel#databaseSizeLabel { color: #D2D8E0; font-size: 11px; }
            QPushButton {
                background: #26323F; color: #F2F4F7; border: 1px solid #3A4553;
                border-radius: 6px; padding: 9px 13px;
            }
            QPushButton:hover { background: #314152; }
            QPushButton#savePreferencesButton {
                background: #63D6B0; color: #101318; border: none; font-weight: 700;
            }
            QPushButton#savePreferencesButton:hover { background: #83E6C4; }
            QLabel#settingsStatusLabel { color: #63D6B0; font-size: 11px; }
            """
        )

    def _populate_preferences(self, preferences: AppPreferences) -> None:
        index = self.start_page_combo.findData(preferences.start_page)
        self.start_page_combo.setCurrentIndex(index if index >= 0 else 0)
        self.volume_slider.setValue(preferences.default_volume_percent)
        self._update_volume_label(self.volume_slider.value())

    def _update_volume_label(self, value: int) -> None:
        self.volume_value_label.setText(f"{value}%")

    def _save_preferences(self) -> None:
        preferences = AppPreferences(
            start_page=str(self.start_page_combo.currentData() or DEFAULT_START_PAGE),
            default_volume_percent=self.volume_slider.value(),
        )
        try:
            self.preferences = self.preferences_service.save(preferences)
        except ValueError as exc:
            self.status_label.setText(f"Could not save preferences: {exc}")
            return
        self.preferences_saved.emit(self.preferences)
        self.status_label.setText(
            "Preferences saved. Volume is updated now; the startup section is used next time MeloReel opens."
        )

    def _restore_defaults(self) -> None:
        self.preferences = self.preferences_service.reset_to_defaults()
        self._populate_preferences(self.preferences)
        self.preferences_saved.emit(self.preferences)
        self.status_label.setText("Default preferences restored.")

    def _database_size_text(self) -> str:
        try:
            size = self.database_path.stat().st_size
        except OSError:
            return "Not available"
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.2f} MB"
