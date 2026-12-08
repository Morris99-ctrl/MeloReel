from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from meloreel.cinema.library import MovieLibraryService
from meloreel.cinema.library_audit import MovieLibraryAuditService
from meloreel.database.connection import Database
from meloreel.database.models import Movie


def test_cinema_audit_reports_file_and_metadata_findings_without_changes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    paths = {
        "missing": root / "Missing Film (2018).mp4",
        "changed": root / "Changed Film (2019).mkv",
        "bare": root / "Bare Film (2020).mp4",
        "unavailable": root / "Unavailable Film (2021).mp4",
    }
    original_bytes = {
        "missing": b"missing-after-index",
        "changed": b"changed-film-bytes",
        "bare": b"bare-film-bytes",
        "unavailable": b"unavailable-film-bytes",
    }
    for key, path in paths.items():
        path.write_bytes(original_bytes[key])
    poster = tmp_path / "valid-local-poster.jpg"
    poster.write_bytes(b"poster-bytes")

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = library.add_location(root)
    library.scan_location(location_id)

    try:
        with database.session() as session:
            movies = {
                Path(movie.path).name: movie
                for movie in session.scalars(select(Movie)).all()
            }
            missing = movies[paths["missing"].name]
            changed = movies[paths["changed"].name]
            bare = movies[paths["bare"].name]
            unavailable = movies[paths["unavailable"].name]

            for movie in movies.values():
                movie.runtime_seconds = 7200.0
                movie.overview = "A locally stored description."
                movie.genres_json = '["Drama"]'
                movie.poster_path = str(poster)

            changed.file_size += 7
            changed.poster_path = str(tmp_path / "gone-poster.jpg")
            bare.title = ""
            bare.year = None
            bare.runtime_seconds = 0
            bare.overview = "  "
            bare.genres_json = "not-json"
            bare.poster_path = None
            unavailable.is_available = False

            missing_id = missing.id
            changed_id = changed.id
            bare_id = bare.id
            unavailable_id = unavailable.id

        paths["unavailable"].unlink()
        paths["missing"].unlink()

        before_changed_bytes = paths["changed"].read_bytes()
        before_bare_bytes = paths["bare"].read_bytes()
        progress = []
        report = MovieLibraryAuditService(database).run(progress=progress.append)

        assert report.total_movies == 4
        assert report.available_movies == 3
        assert report.unavailable_movies == 1
        assert report.files_checked == 2

        counts = report.issue_counts
        assert counts["file_missing"] == 1
        assert counts["file_size_changed"] == 1
        assert counts["unavailable_entry"] == 1
        assert counts["missing_title"] == 1
        assert counts["missing_year"] == 1
        assert counts["missing_runtime"] == 1
        assert counts["missing_overview"] == 1
        assert counts["missing_genres"] == 1
        assert counts["missing_poster"] == 1
        assert counts["broken_poster_reference"] == 1

        assert progress
        assert progress[-1].completed == progress[-1].total == 4
        assert paths["changed"].read_bytes() == before_changed_bytes
        assert paths["bare"].read_bytes() == before_bare_bytes

        with database.session() as session:
            assert session.get(Movie, missing_id) is not None
            saved_changed = session.get(Movie, changed_id)
            saved_bare = session.get(Movie, bare_id)
            saved_unavailable = session.get(Movie, unavailable_id)
            assert saved_changed is not None
            assert saved_changed.file_size == paths["changed"].stat().st_size + 7
            assert saved_bare is not None and saved_bare.title == ""
            assert saved_unavailable is not None
            assert saved_unavailable.is_available is False
    finally:
        database.close()


def test_cinema_audit_handles_empty_catalogue(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    try:
        report = MovieLibraryAuditService(database).run()
        assert report.total_movies == 0
        assert report.available_movies == 0
        assert report.unavailable_movies == 0
        assert report.files_checked == 0
        assert report.issue_count == 0
    finally:
        database.close()
