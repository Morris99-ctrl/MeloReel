"""Video player window with resume support and embedded/external SRT subtitles."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtMultimediaWidgets import QVideoWidget

from meloreel.ui.theme import apply_workspace_theme
from meloreel.cinema.library import MovieListItem
from meloreel.cinema.playback import MoviePlaybackController
from meloreel.cinema.subtitles import SubtitleCue, active_subtitle_text, parse_srt
from meloreel.cinema.subtitle_preferences import (
    CinemaSubtitleAppearancePreferences,
    CinemaSubtitleAppearancePreferencesService,
)
from meloreel.cinema.watch_tracker import MovieWatchTracker
from meloreel.database.connection import Database
from meloreel.ui.cinema.subtitle_overlay import SubtitleOverlayLabel

_DEFAULT_SUBTITLE_FONT_SIZE_PX = 22
_DEFAULT_SUBTITLE_BACKGROUND_OPACITY_PERCENT = 75
_DEFAULT_SUBTITLE_POSITION = "bottom"
_DEFAULT_SUBTITLE_TEXT_COLOR = "#FFFFFF"
_DEFAULT_SUBTITLE_BACKGROUND_COLOR = "#000000"
_DEFAULT_SUBTITLE_OUTLINE_WIDTH_PX = 1
_DEFAULT_SUBTITLE_OUTLINE_COLOR = "#000000"
_DEFAULT_SUBTITLE_SHADOW_STRENGTH_PERCENT = 55

logger = logging.getLogger("meloreel.ui.cinema.player")


class MoviePlayerDialog(QDialog):
    """A separate movie player so video playback does not disrupt the music UI."""

    playback_started = Signal()
    playback_stopped = Signal()
    quality_changed = Signal(str)

    def __init__(
        self,
        database: Database,
        movie: MovieListItem,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("cinemaPlayerDialog")
        self.database = database
        self.movie = movie
        self.controller = MoviePlaybackController(self)
        self.watch_tracker = MovieWatchTracker(database, self.controller, movie.id, self)
        self._subtitle_cues: tuple[SubtitleCue, ...] = ()
        self._subtitle_path: Path | None = None
        self._subtitle_offset_ms = 0
        self._subtitle_appearance_preferences_service = (
            CinemaSubtitleAppearancePreferencesService(database)
        )
        subtitle_preferences = self._subtitle_appearance_preferences_service.load()
        self._subtitle_font_size_px = subtitle_preferences.font_size_px
        self._subtitle_background_opacity_percent = (
            subtitle_preferences.background_opacity_percent
        )
        self._subtitle_overlay_position = subtitle_preferences.position
        self._subtitle_text_color = subtitle_preferences.text_color
        self._subtitle_background_color = subtitle_preferences.background_color
        self._subtitle_outline_width_px = subtitle_preferences.outline_width_px
        self._subtitle_outline_color = subtitle_preferences.outline_color
        self._subtitle_shadow_strength_percent = (
            subtitle_preferences.shadow_strength_percent
        )
        self._extra_subtitle_paths: list[Path] = []

        self.setWindowTitle(f"Playing · {movie.title}")
        self.setMinimumSize(760, 520)
        self.resize(1120, 720)
        self._build_interface()
        self._apply_subtitle_overlay_position()
        apply_workspace_theme(self, "cinema")
        self._connect_signals()
        self.controller.set_video_output(self.video_widget)
        self.controller.load(movie, resume_position_seconds=movie.last_position_seconds)
        self._refresh_pitch_compensation_control()
        self._load_matching_sidecar_subtitles()

    def _build_interface(self) -> None:
        self._root_layout = QVBoxLayout(self)
        root = self._root_layout
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        self.header_widget = QWidget(self)
        self.header_widget.setObjectName("cinemaPlayerHeader")
        header = QHBoxLayout(self.header_widget)
        header.setContentsMargins(0, 0, 0, 0)
        title = QLabel(self.movie.title)
        title.setObjectName("cinemaPlayerTitle")
        year = QLabel(str(self.movie.year) if self.movie.year else "Local movie")
        year.setObjectName("cinemaPlayerYear")
        header.addWidget(title)
        header.addWidget(year)
        header.addStretch(1)
        self.fullscreen_button = QPushButton("Full screen")
        self.fullscreen_button.clicked.connect(self._toggle_fullscreen)
        header.addWidget(self.fullscreen_button)
        root.addWidget(self.header_widget)

        self.video_container = QWidget(self)
        self.video_container.setObjectName("cinemaVideoContainer")
        self.video_container.setMinimumHeight(340)
        stack = QStackedLayout(self.video_container)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.video_widget = QVideoWidget(self.video_container)
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.subtitle_overlay = SubtitleOverlayLabel(self.video_container)
        self.subtitle_overlay.setObjectName("cinemaSubtitleOverlay")
        self.subtitle_overlay.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        self.subtitle_overlay.setWordWrap(True)
        self.subtitle_overlay.setTextFormat(Qt.TextFormat.RichText)
        self.subtitle_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.subtitle_overlay.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        self.subtitle_overlay.setContentsMargins(36, 20, 36, 36)
        self.subtitle_overlay.hide()
        stack.addWidget(self.video_widget)
        stack.addWidget(self.subtitle_overlay)
        root.addWidget(self.video_container, 1)

        control_frame = QFrame(self)
        control_frame.setObjectName("cinemaPlaybackControls")
        controls = QVBoxLayout(control_frame)
        controls.setContentsMargins(14, 12, 14, 12)
        seek_row = QHBoxLayout()
        self.position_label = QLabel("0:00")
        self.position_label.setMinimumWidth(48)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.duration_label = QLabel("0:00")
        self.duration_label.setMinimumWidth(48)
        seek_row.addWidget(self.position_label)
        seek_row.addWidget(self.seek_slider, 1)
        seek_row.addWidget(self.duration_label)
        controls.addLayout(seek_row)

        action_row = QHBoxLayout()
        self.play_pause_button = QPushButton("Play")
        self.play_pause_button.clicked.connect(self.controller.toggle_play_pause)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.controller.stop)
        self.audio_combo = QComboBox()
        self.audio_combo.setObjectName("cinemaAudioTrackCombo")
        self.audio_combo.setMinimumWidth(190)
        self.audio_combo.addItem("No audio tracks available", None)
        self.audio_combo.setEnabled(False)
        self.audio_combo.currentIndexChanged.connect(self._audio_selection_changed)
        self.subtitle_combo = QComboBox()
        self.subtitle_combo.setMinimumWidth(210)
        self.subtitle_combo.addItem("Subtitles off", ("off", -1))
        self.subtitle_combo.currentIndexChanged.connect(self._subtitle_selection_changed)
        self.load_subtitle_button = QPushButton("Load SRT…")
        self.load_subtitle_button.clicked.connect(self._choose_subtitle_file)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setMaximumWidth(120)
        self.volume_slider.valueChanged.connect(self.controller.set_volume)
        self.playback_rate_combo = QComboBox()
        self.playback_rate_combo.setObjectName("cinemaPlaybackRateCombo")
        self.playback_rate_combo.setMinimumWidth(100)
        for rate in (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):
            self.playback_rate_combo.addItem(_format_playback_rate(rate), rate)
        self.playback_rate_combo.setCurrentIndex(
            self.playback_rate_combo.findData(self.controller.playback_rate)
        )
        self.playback_rate_combo.currentIndexChanged.connect(
            self._playback_rate_selection_changed
        )
        self.pitch_compensation_checkbox = QCheckBox("Preserve pitch")
        self.pitch_compensation_checkbox.setObjectName(
            "cinemaPitchCompensationCheck"
        )
        self.pitch_compensation_checkbox.toggled.connect(
            self._pitch_compensation_selection_changed
        )
        action_row.addWidget(self.play_pause_button)
        action_row.addWidget(self.stop_button)
        action_row.addStretch(1)
        self.quality_combo = QComboBox()
        self.quality_combo.setObjectName("cinemaQualityCombo")
        self.quality_combo.setMinimumWidth(115)
        for label, value in (
            ("Auto (Native)", "auto"),
            ("4K (2160p)", "2160p"),
            ("1080p HD", "1080p"),
            ("720p", "720p"),
            ("480p", "480p"),
        ):
            self.quality_combo.addItem(label, value)
        self.quality_combo.currentIndexChanged.connect(self._quality_selection_changed)

        self.aspect_mode_combo = QComboBox()
        self.aspect_mode_combo.setObjectName("cinemaAspectModeCombo")
        self.aspect_mode_combo.setMinimumWidth(96)
        self.aspect_mode_combo.addItem("Fit", Qt.AspectRatioMode.KeepAspectRatio)
        self.aspect_mode_combo.addItem("Fill / Crop", Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        self.aspect_mode_combo.currentIndexChanged.connect(self._aspect_mode_changed)

        action_row.addWidget(QLabel("Quality"))
        action_row.addWidget(self.quality_combo)
        action_row.addSpacing(8)
        action_row.addWidget(self.aspect_mode_combo)
        action_row.addSpacing(12)
        action_row.addWidget(QLabel("Speed"))
        action_row.addWidget(self.playback_rate_combo)
        action_row.addSpacing(12)
        action_row.addWidget(QLabel("Volume"))
        action_row.addWidget(self.volume_slider)
        action_row.addSpacing(10)
        action_row.addWidget(self.pitch_compensation_checkbox)
        controls.addLayout(action_row)

        track_row = QHBoxLayout()
        track_row.addWidget(QLabel("Audio"))
        track_row.addWidget(self.audio_combo)
        track_row.addSpacing(10)
        track_row.addWidget(QLabel("Subtitles"))
        track_row.addWidget(self.subtitle_combo)
        track_row.addWidget(self.load_subtitle_button)
        track_row.addSpacing(10)
        sync_label = QLabel("Sync")
        sync_label.setToolTip(
            "Adjust external SRT timing. Positive values delay subtitles; negative values advance them."
        )
        track_row.addWidget(sync_label)
        self.subtitle_offset_spin = QDoubleSpinBox()
        self.subtitle_offset_spin.setObjectName("cinemaSubtitleOffsetSpin")
        self.subtitle_offset_spin.setRange(-10.0, 10.0)
        self.subtitle_offset_spin.setDecimals(2)
        self.subtitle_offset_spin.setSingleStep(0.25)
        self.subtitle_offset_spin.setSuffix(" s")
        self.subtitle_offset_spin.setMaximumWidth(100)
        self.subtitle_offset_spin.setKeyboardTracking(False)
        self.subtitle_offset_spin.setToolTip(
            "Positive values delay external subtitles; negative values show them earlier."
        )
        self.subtitle_offset_spin.setEnabled(False)
        self.subtitle_offset_spin.valueChanged.connect(self._subtitle_offset_changed)
        track_row.addWidget(self.subtitle_offset_spin)
        self.subtitle_sync_reset_button = QPushButton("Reset")
        self.subtitle_sync_reset_button.setObjectName("cinemaSubtitleSyncReset")
        self.subtitle_sync_reset_button.setToolTip("Reset external subtitle timing to zero.")
        self.subtitle_sync_reset_button.setEnabled(False)
        self.subtitle_sync_reset_button.clicked.connect(self._reset_subtitle_sync)
        track_row.addWidget(self.subtitle_sync_reset_button)
        track_row.addStretch(1)
        self.subtitle_settings_button = QPushButton("Subtitles & Style")
        self.subtitle_settings_button.setObjectName("cinemaSubtitleSettingsToggle")
        self.subtitle_settings_button.setCheckable(True)
        self.subtitle_settings_button.setChecked(False)
        self.subtitle_settings_button.toggled.connect(self._toggle_subtitle_settings_panel)
        track_row.addWidget(self.subtitle_settings_button)
        controls.addLayout(track_row)

        self.subtitle_settings_panel = QWidget(control_frame)
        self.subtitle_settings_panel.setObjectName("cinemaSubtitleSettingsPanel")
        subtitle_settings_layout = QVBoxLayout(self.subtitle_settings_panel)
        subtitle_settings_layout.setContentsMargins(0, 6, 0, 0)
        subtitle_settings_layout.setSpacing(6)
        appearance_row = QHBoxLayout()
        appearance_row.addWidget(QLabel("Appearance"))
        appearance_row.addSpacing(8)
        appearance_row.addWidget(QLabel("Position"))
        self.subtitle_position_combo = QComboBox()
        self.subtitle_position_combo.setObjectName("cinemaSubtitlePositionCombo")
        self.subtitle_position_combo.addItem("Bottom", "bottom")
        self.subtitle_position_combo.addItem("Middle", "middle")
        self.subtitle_position_combo.addItem("Top", "top")
        self.subtitle_position_combo.setCurrentIndex(
            self.subtitle_position_combo.findData(self._subtitle_overlay_position)
        )
        self.subtitle_position_combo.setMaximumWidth(105)
        self.subtitle_position_combo.setToolTip(
            "Choose where external SRT subtitles appear in the video."
        )
        self.subtitle_position_combo.setEnabled(False)
        self.subtitle_position_combo.currentIndexChanged.connect(
            self._subtitle_position_changed
        )
        appearance_row.addWidget(self.subtitle_position_combo)
        appearance_row.addSpacing(12)
        self.subtitle_text_color_button = QPushButton()
        self.subtitle_text_color_button.setObjectName("cinemaSubtitleTextColorButton")
        self.subtitle_text_color_button.setMaximumWidth(120)
        self.subtitle_text_color_button.setAccessibleName("External subtitle text colour")
        self.subtitle_text_color_button.setToolTip(
            "Choose the text colour for external SRT subtitles."
        )
        self.subtitle_text_color_button.setEnabled(False)
        self.subtitle_text_color_button.clicked.connect(self._choose_subtitle_text_color)
        self._update_subtitle_text_color_button()
        appearance_row.addWidget(self.subtitle_text_color_button)
        appearance_row.addSpacing(12)
        appearance_row.addWidget(QLabel("Text size"))
        self.subtitle_font_size_spin = QSpinBox()
        self.subtitle_font_size_spin.setObjectName("cinemaSubtitleFontSizeSpin")
        self.subtitle_font_size_spin.setRange(14, 36)
        self.subtitle_font_size_spin.setSingleStep(2)
        self.subtitle_font_size_spin.setSuffix(" px")
        self.subtitle_font_size_spin.setValue(self._subtitle_font_size_px)
        self.subtitle_font_size_spin.setMaximumWidth(88)
        self.subtitle_font_size_spin.setToolTip(
            "Choose the text size for external SRT subtitles."
        )
        self.subtitle_font_size_spin.setEnabled(False)
        self.subtitle_font_size_spin.valueChanged.connect(
            self._subtitle_appearance_changed
        )
        appearance_row.addWidget(self.subtitle_font_size_spin)
        appearance_row.addSpacing(12)
        appearance_row.addWidget(QLabel("Background"))
        self.subtitle_background_color_button = QPushButton()
        self.subtitle_background_color_button.setObjectName(
            "cinemaSubtitleBackgroundColorButton"
        )
        self.subtitle_background_color_button.setMaximumWidth(120)
        self.subtitle_background_color_button.setAccessibleName(
            "External subtitle background colour"
        )
        self.subtitle_background_color_button.setToolTip(
            "Choose the background colour for external SRT subtitles."
        )
        self.subtitle_background_color_button.setEnabled(False)
        self.subtitle_background_color_button.clicked.connect(
            self._choose_subtitle_background_color
        )
        self._update_subtitle_background_color_button()
        appearance_row.addWidget(self.subtitle_background_color_button)
        self.subtitle_background_opacity_slider = QSlider(
            Qt.Orientation.Horizontal
        )
        self.subtitle_background_opacity_slider.setObjectName(
            "cinemaSubtitleBackgroundOpacitySlider"
        )
        self.subtitle_background_opacity_slider.setRange(0, 100)
        self.subtitle_background_opacity_slider.setValue(
            self._subtitle_background_opacity_percent
        )
        self.subtitle_background_opacity_slider.setMaximumWidth(140)
        self.subtitle_background_opacity_slider.setToolTip(
            "Choose the opacity of the external subtitle background."
        )
        self.subtitle_background_opacity_slider.setEnabled(False)
        self.subtitle_background_opacity_slider.valueChanged.connect(
            self._subtitle_appearance_changed
        )
        appearance_row.addWidget(self.subtitle_background_opacity_slider)
        self.subtitle_background_opacity_label = QLabel(
            f"{self._subtitle_background_opacity_percent}%"
        )
        self.subtitle_background_opacity_label.setObjectName(
            "cinemaSubtitleBackgroundOpacityLabel"
        )
        self.subtitle_background_opacity_label.setMinimumWidth(38)
        appearance_row.addWidget(self.subtitle_background_opacity_label)
        self.subtitle_appearance_reset_button = QPushButton("Reset style")
        self.subtitle_appearance_reset_button.setObjectName(
            "cinemaSubtitleAppearanceReset"
        )
        self.subtitle_appearance_reset_button.setToolTip(
            "Restore defaults and clear saved external subtitle appearance preferences."
        )
        self.subtitle_appearance_reset_button.setEnabled(False)
        self.subtitle_appearance_reset_button.clicked.connect(
            self._reset_subtitle_appearance
        )
        appearance_row.addWidget(self.subtitle_appearance_reset_button)
        appearance_row.addStretch(1)
        subtitle_settings_layout.addLayout(appearance_row)

        effects_row = QHBoxLayout()
        effects_row.addWidget(QLabel("Text effects"))
        effects_row.addSpacing(8)
        effects_row.addWidget(QLabel("Outline"))
        self.subtitle_outline_width_spin = QSpinBox()
        self.subtitle_outline_width_spin.setObjectName(
            "cinemaSubtitleOutlineWidthSpin"
        )
        self.subtitle_outline_width_spin.setRange(0, 4)
        self.subtitle_outline_width_spin.setSuffix(" px")
        self.subtitle_outline_width_spin.setValue(
            self._subtitle_outline_width_px
        )
        self.subtitle_outline_width_spin.setMaximumWidth(82)
        self.subtitle_outline_width_spin.setToolTip(
            "Set the outline thickness for external SRT subtitle text. Zero disables it."
        )
        self.subtitle_outline_width_spin.setEnabled(False)
        self.subtitle_outline_width_spin.valueChanged.connect(
            self._subtitle_effects_changed
        )
        effects_row.addWidget(self.subtitle_outline_width_spin)
        self.subtitle_outline_color_button = QPushButton()
        self.subtitle_outline_color_button.setObjectName(
            "cinemaSubtitleOutlineColorButton"
        )
        self.subtitle_outline_color_button.setMaximumWidth(125)
        self.subtitle_outline_color_button.setAccessibleName(
            "External subtitle outline colour"
        )
        self.subtitle_outline_color_button.setToolTip(
            "Choose the outline colour for external SRT subtitle text."
        )
        self.subtitle_outline_color_button.setEnabled(False)
        self.subtitle_outline_color_button.clicked.connect(
            self._choose_subtitle_outline_color
        )
        self._update_subtitle_outline_color_button()
        effects_row.addWidget(self.subtitle_outline_color_button)
        effects_row.addSpacing(12)
        effects_row.addWidget(QLabel("Shadow"))
        self.subtitle_shadow_strength_slider = QSlider(
            Qt.Orientation.Horizontal
        )
        self.subtitle_shadow_strength_slider.setObjectName(
            "cinemaSubtitleShadowStrengthSlider"
        )
        self.subtitle_shadow_strength_slider.setRange(0, 100)
        self.subtitle_shadow_strength_slider.setValue(
            self._subtitle_shadow_strength_percent
        )
        self.subtitle_shadow_strength_slider.setMaximumWidth(150)
        self.subtitle_shadow_strength_slider.setToolTip(
            "Set the strength of the soft shadow behind external SRT subtitle text."
        )
        self.subtitle_shadow_strength_slider.setEnabled(False)
        self.subtitle_shadow_strength_slider.valueChanged.connect(
            self._subtitle_effects_changed
        )
        effects_row.addWidget(self.subtitle_shadow_strength_slider)
        self.subtitle_shadow_strength_label = QLabel(
            f"{self._subtitle_shadow_strength_percent}%"
        )
        self.subtitle_shadow_strength_label.setObjectName(
            "cinemaSubtitleShadowStrengthLabel"
        )
        self.subtitle_shadow_strength_label.setMinimumWidth(38)
        effects_row.addWidget(self.subtitle_shadow_strength_label)
        effects_row.addStretch(1)
        subtitle_settings_layout.addLayout(effects_row)
        self.subtitle_settings_panel.hide()
        controls.addWidget(self.subtitle_settings_panel)
        root.addWidget(control_frame)

        self.status_label = QLabel("Loading movie…")
        self.status_label.setObjectName("cinemaPlayerStatus")
        root.addWidget(self.status_label)

        self._position_timer = QTimer(self)
        self._position_timer.setInterval(250)
        self._position_timer.timeout.connect(self._refresh_position_and_subtitles)
        self._position_timer.start()

    def _connect_signals(self) -> None:
        self.controller.position_changed.connect(self._on_position_changed)
        self.controller.duration_changed.connect(self._on_duration_changed)
        self.controller.playback_state_changed.connect(self._on_playback_state_changed)
        self.controller.playback_rate_changed.connect(self._on_playback_rate_changed)
        self.controller.pitch_compensation_changed.connect(
            self._on_pitch_compensation_changed
        )
        self.controller.audio_tracks_changed.connect(self._populate_audio_tracks)
        self.controller.subtitle_tracks_changed.connect(self._populate_subtitle_tracks)
        self.controller.media_loaded.connect(self._on_media_loaded)
        self.controller.error_occurred.connect(self._on_playback_error)
        self.seek_slider.sliderReleased.connect(self._seek_to_slider)

    def _on_media_loaded(self) -> None:
        if not self.controller.player.hasVideo():
            self.status_label.setText("This file loaded, but no video stream was detected.")
        else:
            self.status_label.setText("Playing locally · progress is saved automatically")
        self._populate_audio_tracks(self.controller.audio_tracks)
        self._populate_subtitle_tracks(self.controller.subtitle_tracks)
        self._refresh_pitch_compensation_control()

    def _on_playback_state_changed(self, state: str) -> None:
        self.play_pause_button.setText("Pause" if state == "playing" else "Play")
        if state == "playing":
            self.playback_started.emit()
        else:
            self.playback_stopped.emit()

    def _on_position_changed(self, position_ms: int) -> None:
        self.position_label.setText(_format_time(position_ms))
        self._refresh_external_subtitle(int(position_ms))

    def _on_duration_changed(self, duration_ms: int) -> None:
        self.seek_slider.setRange(0, max(0, int(duration_ms)))
        self.duration_label.setText(_format_time(duration_ms))

    def _refresh_position_and_subtitles(self) -> None:
        position = self.controller.position_ms
        if not self.seek_slider.isSliderDown():
            self.seek_slider.setValue(position)
        self.position_label.setText(_format_time(position))
        self._refresh_external_subtitle(position)

    def _seek_to_slider(self) -> None:
        self.controller.seek(self.seek_slider.value())

    def _on_playback_rate_changed(self, rate: float) -> None:
        index = self.playback_rate_combo.findData(float(rate))
        self.playback_rate_combo.blockSignals(True)
        if index < 0:
            self.playback_rate_combo.addItem(_format_playback_rate(rate), float(rate))
            index = self.playback_rate_combo.count() - 1
        self.playback_rate_combo.setCurrentIndex(index)
        self.playback_rate_combo.blockSignals(False)

    def _playback_rate_selection_changed(self, _index: int) -> None:
        selected_rate = self.playback_rate_combo.currentData()
        if selected_rate is None:
            return
        try:
            self.controller.set_playback_rate(float(selected_rate))
        except ValueError as exc:
            self.status_label.setText(str(exc))
            self._on_playback_rate_changed(self.controller.playback_rate)
            return
        self.status_label.setText(
            f"Playback speed selected: {_format_playback_rate(self.controller.playback_rate)}"
        )

    def _on_pitch_compensation_changed(self, _enabled: bool) -> None:
        self._refresh_pitch_compensation_control()

    def _refresh_pitch_compensation_control(self) -> None:
        availability = self.controller.pitch_compensation_availability()
        availability_type = QMediaPlayer.PitchCompensationAvailability
        always_on = availability == availability_type.AlwaysOn
        configurable = availability == availability_type.Available
        supported = always_on or configurable
        enabled = True if always_on else self.controller.pitch_compensation_enabled()

        self.pitch_compensation_checkbox.blockSignals(True)
        self.pitch_compensation_checkbox.setChecked(enabled)
        self.pitch_compensation_checkbox.setEnabled(configurable)
        if always_on:
            tooltip = "Pitch compensation is always enabled by this multimedia backend."
        elif configurable:
            tooltip = (
                "Keep voices closer to their original pitch when playback speed changes. "
                "This may increase CPU usage."
            )
        else:
            tooltip = (
                "Pitch compensation is not supported by the active multimedia backend."
            )
        self.pitch_compensation_checkbox.setToolTip(tooltip)
        if not supported:
            self.pitch_compensation_checkbox.setChecked(False)
        self.pitch_compensation_checkbox.blockSignals(False)

    def _pitch_compensation_selection_changed(self, enabled: bool) -> None:
        if not self.pitch_compensation_checkbox.isEnabled():
            return
        try:
            self.controller.set_pitch_compensation(bool(enabled))
        except ValueError as exc:
            self.status_label.setText(str(exc))
            self._refresh_pitch_compensation_control()
            return
        state = "enabled" if enabled else "disabled"
        self.status_label.setText(f"Pitch compensation {state}.")

    def _populate_audio_tracks(self, tracks: object) -> None:
        available_tracks = list(tracks or [])
        current = self.audio_combo.currentData()
        active = self.controller.active_audio_track
        self.audio_combo.blockSignals(True)
        self.audio_combo.clear()
        self.audio_combo.setEnabled(bool(available_tracks))
        if not available_tracks:
            self.audio_combo.addItem("No audio tracks available", None)
        else:
            for index, track in enumerate(available_tracks):
                self.audio_combo.addItem(_audio_track_label(index, track), index)
            if isinstance(current, int) and 0 <= current < len(available_tracks):
                selected = current
            elif 0 <= active < len(available_tracks):
                selected = active
            else:
                selected = 0
            self.audio_combo.setCurrentIndex(selected)
        self.audio_combo.blockSignals(False)

    def _audio_selection_changed(self, _index: int) -> None:
        track_index = self.audio_combo.currentData()
        if track_index is None:
            return
        try:
            self.controller.set_embedded_audio_track(int(track_index))
            self.status_label.setText(
                f"Using audio track: {self.audio_combo.currentText()}"
            )
        except ValueError as exc:
            self.status_label.setText(str(exc))

    def _populate_subtitle_tracks(self, tracks: object) -> None:
        current = self.subtitle_combo.currentData()
        self.subtitle_combo.blockSignals(True)
        self.subtitle_combo.clear()
        self.subtitle_combo.addItem("Subtitles off", ("off", -1))
        for index, _track in enumerate(list(tracks or [])):
            self.subtitle_combo.addItem(f"Embedded subtitle {index + 1}", ("embedded", index))
        external_paths = list(self._matching_subtitle_paths())
        external_paths.extend(path for path in self._extra_subtitle_paths if path not in external_paths)
        for path in external_paths:
            self.subtitle_combo.addItem(path.name, ("external", str(path)))
        # Retain a selected option after tracks refresh if it still exists.
        if current is not None:
            found = self.subtitle_combo.findData(current)
            if found >= 0:
                self.subtitle_combo.setCurrentIndex(found)
        self.subtitle_combo.blockSignals(False)

    def _subtitle_selection_changed(self, _index: int) -> None:
        data = self.subtitle_combo.currentData()
        if not data:
            return
        kind, value = data
        if kind == "embedded":
            self._subtitle_cues = ()
            self._subtitle_path = None
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()
            self._set_external_subtitle_controls_enabled(False)
            try:
                self.controller.set_embedded_subtitle(int(value))
                self.status_label.setText("Using embedded subtitles")
            except ValueError as exc:
                self.status_label.setText(str(exc))
        elif kind == "external":
            self.controller.set_embedded_subtitle(-1)
            self._load_external_subtitle(Path(str(value)))
        else:
            self.controller.set_embedded_subtitle(-1)
            self._subtitle_cues = ()
            self._subtitle_path = None
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()
            self._set_external_subtitle_controls_enabled(False)

    def _load_matching_sidecar_subtitles(self) -> None:
        paths = self._matching_subtitle_paths()
        if paths:
            self._populate_subtitle_tracks(self.controller.subtitle_tracks)

    def _matching_subtitle_paths(self) -> list[Path]:
        movie_path = Path(self.movie.path)
        candidates = [movie_path.with_suffix(".srt")]
        candidates.extend(sorted(movie_path.parent.glob(f"{movie_path.stem}.*.srt")))
        result: list[Path] = []
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved.is_file() and resolved not in result:
                    result.append(resolved)
            except OSError:
                continue
        return result

    def _choose_subtitle_file(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select an SRT subtitle file", str(Path(self.movie.path).parent),
            "SubRip subtitles (*.srt)",
        )
        if selected:
            self._load_external_subtitle(Path(selected))
            self._populate_subtitle_tracks(self.controller.subtitle_tracks)
            data = ("external", str(Path(selected).resolve()))
            index = self.subtitle_combo.findData(data)
            if index >= 0:
                self.subtitle_combo.setCurrentIndex(index)

    def _load_external_subtitle(self, path: Path) -> None:
        try:
            resolved_path = path.resolve()
            cues = parse_srt(resolved_path)
            if resolved_path != self._subtitle_path:
                self._subtitle_offset_ms = 0
                self.subtitle_offset_spin.blockSignals(True)
                self.subtitle_offset_spin.setValue(0.0)
                self.subtitle_offset_spin.blockSignals(False)
            self._subtitle_cues = cues
            self._subtitle_path = resolved_path
            if self._subtitle_path not in self._extra_subtitle_paths:
                self._extra_subtitle_paths.append(self._subtitle_path)
            self._set_external_subtitle_controls_enabled(bool(cues))
            self.status_label.setText(f"External subtitles · {path.name}")
            self._refresh_external_subtitle(self.controller.position_ms)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not load subtitles", str(exc))

    def _set_external_subtitle_controls_enabled(self, enabled: bool) -> None:
        self.subtitle_offset_spin.setEnabled(enabled)
        self.subtitle_sync_reset_button.setEnabled(
            enabled and self._subtitle_offset_ms != 0
        )
        self.subtitle_font_size_spin.setEnabled(enabled)
        self.subtitle_background_opacity_slider.setEnabled(enabled)
        self.subtitle_position_combo.setEnabled(enabled)
        self.subtitle_text_color_button.setEnabled(enabled)
        self.subtitle_background_color_button.setEnabled(enabled)
        self.subtitle_outline_width_spin.setEnabled(enabled)
        self.subtitle_outline_color_button.setEnabled(enabled)
        self.subtitle_shadow_strength_slider.setEnabled(enabled)
        self.subtitle_appearance_reset_button.setEnabled(
            enabled and self._subtitle_appearance_is_custom()
        )

    def _subtitle_appearance_is_custom(self) -> bool:
        return (
            self._subtitle_font_size_px != _DEFAULT_SUBTITLE_FONT_SIZE_PX
            or self._subtitle_background_opacity_percent
            != _DEFAULT_SUBTITLE_BACKGROUND_OPACITY_PERCENT
            or self._subtitle_overlay_position != _DEFAULT_SUBTITLE_POSITION
            or self._subtitle_text_color != _DEFAULT_SUBTITLE_TEXT_COLOR
            or self._subtitle_background_color
            != _DEFAULT_SUBTITLE_BACKGROUND_COLOR
            or self._subtitle_outline_width_px != _DEFAULT_SUBTITLE_OUTLINE_WIDTH_PX
            or self._subtitle_outline_color != _DEFAULT_SUBTITLE_OUTLINE_COLOR
            or self._subtitle_shadow_strength_percent
            != _DEFAULT_SUBTITLE_SHADOW_STRENGTH_PERCENT
        )

    def _update_subtitle_text_color_button(self) -> None:
        self.subtitle_text_color_button.setText(
            f"Text: {self._subtitle_text_color}"
        )
        self.subtitle_text_color_button.setToolTip(
            f"Choose the text colour for external SRT subtitles ({self._subtitle_text_color})."
        )

    def _update_subtitle_background_color_button(self) -> None:
        self.subtitle_background_color_button.setText(
            f"Colour: {self._subtitle_background_color}"
        )
        self.subtitle_background_color_button.setToolTip(
            "Choose the background colour for external SRT subtitles "
            f"({self._subtitle_background_color}). Opacity is controlled separately."
        )

    def _update_subtitle_outline_color_button(self) -> None:
        self.subtitle_outline_color_button.setText(
            f"Outline: {self._subtitle_outline_color}"
        )
        self.subtitle_outline_color_button.setToolTip(
            "Choose the outline colour for external SRT subtitle text "
            f"({self._subtitle_outline_color})."
        )

    def _choose_subtitle_outline_color(self) -> None:
        if not self._subtitle_cues:
            return
        selected_color = QColorDialog.getColor(
            QColor(self._subtitle_outline_color),
            self,
            "Choose subtitle outline colour",
        )
        if not selected_color.isValid():
            return
        self._subtitle_outline_color = selected_color.name().upper()
        self._update_subtitle_outline_color_button()
        self._subtitle_appearance_changed()

    def _choose_subtitle_background_color(self) -> None:
        if not self._subtitle_cues:
            return
        selected_color = QColorDialog.getColor(
            QColor(self._subtitle_background_color),
            self,
            "Choose subtitle background colour",
        )
        if not selected_color.isValid():
            return
        self._subtitle_background_color = selected_color.name().upper()
        self._update_subtitle_background_color_button()
        self._subtitle_appearance_changed()

    def _choose_subtitle_text_color(self) -> None:
        if not self._subtitle_cues:
            return
        selected_color = QColorDialog.getColor(
            QColor(self._subtitle_text_color),
            self,
            "Choose subtitle text colour",
        )
        if not selected_color.isValid():
            return
        self._subtitle_text_color = selected_color.name().upper()
        self._update_subtitle_text_color_button()
        self._subtitle_appearance_changed()

    def _persist_subtitle_appearance_preferences(self) -> None:
        """Save the current external subtitle style for future player sessions."""
        try:
            self._subtitle_appearance_preferences_service.save(
                CinemaSubtitleAppearancePreferences(
                    font_size_px=self._subtitle_font_size_px,
                    background_opacity_percent=(
                        self._subtitle_background_opacity_percent
                    ),
                    position=self._subtitle_overlay_position,
                    text_color=self._subtitle_text_color,
                    background_color=self._subtitle_background_color,
                    outline_width_px=self._subtitle_outline_width_px,
                    outline_color=self._subtitle_outline_color,
                    shadow_strength_percent=(
                        self._subtitle_shadow_strength_percent
                    ),
                )
            )
        except Exception:
            logger.exception(
                "Unable to save external subtitle appearance preferences"
            )

    def _subtitle_effects_changed(self, _value: int = 0) -> None:
        self._subtitle_outline_width_px = int(
            self.subtitle_outline_width_spin.value()
        )
        self._subtitle_shadow_strength_percent = int(
            self.subtitle_shadow_strength_slider.value()
        )
        self.subtitle_shadow_strength_label.setText(
            f"{self._subtitle_shadow_strength_percent}%"
        )
        self.subtitle_appearance_reset_button.setEnabled(
            bool(self._subtitle_cues) and self._subtitle_appearance_is_custom()
        )
        self._refresh_external_subtitle(self.controller.position_ms)
        self._persist_subtitle_appearance_preferences()

    def _subtitle_position_changed(self, _index: int) -> None:
        position = self.subtitle_position_combo.currentData()
        if position not in {"bottom", "middle", "top"}:
            return
        self._subtitle_overlay_position = str(position)
        self._apply_subtitle_overlay_position()
        self._subtitle_appearance_changed()

    def _apply_subtitle_overlay_position(self) -> None:
        vertical_alignment = {
            "bottom": Qt.AlignmentFlag.AlignBottom,
            "middle": Qt.AlignmentFlag.AlignVCenter,
            "top": Qt.AlignmentFlag.AlignTop,
        }.get(self._subtitle_overlay_position, Qt.AlignmentFlag.AlignBottom)
        self.subtitle_overlay.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | vertical_alignment
        )

    def _subtitle_appearance_changed(
        self, _value: int = 0, *, persist: bool = True
    ) -> None:
        self._subtitle_font_size_px = int(self.subtitle_font_size_spin.value())
        self._subtitle_background_opacity_percent = int(
            self.subtitle_background_opacity_slider.value()
        )
        self.subtitle_background_opacity_label.setText(
            f"{self._subtitle_background_opacity_percent}%"
        )
        self.subtitle_appearance_reset_button.setEnabled(
            bool(self._subtitle_cues) and self._subtitle_appearance_is_custom()
        )
        self._refresh_external_subtitle(self.controller.position_ms)
        if persist:
            self._persist_subtitle_appearance_preferences()

    def _reset_subtitle_appearance(self) -> None:
        self.subtitle_position_combo.blockSignals(True)
        self.subtitle_font_size_spin.blockSignals(True)
        self.subtitle_background_opacity_slider.blockSignals(True)
        self.subtitle_outline_width_spin.blockSignals(True)
        self.subtitle_shadow_strength_slider.blockSignals(True)
        self.subtitle_position_combo.setCurrentIndex(
            self.subtitle_position_combo.findData(_DEFAULT_SUBTITLE_POSITION)
        )
        self.subtitle_font_size_spin.setValue(_DEFAULT_SUBTITLE_FONT_SIZE_PX)
        self.subtitle_background_opacity_slider.setValue(
            _DEFAULT_SUBTITLE_BACKGROUND_OPACITY_PERCENT
        )
        self.subtitle_outline_width_spin.setValue(
            _DEFAULT_SUBTITLE_OUTLINE_WIDTH_PX
        )
        self.subtitle_shadow_strength_slider.setValue(
            _DEFAULT_SUBTITLE_SHADOW_STRENGTH_PERCENT
        )
        self.subtitle_position_combo.blockSignals(False)
        self.subtitle_font_size_spin.blockSignals(False)
        self.subtitle_background_opacity_slider.blockSignals(False)
        self.subtitle_outline_width_spin.blockSignals(False)
        self.subtitle_shadow_strength_slider.blockSignals(False)
        self._subtitle_overlay_position = _DEFAULT_SUBTITLE_POSITION
        self._subtitle_text_color = _DEFAULT_SUBTITLE_TEXT_COLOR
        self._update_subtitle_text_color_button()
        self._subtitle_background_color = _DEFAULT_SUBTITLE_BACKGROUND_COLOR
        self._update_subtitle_background_color_button()
        self._subtitle_outline_width_px = _DEFAULT_SUBTITLE_OUTLINE_WIDTH_PX
        self._subtitle_outline_color = _DEFAULT_SUBTITLE_OUTLINE_COLOR
        self._update_subtitle_outline_color_button()
        self._subtitle_shadow_strength_percent = (
            _DEFAULT_SUBTITLE_SHADOW_STRENGTH_PERCENT
        )
        self.subtitle_shadow_strength_label.setText(
            f"{_DEFAULT_SUBTITLE_SHADOW_STRENGTH_PERCENT}%"
        )
        self._apply_subtitle_overlay_position()
        self._subtitle_appearance_changed(persist=False)
        try:
            self._subtitle_appearance_preferences_service.reset_to_defaults()
        except Exception:
            logger.exception(
                "Unable to reset external subtitle appearance preferences"
            )

    def _subtitle_offset_changed(self, seconds: float) -> None:
        self._subtitle_offset_ms = int(round(float(seconds) * 1000))
        if self._subtitle_offset_ms > 0:
            self.status_label.setText(
                f"Subtitle delay: {self._subtitle_offset_ms / 1000:.2f} s"
            )
        elif self._subtitle_offset_ms < 0:
            self.status_label.setText(
                f"Subtitle advance: {abs(self._subtitle_offset_ms) / 1000:.2f} s"
            )
        else:
            self.status_label.setText("Subtitle synchronization reset.")
        self.subtitle_sync_reset_button.setEnabled(
            bool(self._subtitle_cues) and self._subtitle_offset_ms != 0
        )
        self._refresh_external_subtitle(self.controller.position_ms)

    def _reset_subtitle_sync(self) -> None:
        if self.subtitle_offset_spin.value() == 0.0:
            self._subtitle_offset_changed(0.0)
        else:
            self.subtitle_offset_spin.setValue(0.0)

    def _refresh_external_subtitle(self, position_ms: int) -> None:
        if not self._subtitle_cues:
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()
            return
        cue = active_subtitle_text(
            self._subtitle_cues,
            position_ms,
            offset_ms=self._subtitle_offset_ms,
        )
        if cue:
            background_alpha = round(
                self._subtitle_background_opacity_percent * 255 / 100
            )
            background_color = QColor(self._subtitle_background_color)
            background_rgb = (
                f"{background_color.red()}"
                f",{background_color.green()}"
                f",{background_color.blue()}"
            )
            main_html = (
                '<div align="center"><span style="'
                f"background-color:rgba({background_rgb},{background_alpha});"
                f"color:{self._subtitle_text_color}; "
                f"font-size:{self._subtitle_font_size_px}px; "
                'padding:7px 11px;">' + cue + "</span></div>"
            )
            text_html = (
                '<div align="center"><span style="'
                f"color:{self._subtitle_text_color}; "
                f"font-size:{self._subtitle_font_size_px}px; "
                'padding:7px 11px;">' + cue + "</span></div>"
            )
            shadow_html = (
                '<div align="center"><span style="'
                f"color:#000000; font-size:{self._subtitle_font_size_px}px; "
                'padding:7px 11px;">' + cue + "</span></div>"
            )
            self.subtitle_overlay.set_subtitle_content(
                main_html,
                text_html,
                shadow_html,
                outline_width_px=self._subtitle_outline_width_px,
                outline_color=self._subtitle_outline_color,
                shadow_strength_percent=self._subtitle_shadow_strength_percent,
            )
            self.subtitle_overlay.show()
            self.subtitle_overlay.raise_()
        else:
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()

    def _on_playback_error(self, message: str) -> None:
        self.status_label.setText(f"Playback error: {message}")
        logger.error("Unable to play movie %s: %s", self.movie.path, message)

    def _quality_selection_changed(self) -> None:
        quality = str(self.quality_combo.currentData() or "auto")
        self.quality_changed.emit(quality)
        video_tracks = list(self.controller.player.videoTracks())
        if len(video_tracks) > 1 and quality != "auto":
            target_height = int(quality.rstrip("p")) if quality.endswith("p") else 0
            for idx, track in enumerate(video_tracks):
                res = track.value(QMediaMetaData.Key.Resolution)
                if res is not None and getattr(res, "height", lambda: 0)() == target_height:
                    self.controller.player.setActiveVideoTrack(idx)
                    self.status_label.setText(f"Switched video stream to {quality}.")
                    return
        self.status_label.setText(f"Quality preference set to {quality.upper()}.")

    def _aspect_mode_changed(self) -> None:
        mode = self.aspect_mode_combo.currentData()
        if mode is not None:
            self.video_widget.setAspectRatioMode(mode)

    def _toggle_subtitle_settings_panel(self, visible: bool) -> None:
        if self.isFullScreen():
            self.subtitle_settings_panel.hide()
            return
        self.subtitle_settings_panel.setVisible(bool(visible))

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self._root_layout.setContentsMargins(14, 14, 14, 14)
            self.header_widget.show()
            self.status_label.show()
            self.subtitle_settings_button.setEnabled(True)
            self.subtitle_settings_panel.setVisible(self.subtitle_settings_button.isChecked())
            self.fullscreen_button.setText("Full screen")
        else:
            self.subtitle_settings_panel.hide()
            self.subtitle_settings_button.setChecked(False)
            self.subtitle_settings_button.setEnabled(False)
            self.header_widget.hide()
            self.status_label.hide()
            self._root_layout.setContentsMargins(0, 0, 0, 0)
            self.showFullScreen()
            self.fullscreen_button.setText("Exit full screen")

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        if event.key() == Qt.Key.Key_F:
            self._toggle_fullscreen()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self._toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        self._position_timer.stop()
        self.watch_tracker.shutdown()
        self.controller.shutdown()
        super().closeEvent(event)


def _audio_track_label(index: int, track: object) -> str:
    """Build a readable label from optional Qt audio-track metadata."""

    details: list[str] = []
    try:
        language = str(track.stringValue(QMediaMetaData.Key.Language)).strip()
    except (AttributeError, RuntimeError, TypeError):
        language = ""
    if language and language.casefold() not in {"unknown", "und", "none"}:
        details.append(language)

    try:
        codec_value = track.value(QMediaMetaData.Key.AudioCodec)
    except (AttributeError, RuntimeError, TypeError):
        codec_value = None
    if codec_value is not None:
        codec_name = getattr(codec_value, "name", None) or str(codec_value).rsplit(".", 1)[-1]
        codec_name = str(codec_name).replace("_", " ").strip()
        if codec_name and codec_name.casefold() not in {"unknown", "none", "0"}:
            details.append(codec_name.upper())

    try:
        bitrate_value = track.value(QMediaMetaData.Key.AudioBitRate)
        bitrate = int(bitrate_value) if bitrate_value is not None else 0
    except (AttributeError, RuntimeError, TypeError, ValueError, OverflowError):
        bitrate = 0
    if bitrate > 0:
        details.append(f"{bitrate // 1000} kbps")

    if not details:
        return f"Audio track {index + 1}"
    return f"Audio {index + 1} · " + " · ".join(details)


def _format_playback_rate(rate: float) -> str:
    value = f"{float(rate):.2f}".rstrip("0").rstrip(".")
    return f"{value}×"


def _format_time(milliseconds: int) -> str:
    seconds = max(0, int(milliseconds) // 1000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
