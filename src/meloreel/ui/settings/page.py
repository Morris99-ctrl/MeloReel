"""Application preferences and local storage information."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.database.backups import DatabaseBackupService
from meloreel.core.preferences import (
    AppPreferences,
    AppPreferencesService,
    DEFAULT_START_PAGE,
    START_PAGES,
)


class SettingsPage(QWidget):
    """Edit preferences and manage safe local database backups."""

    preferences_saved = Signal(object)
    restore_backup_requested = Signal(str)

    def __init__(
        self,
        preferences_service: AppPreferencesService,
        database_path: Path,
        parent: QWidget | None = None,
        backup_service: DatabaseBackupService | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.preferences_service = preferences_service
        self.database_path = database_path.expanduser().resolve()
        self.preferences = self.preferences_service.load()
        try:
            self.backup_service = backup_service or DatabaseBackupService(
                self.preferences_service.database
            )
        except RuntimeError:
            self.backup_service = None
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
        subtitle = QLabel("Choose how MeloReel opens, set playback defaults and protect your local library.")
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
        details.addRow("Database file size", self.database_size_label)
        storage_layout.addWidget(storage_heading)
        storage_layout.addWidget(storage_description)
        storage_layout.addLayout(details)
        layout.addWidget(storage_card)

        backup_card = QFrame()
        backup_card.setObjectName("settingsCard")
        backup_layout = QVBoxLayout(backup_card)
        backup_layout.setContentsMargins(20, 18, 20, 18)
        backup_layout.setSpacing(10)
        backup_heading = QLabel("DATABASE BACKUPS")
        backup_heading.setObjectName("settingsSectionHeading")
        backup_description = QLabel(
            "Create verified snapshots of your local catalogue, playlists, ratings, "
            "collections, listening history and preferences. Restoring a backup "
            "replaces the active database and closes MeloReel so it can reopen cleanly."
        )
        backup_description.setObjectName("settingsDescription")
        backup_description.setWordWrap(True)
        self.automatic_backups_checkbox = QCheckBox(
            "Create an automatic backup every 24 hours while MeloReel is running"
        )
        self.automatic_backups_checkbox.setObjectName("automaticBackupsEnabled")
        retention_row = QHBoxLayout()
        retention_label = QLabel("Keep automatic backups")
        self.backup_retention_spin = QSpinBox()
        self.backup_retention_spin.setObjectName("backupRetentionCount")
        self.backup_retention_spin.setRange(1, 100)
        self.backup_retention_spin.setSuffix(" backups")
        retention_row.addWidget(retention_label)
        retention_row.addWidget(self.backup_retention_spin)
        retention_row.addStretch(1)
        self.backup_directory_label = QLabel(
            str(self.backup_service.backup_directory)
            if self.backup_service is not None
            else "Backups are unavailable for an in-memory database."
        )
        self.backup_directory_label.setObjectName("backupDirectoryLabel")
        self.backup_directory_label.setWordWrap(True)
        self.backup_list = QListWidget()
        self.backup_list.setObjectName("databaseBackupList")
        self.backup_list.setMinimumHeight(130)
        self.backup_list.currentRowChanged.connect(self._update_backup_actions)
        backup_actions = QHBoxLayout()
        self.create_backup_button = QPushButton("Back Up Now")
        self.create_backup_button.setObjectName("createDatabaseBackupButton")
        self.create_backup_button.clicked.connect(self._create_manual_backup)
        self.verify_backup_button = QPushButton("Verify Selected")
        self.verify_backup_button.setObjectName("verifyDatabaseBackupButton")
        self.verify_backup_button.setEnabled(False)
        self.verify_backup_button.clicked.connect(self._verify_selected_backup)
        self.restore_backup_button = QPushButton("Restore Selected")
        self.restore_backup_button.setObjectName("restoreDatabaseBackupButton")
        self.restore_backup_button.setEnabled(False)
        self.restore_backup_button.clicked.connect(self._request_restore_selected_backup)
        self.refresh_backups_button = QPushButton("Refresh")
        self.refresh_backups_button.setObjectName("refreshDatabaseBackupsButton")
        self.refresh_backups_button.clicked.connect(self.refresh_backups)
        for button in (
            self.create_backup_button,
            self.verify_backup_button,
            self.restore_backup_button,
            self.refresh_backups_button,
        ):
            backup_actions.addWidget(button)
        backup_actions.addStretch(1)
        backup_layout.addWidget(backup_heading)
        backup_layout.addWidget(backup_description)
        backup_layout.addWidget(self.automatic_backups_checkbox)
        backup_layout.addLayout(retention_row)
        backup_layout.addWidget(QLabel("Backup folder"))
        backup_layout.addWidget(self.backup_directory_label)
        backup_layout.addWidget(self.backup_list)
        backup_layout.addLayout(backup_actions)
        layout.addWidget(backup_card)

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
        apply_workspace_theme(self, "settings")

    def _populate_preferences(self, preferences: AppPreferences) -> None:
        index = self.start_page_combo.findData(preferences.start_page)
        self.start_page_combo.setCurrentIndex(index if index >= 0 else 0)
        self.volume_slider.setValue(preferences.default_volume_percent)
        self.automatic_backups_checkbox.setChecked(
            preferences.automatic_backups_enabled
        )
        self.backup_retention_spin.setValue(preferences.backup_retention_count)
        self._update_volume_label(self.volume_slider.value())
        self.refresh_backups()

    def _update_volume_label(self, value: int) -> None:
        self.volume_value_label.setText(f"{value}%")

    def _save_preferences(self) -> None:
        preferences = AppPreferences(
            start_page=str(self.start_page_combo.currentData() or DEFAULT_START_PAGE),
            default_volume_percent=self.volume_slider.value(),
            automatic_backups_enabled=self.automatic_backups_checkbox.isChecked(),
            backup_retention_count=self.backup_retention_spin.value(),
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

    def refresh_backups(self) -> None:
        """Reload managed backup records without changing the active database."""

        self.backup_list.clear()
        if self.backup_service is None:
            self.create_backup_button.setEnabled(False)
            self.verify_backup_button.setEnabled(False)
            self.restore_backup_button.setEnabled(False)
            return
        for backup in self.backup_service.list_backups():
            timestamp = backup.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            size = _format_file_size(backup.size_bytes)
            item = QListWidgetItem(
                f"{backup.kind.replace('-', ' ').title()}  ·  {timestamp}  ·  {size}"
            )
            item.setData(Qt.ItemDataRole.UserRole, str(backup.path))
            item.setToolTip(str(backup.path))
            self.backup_list.addItem(item)
        self.create_backup_button.setEnabled(True)
        self._update_backup_actions()

    def _selected_backup_path(self) -> Path | None:
        item = self.backup_list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return Path(str(value)) if value else None

    def _update_backup_actions(self, *_args) -> None:
        selected = self._selected_backup_path() is not None
        self.verify_backup_button.setEnabled(
            self.backup_service is not None and selected
        )
        self.restore_backup_button.setEnabled(
            self.backup_service is not None and selected
        )

    def _create_manual_backup(self) -> None:
        if self.backup_service is None:
            return
        try:
            backup = self.backup_service.create_backup("manual")
        except Exception as exc:
            self.status_label.setText(f"Backup failed: {exc}")
            return
        self.refresh_backups()
        self.status_label.setText(
            f"Backup created and verified: {backup.path.name}"
        )

    def _verify_selected_backup(self) -> None:
        path = self._selected_backup_path()
        if self.backup_service is None or path is None:
            return
        result = self.backup_service.verify_backup(path)
        status = "Verified" if result.is_valid else "Verification failed"
        self.status_label.setText(f"{status}: {result.message}")

    def _request_restore_selected_backup(self) -> None:
        path = self._selected_backup_path()
        if path is not None:
            self.restore_backup_requested.emit(str(path))

    def _database_size_text(self) -> str:
        try:
            size = self.database_path.stat().st_size
        except OSError:
            return "Not available"
        return _format_file_size(size)


def _format_file_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    return f"{size / (1024 * 1024 * 1024):.2f} GB"
