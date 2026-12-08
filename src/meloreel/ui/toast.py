"""Compact transient status notification used by the application shell."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFrame, QLabel, QHBoxLayout


class ToastNotification(QFrame):
    """A self-hiding, accessible message surface owned by the main window."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statusToast")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMaximumWidth(460)
        self.setMinimumWidth(220)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 11, 16, 11)
        layout.setSpacing(8)

        self.message_label = QLabel(self)
        self.message_label.setObjectName("statusToastMessage")
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label, 1)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, message: str, timeout_ms: int = 3600) -> None:
        """Display a message and automatically dismiss it after a short interval."""
        self._hide_timer.stop()
        self.message_label.setText(str(message))
        self.adjustSize()
        self.show()
        self.raise_()
        self._hide_timer.start(max(900, int(timeout_ms)))
