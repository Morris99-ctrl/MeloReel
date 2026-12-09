"""Shared pytest configuration."""

from __future__ import annotations

import os
from collections.abc import Generator

import pytest

# Allows Qt widget tests to run on headless CI agents and Linux containers.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

from PySide6.QtCore import QCoreApplication, QEvent, Qt

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


@pytest.fixture(autouse=True)
def _flush_deferred_qt_deletions(
    request: pytest.FixtureRequest,
) -> Generator[None, None, None]:
    """Drain deferred QObject deletions after pytest-qt closes tracked widgets.

    The pytest Qt application is exercised through qtbot event loops rather than
    QApplication.exec(). Closing a WA_DeleteOnClose window schedules deletion,
    so flush those events after qtbot teardown and before the shared WebEngine
    profile is released at interpreter shutdown.
    """

    yield
    if "qtbot" not in request.fixturenames:
        return
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
