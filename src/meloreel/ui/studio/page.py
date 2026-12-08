"""Local Web Audio music studio hosted inside the MeloReel shell."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget


logger = logging.getLogger("meloreel.ui.studio.page")

_STUDIO_NAVIGATION_PAGES = frozenset(
    {"Home", "Music", "Studio", "Cinema", "Analytics", "Settings"}
)


class MusicStudioBridge(QObject):
    """Expose a deliberately small set of Studio actions to local JavaScript."""

    navigate_requested = Signal(str)
    playback_started = Signal()
    playback_stopped = Signal()

    @Slot(str)
    def navigate(self, page_name: str) -> None:
        """Navigate only to known MeloReel workspaces."""

        if page_name not in _STUDIO_NAVIGATION_PAGES:
            logger.warning("Ignored unsupported Studio navigation request: %r", page_name)
            return
        self.navigate_requested.emit(page_name)

    @Slot()
    def playbackStarted(self) -> None:  # noqa: N802 - Qt WebChannel API
        self.playback_started.emit()

    @Slot()
    def playbackStopped(self) -> None:  # noqa: N802 - Qt WebChannel API
        self.playback_stopped.emit()


class MusicStudioPage(QWebEngineView):
    """Self-contained Web Audio console for built-in synths and local audio files.

    Studio playback is intentionally separate from the Music library queue. The
    main window arbitrates audio ownership so only one MeloReel player is active
    at a time. Local files are selected by the user in the browser file picker and
    are played from an object URL; they are never copied or modified.
    """

    navigate_requested = Signal(str)
    playback_started = Signal()
    playback_stopped = Signal()
    load_completed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("musicStudioPage")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("background: #090A0C; border: none;")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.is_loaded = False
        self.html_path = Path(__file__).resolve().parent.parent / "web" / "studio.html"

        self.bridge = MusicStudioBridge(self)
        self.bridge.navigate_requested.connect(self.navigate_requested)
        self.bridge.playback_started.connect(self.playback_started)
        self.bridge.playback_stopped.connect(self.playback_stopped)

        self.web_channel = QWebChannel(self.page())
        self.web_channel.registerObject("meloreelStudioBridge", self.bridge)
        self.page().setWebChannel(self.web_channel)
        self.page().setBackgroundColor(QColor("#090A0C"))

        settings = self.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            False,
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
            False,
        )

        self.loadFinished.connect(self._on_load_finished)
        if not self.html_path.is_file():
            raise FileNotFoundError(
                f"The bundled MeloReel Studio page is missing: {self.html_path}"
            )
        self.setUrl(QUrl.fromLocalFile(str(self.html_path)))

    def _on_load_finished(self, succeeded: bool) -> None:
        self.is_loaded = bool(succeeded)
        if not succeeded:
            logger.error("The local MeloReel Studio page failed to load.")
        self.load_completed.emit(bool(succeeded))

    def pause(self) -> None:
        """Pause Studio audio without resetting the selected source or playhead."""

        if self.is_loaded:
            self.page().runJavaScript(
                "window.meloreelStudio && window.meloreelStudio.pause();"
            )

    def shutdown(self) -> None:
        """Stop audio and release browser audio resources before application exit."""

        if self.is_loaded:
            self.page().runJavaScript(
                "window.meloreelStudio && window.meloreelStudio.shutdown();"
            )
