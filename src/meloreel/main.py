"""Application startup sequence."""

from __future__ import annotations

import logging
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication

from meloreel import __version__
from meloreel.core.config import APP_NAME, get_data_directory, get_database_path
from meloreel.core.logging_config import configure_logging
from meloreel.database.connection import Database
from meloreel.ui.main_window import MainWindow
from meloreel.ui.theme import install_application_theme


def _run_self_check() -> int:
    """Verify that the application can initialize a fresh local database.

    The check always uses a temporary directory. It never opens, migrates or
    modifies the user's normal MeloReel database.
    """

    with tempfile.TemporaryDirectory(prefix="meloreel-self-check-") as directory:
        database = Database.from_path(Path(directory) / "meloreel.db")
        try:
            database.initialize()
        finally:
            database.close()

    if sys.stdout is not None:
        print(f"MeloReel {__version__} self-check passed.")
    return 0


def run(argv: Sequence[str] | None = None) -> int:
    """Start MeloReel and return the Qt event-loop exit code."""

    arguments = list(argv) if argv is not None else list(sys.argv)
    options = arguments[1:]

    if "--version" in options or "-V" in options:
        if sys.stdout is not None:
            print(f"MeloReel {__version__}")
        return 0

    if "--self-check" in options:
        return _run_self_check()

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(arguments)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("MeloReel")
    install_application_theme(app)

    data_directory = get_data_directory()
    logger = configure_logging(data_directory)
    database_path = get_database_path()
    database = Database.from_path(database_path)

    try:
        database.initialize()
        logger.info("Starting %s %s", APP_NAME, __version__)
        logger.info("Application data directory: %s", data_directory)
        logger.info("SQLite database ready: %s", database_path)

        window = MainWindow(database_path, database, data_directory / "artwork")
        window.show()
        exit_code = app.exec()
        logger.info("MeloReel shut down with exit code %s", exit_code)
        return exit_code
    except Exception:
        logging.getLogger("meloreel").exception("MeloReel failed to start")
        raise
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(run())
