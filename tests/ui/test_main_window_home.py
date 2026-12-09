from datetime import UTC, datetime
from pathlib import Path

import pytest
from meloreel.database.models import LibraryLocation, Movie
from meloreel.ui.main_window import MainWindow


def _read_javascript(qtbot, window: MainWindow, script: str):
    result = {"done": False, "value": None}

    def request_value() -> None:
        window.vault_view.page().runJavaScript(
            script, lambda value: result.update(done=True, value=value)
        )

    qtbot.waitUntil(
        lambda: (request_value(), result["done"])[1],
        timeout=5000,
    )
    return result["value"]


@pytest.mark.ui
def test_home_dashboard_refreshes_in_the_unified_view(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    with window.database.session() as session:
        location = LibraryLocation(path="/test/movies", media_type="movie")
        session.add(location)
        session.flush()
        session.add(
            Movie(
                library_location_id=location.id,
                path="/test/movies/Example.mkv",
                file_size=100,
                modified_at_ns=100,
                title="Example Movie",
                added_at=datetime(2026, 12, 5, tzinfo=UTC),
            )
        )

    qtbot.waitUntil(lambda: window.vault_view.is_loaded, timeout=15000)
    window._push_home_data()

    qtbot.waitUntil(
        lambda: _read_javascript(
            qtbot, window, 'document.getElementById("stat-movies").textContent'
        )
        == "1",
        timeout=10000,
    )
