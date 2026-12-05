from meloreel.music.genres.resolver import GenreResolver


def test_genre_resolver_canonicalises_common_aliases() -> None:
    result = GenreResolver().resolve_embedded("hip hop; Hip-Hop; RnB; Afrobeats")

    assert result == [("Hip-Hop", "hip hop"), ("R&B", "r b"), ("Afrobeats", "afrobeats")]


def test_genre_resolver_splits_multiple_tags_and_ignores_empty_values() -> None:
    result = GenreResolver().resolve_embedded("Jazz / Soul, , Unknown | Jazz")

    assert result == [("Jazz", "jazz"), ("Soul", "soul")]


def test_genre_resolver_handles_missing_tag() -> None:
    assert GenreResolver().resolve_embedded(None) == []
