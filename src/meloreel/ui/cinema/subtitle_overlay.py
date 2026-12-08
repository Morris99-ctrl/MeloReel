"""Custom rich-text label for external Cinema subtitle effects."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QLabel, QWidget


class SubtitleOverlayLabel(QLabel):
    """Render external subtitles with glyph outlines and text-only shadows."""

    _SHADOW_OFFSETS = (
        (-2.0, 0.0),
        (-1.0, -1.0),
        (0.0, -2.0),
        (1.0, -1.0),
        (2.0, 0.0),
        (1.0, 1.0),
        (0.0, 2.0),
        (-1.0, 1.0),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._subtitle_html = ""
        self._outline_width_px = 0
        self._outline_color = QColor("#000000")
        self._shadow_strength_percent = 0
        self._background_document = QTextDocument(self)
        self._text_document = QTextDocument(self)
        self._shadow_document = QTextDocument(self)
        for document in (
            self._background_document,
            self._text_document,
            self._shadow_document,
        ):
            document.setDocumentMargin(0)
            document.setDefaultFont(self.font())

    def set_subtitle_content(
        self,
        main_html: str,
        text_html: str,
        shadow_html: str,
        *,
        outline_width_px: int,
        outline_color: str,
        shadow_strength_percent: int,
    ) -> None:
        """Set background, foreground and shadow documents for one subtitle cue."""
        self._subtitle_html = main_html
        QLabel.setText(self, main_html)
        self._background_document.setHtml(main_html)
        self._text_document.setHtml(text_html)
        self._shadow_document.setHtml(shadow_html)
        self._outline_width_px = max(0, min(4, int(outline_width_px)))
        self._outline_color = QColor(outline_color)
        self._shadow_strength_percent = max(
            0, min(100, int(shadow_strength_percent))
        )
        self._apply_outline()
        self.update()

    def _apply_outline(self) -> None:
        cursor = QTextCursor(self._text_document)
        cursor.select(QTextCursor.SelectionType.Document)
        char_format = QTextCharFormat()
        if self._outline_width_px > 0:
            pen = QPen(self._outline_color)
            pen.setWidthF(float(self._outline_width_px))
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        else:
            pen = QPen(Qt.PenStyle.NoPen)
        char_format.setTextOutline(pen)
        cursor.mergeCharFormat(char_format)

    def clear(self) -> None:
        """Clear all rich-text documents along with QLabel's visible text."""
        self._subtitle_html = ""
        self._background_document.clear()
        self._text_document.clear()
        self._shadow_document.clear()
        QLabel.clear(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        if not self._subtitle_html:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        contents = QRectF(self.contentsRect())
        if contents.width() <= 0 or contents.height() <= 0:
            painter.end()
            return

        document_width = max(1.0, contents.width())
        for document in (
            self._background_document,
            self._text_document,
            self._shadow_document,
        ):
            document.setTextWidth(document_width)
        document_height = self._background_document.size().height()

        alignment = self.alignment()
        if alignment & Qt.AlignmentFlag.AlignBottom:
            top = contents.bottom() + 1.0 - document_height
        elif alignment & Qt.AlignmentFlag.AlignVCenter:
            top = contents.top() + (contents.height() - document_height) / 2.0
        else:
            top = contents.top()

        painter.save()
        painter.translate(contents.left(), top)
        self._background_document.drawContents(
            painter,
            QRectF(0.0, 0.0, document_width, document_height),
        )
        painter.restore()

        if self._shadow_strength_percent > 0:
            painter.save()
            painter.setOpacity(
                0.68 * self._shadow_strength_percent / 100.0
                / len(self._SHADOW_OFFSETS)
            )
            for x_offset, y_offset in self._SHADOW_OFFSETS:
                painter.save()
                painter.translate(
                    contents.left() + x_offset,
                    top + y_offset,
                )
                self._shadow_document.drawContents(
                    painter,
                    QRectF(0.0, 0.0, document_width, document_height),
                )
                painter.restore()
            painter.restore()

        painter.save()
        painter.translate(contents.left(), top)
        self._text_document.drawContents(
            painter,
            QRectF(0.0, 0.0, document_width, document_height),
        )
        painter.restore()
        painter.end()
