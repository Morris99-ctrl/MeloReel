from pathlib import Path

from meloreel.cinema.metadata import MovieMetadataExtractor, parse_movie_filename


def test_parse_release_filename_extracts_title_year_and_release_noise() -> None:
    title, year = parse_movie_filename("The.Matrix.1999.1080p.BluRay.x264-GROUP")
    assert title == "The Matrix"
    assert year == 1999


def test_parse_parenthesised_year() -> None:
    title, year = parse_movie_filename("Spider-Man Across the Spider-Verse (2023)")
    assert title == "Spider-Man Across the Spider-Verse"
    assert year == 2023


def test_metadata_extractor_reads_local_nfo_and_poster(tmp_path: Path) -> None:
    movie = tmp_path / "Arrival (2016).mkv"
    movie.write_bytes(b"not a real video; scanner only indexes the file")
    poster = tmp_path / "Arrival (2016)-poster.jpg"
    poster.write_bytes(b"\xff\xd8\xff" + b"local-poster-bytes")
    (tmp_path / "Arrival (2016).nfo").write_text(
        """<movie>
        <title>Arrival</title><year>2016</year><runtime>116</runtime>
        <plot>A linguist works to communicate with visitors.</plot>
        <genre>Science Fiction</genre><genre>Drama</genre>
        <uniqueid type="tmdb">329865</uniqueid>
        </movie>""",
        encoding="utf-8",
    )

    metadata = MovieMetadataExtractor().extract(movie)

    assert metadata.title == "Arrival"
    assert metadata.year == 2016
    assert metadata.runtime_seconds == 6960
    assert metadata.genres == ("Science Fiction", "Drama")
    assert metadata.overview == "A linguist works to communicate with visitors."
    assert metadata.external_id == "tmdb:329865"
    assert metadata.poster_source == poster.resolve()


def test_nfo_dtd_and_entity_declarations_are_rejected(tmp_path: Path) -> None:
    movie = tmp_path / "Example (2020).mp4"
    movie.write_bytes(b"video")
    movie.with_suffix(".nfo").write_text(
        '<!DOCTYPE movie [<!ENTITY x "expanded">]><movie><title>&x;</title></movie>',
        encoding="utf-8",
    )
    metadata = MovieMetadataExtractor().extract(movie)
    assert metadata.title == "Example"


def test_sidecar_signature_changes_when_nfo_changes(tmp_path: Path) -> None:
    movie = tmp_path / "Example (2020).mkv"
    movie.write_bytes(b"video")
    extractor = MovieMetadataExtractor()
    before = extractor.sidecar_signature(movie)
    movie.with_suffix(".nfo").write_text("<movie><title>Renamed</title></movie>", encoding="utf-8")
    after = extractor.sidecar_signature(movie)
    assert before != after


def test_resolution_dimension_is_not_misread_as_release_year() -> None:
    title, year = parse_movie_filename("Example.Movie.1920x1080.WEB-DL")
    assert title == "Example Movie"
    assert year is None


def test_nfo_runtime_with_minutes_suffix_is_supported(tmp_path: Path) -> None:
    movie = tmp_path / "Film (2022).mp4"
    movie.write_bytes(b"movie")
    movie.with_suffix(".nfo").write_text(
        "<movie><title>Film</title><runtime>101 min</runtime></movie>",
        encoding="utf-8",
    )
    metadata = MovieMetadataExtractor().extract(movie)
    assert metadata.runtime_seconds == 6060


def test_year_like_movie_title_does_not_hide_release_year() -> None:
    title, year = parse_movie_filename("1917.2019.1080p.BluRay")
    assert title == "1917"
    assert year == 2019
