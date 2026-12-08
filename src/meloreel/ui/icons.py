"""Bundled monochrome SVG icons for MeloReel's desktop interface."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


_ICON_MARKUP: Final[dict[str, str]] = {
    "home": '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "cinema": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
    "analytics": '<path d="M4 19V5m0 14h17"/><rect x="7" y="11" width="3" height="5" rx=".5"/><rect x="13" y="7" width="3" height="9" rx=".5"/><rect x="19" y="3" width="2" height="13" rx=".5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.2 2.1-2.1 2.1-2.2-1.2-.1.1-2.4 1v2.5h-3v-2.5l-2.4-1-.1-.1-2.2 1.2-2.1-2.1L5.3 15l.1-.1-.9-2.4H2v-3h2.5l.9-2.4-.1-.1-1.2-2.1 2.1-2.1 2.2 1.2.1-.1 2.4-1V2h3v2.5l2.4 1 .1.1 2.2-1.2 2.1 2.1-1.2 2.1-.1.1.9 2.4H22v3h-2.5z"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5"/>',
    "folder-plus": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v2"/><path d="M3 9h18l-2 10H5z"/><path d="M12 12v5m-2.5-2.5h5"/>',
    "scan": '<path d="M4 8V5a1 1 0 0 1 1-1h3m8 0h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3m-8 0H5a1 1 0 0 1-1-1v-3"/><path d="M7 12h10"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "play": '<path d="m7 4 13 8-13 8z"/>',
    "pause": '<path d="M8 5v14M16 5v14"/>',
    "previous": '<path d="M6 5v14M19 5l-10 7 10 7z"/>',
    "next": '<path d="M18 5v14M5 5l10 7-10 7z"/>',
    "shuffle": '<path d="m18 14 3 3-3 3m0-16 3 3-3 3M3 7h2c5 0 9 10 14 10h2M3 17h2c2.1 0 4-2.2 6-4.6M14 7c1.7-1.2 3.3-2 5-2h2"/>',
    "repeat": '<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3"/>',
    "queue": '<path d="M4 6h16M4 11h16M4 16h10"/><path d="m17 15 4 3-4 3z"/>',
    "volume": '<path d="M4 10v4h4l5 4V6l-5 4z"/><path d="M17 9a5 5 0 0 1 0 6m2-9a9 9 0 0 1 0 12"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
}


def available_icon_names() -> tuple[str, ...]:
    """Return the stable names of locally bundled icons."""

    return tuple(_ICON_MARKUP)


def svg_icon(name: str, color: str | QColor = "#E8EDF3", size: int = 24) -> QIcon:
    """Render one bundled SVG icon into a crisp, tintable Qt icon."""

    if name not in _ICON_MARKUP:
        raise ValueError(f"Unknown MeloReel icon: {name}")
    if size < 12 or size > 128:
        raise ValueError("Icon size must be between 12 and 128 pixels.")

    tint = QColor(color)
    if not tint.isValid():
        raise ValueError(f"Invalid icon colour: {color!r}")

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{tint.name()}" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        f"{_ICON_MARKUP[name]}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        raise RuntimeError(f"The bundled {name!r} icon SVG is invalid.")

    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)
