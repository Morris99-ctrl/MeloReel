from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession
from meloreel.ui.analytics.page import AnalyticsPage


@pytest.mark.ui
def test_analytics_page_shows_monthly_cinema_viewing_report(
    qtbot,
    tmp_path: Path,
) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Arrival (2016).mkv").write_bytes(b"movie")

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movie = library.list_movies(location_id=location_id)[0]
    now = datetime.now().astimezone()

    with database.session() as session:
        saved_movie = session.get(Movie, movie.id)
        assert saved_movie is not None
        saved_movie.genres_json = '["Science Fiction", "Drama"]'
        session.add(
            MovieWatchSession(
                movie_id=movie.id,
                started_at=now,
                watched_seconds=95.0,
                completed=True,
            )
        )

    page = AnalyticsPage(database)
    qtbot.addWidget(page)
    page.show()
    try:
        assert page.viewing_metric_values["viewing"].text() == "1m 35s"
        assert page.viewing_metric_values["sessions"].text() == "1"
        assert page.viewing_metric_values["movies"].text() == "1"
        assert page.viewing_metric_values["completed"].text() == "1"
        assert page.top_viewed_movies_table.rowCount() == 1
        assert page.top_viewed_movies_table.item(0, 0).text() == movie.title
        assert page.top_viewed_movies_table.item(0, 1).text() == "1m 35s"
        assert page.top_viewed_movies_table.item(0, 2).text() == "1"
        assert page.top_viewed_movies_table.item(0, 3).text() == "1"
        assert page.daily_viewing_table.rowCount() in (28, 29, 30, 31)
        assert page.viewing_genre_content.count() >= 1
    finally:
        page.close()
        database.close()
