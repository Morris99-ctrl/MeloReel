"""Application paths and configuration."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "MeloReel"
DATA_DIRECTORY_ENV = "MELOREEL_DATA_DIR"


def get_data_directory() -> Path:
    """Return MeloReel's per-user data directory.

    ``MELOREEL_DATA_DIR`` is intentionally supported so developers and tests
    can isolate application data from a user's normal profile.
    """

    override = os.environ.get(DATA_DIRECTORY_ENV)
    if override:
        data_directory = Path(override).expanduser()
    elif os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base_directory = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        data_directory = base_directory / APP_NAME
    else:
        xdg_data_home = os.environ.get("XDG_DATA_HOME")
        base_directory = Path(xdg_data_home) if xdg_data_home else Path.home() / ".local" / "share"
        data_directory = base_directory / APP_NAME.lower()

    data_directory.mkdir(parents=True, exist_ok=True)
    return data_directory


def get_database_path() -> Path:
    """Return the path to the local SQLite database."""

    return get_data_directory() / "meloreel.db"
