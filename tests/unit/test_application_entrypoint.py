"""Tests for the command-line application entry points."""

from __future__ import annotations

from meloreel.main import run


def test_version_option_exits_without_starting_qt(capsys) -> None:
    assert run(["meloreel", "--version"]) == 0
    assert capsys.readouterr().out.strip().startswith("MeloReel ")


def test_short_version_option_exits_without_starting_qt(capsys) -> None:
    assert run(["meloreel", "-V"]) == 0
    assert capsys.readouterr().out.strip().startswith("MeloReel ")


def test_self_check_initializes_a_temporary_database_without_touching_user_data(
    monkeypatch, tmp_path, capsys
) -> None:
    user_data = tmp_path / "user-data"
    monkeypatch.setenv("MELOREEL_DATA_DIR", str(user_data))

    assert run(["meloreel", "--self-check"]) == 0

    assert not user_data.exists()
    assert "self-check passed" in capsys.readouterr().out
