from pathlib import Path

from meloreel.core.config import DATA_DIRECTORY_ENV, get_data_directory, get_database_path


def test_data_directory_uses_environment_override(tmp_path: Path, monkeypatch) -> None:
    override = tmp_path / "meloreel-test-data"
    monkeypatch.setenv(DATA_DIRECTORY_ENV, str(override))

    result = get_data_directory()

    assert result == override
    assert result.is_dir()


def test_database_path_is_inside_data_directory(tmp_path: Path, monkeypatch) -> None:
    override = tmp_path / "meloreel-test-data"
    monkeypatch.setenv(DATA_DIRECTORY_ENV, str(override))

    assert get_database_path() == override / "meloreel.db"
