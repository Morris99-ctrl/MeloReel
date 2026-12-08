"""Locally hosted HTML navigation shell for the desktop application."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot, Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget


logger = logging.getLogger("meloreel.ui.web_shell")

NAVIGATION_PAGES = ("Home", "Music", "Studio", "Cinema", "Analytics", "Settings")
class HtmlNavigationBridge(QObject):
    """Expose only the small set of navigation actions needed by the web shell."""

    navigation_requested = Signal(str)
    toggle_requested = Signal()
    command_palette_requested = Signal()

    @Slot(str)
    def navigate(self, page_name: str) -> None:
        """Request one known application page; ignore all unrecognised values."""

        if page_name not in NAVIGATION_PAGES:
            logger.warning("Ignored unsupported HTML navigation request: %r", page_name)
            return
        self.navigation_requested.emit(page_name)

    @Slot()
    def toggleSidebar(self) -> None:  # noqa: N802 - Qt WebChannel JavaScript API
        self.toggle_requested.emit()

    @Slot()
    def openCommandPalette(self) -> None:  # noqa: N802 - Qt WebChannel JavaScript API
        self.command_palette_requested.emit()


class HtmlNavigationPanel(QWebEngineView):
    """A local HTML navigation panel backed by the existing Python main window."""

    navigation_requested = Signal(str)
    toggle_requested = Signal()
    command_palette_requested = Signal()
    load_completed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("htmlNavigationPanel")
        self.setMinimumWidth(68)
        self.setFixedWidth(220)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setStyleSheet("background: #0C0F14; border: none;")

        self.active_page = "Home"
        self.collapsed = False
        self.is_loaded = False
        self.html_path = Path(__file__).resolve().parent / "web" / "shell.html"

        self.bridge = HtmlNavigationBridge(self)
        self.bridge.navigation_requested.connect(self.navigation_requested)
        self.bridge.toggle_requested.connect(self.toggle_requested)
        self.bridge.command_palette_requested.connect(
            self.command_palette_requested
        )

        self.web_channel = QWebChannel(self.page())
        self.web_channel.registerObject("meloreelBridge", self.bridge)
        self.page().setWebChannel(self.web_channel)
        self.page().setBackgroundColor(QColor("#0C0F14"))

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
                f"The bundled MeloReel HTML shell is missing: {self.html_path}"
            )
        self.setUrl(QUrl.fromLocalFile(str(self.html_path)))

    def _on_load_finished(self, succeeded: bool) -> None:
        self.is_loaded = bool(succeeded)
        if not succeeded:
            logger.error("The local MeloReel HTML navigation shell failed to load.")
        self._sync_state()
        self.load_completed.emit(bool(succeeded))

    def set_active_page(self, page_name: str) -> None:
        """Update the selected navigation item and its workspace accent."""

        if page_name not in NAVIGATION_PAGES:
            raise ValueError(f"Unsupported MeloReel page: {page_name!r}")
        self.active_page = page_name
        self._run_shell_function("setActivePage", page_name)

    def set_collapsed(self, collapsed: bool) -> None:
        """Set the navigation density and keep the QWidget width in sync."""

        self.collapsed = bool(collapsed)
        self.setFixedWidth(68 if self.collapsed else 220)
        self._run_shell_function("setCollapsed", self.collapsed)

    def request_navigation(self, page_name: str) -> None:
        """Dispatch navigation through the same validated bridge used by JavaScript."""

        self.bridge.navigate(page_name)

    def _sync_state(self) -> None:
        self._run_shell_function("setActivePage", self.active_page)
        self._run_shell_function("setCollapsed", self.collapsed)

    def _run_shell_function(self, function_name: str, value: object) -> None:
        if not self.is_loaded:
            return
        if function_name == "setActivePage" and isinstance(value, str):
            argument = json.dumps(value)
        elif function_name == "setCollapsed" and isinstance(value, bool):
            argument = "true" if value else "false"
        else:
            return
        self.page().runJavaScript(
            f"window.meloreelShell && "
            f"window.meloreelShell.{function_name}({argument});"
        )
