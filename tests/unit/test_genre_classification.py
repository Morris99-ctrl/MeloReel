from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models import Genre, LibraryLocation, Track, TrackGenre
from meloreel.music.genres.classifier import (
    GenrePrediction,
    _as_embedding_tensor,
    rank_genre_scores,
)
from meloreel.music.genres.audio_reader import PyAVAudioSegmentReader
from meloreel.music.genres.model_manager import GenreModelManager
from meloreel.music.genres.service import GenreClassificationService


@dataclass
class FakeClassifier:
    predictions: list[GenrePrediction]
    calls: list[Path]
    should_fail_for: str | None = None
    model_id: str = "test/fake-genre-model"

    def classify(self, path: Path) -> list[GenrePrediction]:
        self.calls.append(path)
        if self.should_fail_for == path.name:
            raise ValueError("synthetic decoder failure")
        return list(self.predictions)


def _make_track(database: Database, root: Path, name: str, *, embedded_genre: str | None = None) -> int:
    path = root / name
    path.write_bytes(b"fake audio bytes")
    with database.session() as session:
        location = session.scalar(select(LibraryLocation).where(LibraryLocation.path == str(root)))
        if location is None:
            location = LibraryLocation(path=str(root), media_type="music")
            session.add(location)
            session.flush()
        track = Track(
            library_location_id=location.id,
            path=str(path),
            file_size=path.stat().st_size,
            modified_at_ns=path.stat().st_mtime_ns,
            metadata_version=3,
            title=path.stem,
            is_available=True,
        )
        if embedded_genre:
            key = embedded_genre.casefold()
            genre = session.scalar(select(Genre).where(Genre.name_key == key))
            if genre is None:
                genre = Genre(name=embedded_genre, name_key=key)
                session.add(genre)
                session.flush()
            track.track_genres.append(TrackGenre(genre=genre, source="embedded"))
        session.add(track)
        session.flush()
        return track.id


def _service(tmp_path: Path, classifier: FakeClassifier):
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    root = tmp_path / "music"
    root.mkdir()
    return database, root, GenreClassificationService(database, classifier)


def test_missing_genre_track_gets_ml_prediction_and_provenance(tmp_path: Path) -> None:
    classifier = FakeClassifier([GenrePrediction("Afrobeats", 0.71)], [])
    database, root, service = _service(tmp_path, classifier)
    try:
        track_id = _make_track(database, root, "untagged-song.mp3")
        result = service.classify_missing()

        assert result.candidates == 1
        assert result.classified == 1
        assert result.no_match == result.failed == 0
        assert classifier.calls == [root / "untagged-song.mp3"]

        with database.session() as session:
            track = session.get(Track, track_id)
            assert track is not None
            assert track.genre_classification_status == "classified"
            assert track.genre_model_id == classifier.model_id
            assert track.genre_classified_at is not None
            assert track.genre_classification_error is None
            assert len(track.track_genres) == 1
            link = track.track_genres[0]
            assert link.source == "ml_clap"
            assert link.confidence == pytest.approx(0.71)
            assert link.model_id == classifier.model_id
            assert link.classified_at is not None
            assert link.genre.name == "Afrobeats"
    finally:
        database.close()


def test_embedded_genre_is_never_overwritten_by_ai(tmp_path: Path) -> None:
    classifier = FakeClassifier([GenrePrediction("Pop", 0.9)], [])
    database, root, service = _service(tmp_path, classifier)
    try:
        track_id = _make_track(database, root, "tagged-song.mp3", embedded_genre="Jazz")
        result = service.classify_missing()

        assert result.candidates == 0
        assert result.classified == 0
        assert classifier.calls == []
        with database.session() as session:
            track = session.get(Track, track_id)
            assert track is not None
            assert [link.genre.name for link in track.track_genres] == ["Jazz"]
            assert track.track_genres[0].source == "embedded"
    finally:
        database.close()


def test_no_match_is_recorded_and_not_retried_unless_forced(tmp_path: Path) -> None:
    classifier = FakeClassifier([], [])
    database, root, service = _service(tmp_path, classifier)
    try:
        track_id = _make_track(database, root, "quiet-track.mp3")
        first = service.classify_missing()
        second = service.classify_missing()

        assert first.no_match == 1
        assert second.candidates == 0
        assert len(classifier.calls) == 1
        with database.session() as session:
            track = session.get(Track, track_id)
            assert track is not None
            assert track.genre_classification_status == "no_match"
    finally:
        database.close()


def test_reclassification_replaces_only_previous_ml_genres(tmp_path: Path) -> None:
    classifier = FakeClassifier([GenrePrediction("R&B", 0.66)], [])
    database, root, service = _service(tmp_path, classifier)
    try:
        track_id = _make_track(database, root, "reclassify-me.mp3")
        service.classify_missing()
        classifier.predictions = [GenrePrediction("Soul", 0.82)]
        second = service.classify_missing(reclassify=True)

        assert second.classified == 1
        with database.session() as session:
            track = session.get(Track, track_id)
            assert track is not None
            assert [(link.genre.name, link.source) for link in track.track_genres] == [
                ("Soul", "ml_clap")
            ]
    finally:
        database.close()


def test_track_failure_is_recorded_and_batch_continues(tmp_path: Path) -> None:
    classifier = FakeClassifier(
        [GenrePrediction("Rock", 0.8)], [], should_fail_for="bad.mp3"
    )
    database, root, service = _service(tmp_path, classifier)
    try:
        good_id = _make_track(database, root, "good.mp3")
        bad_id = _make_track(database, root, "bad.mp3")
        result = service.classify_missing()

        assert result.classified == 1
        assert result.failed == 1
        assert len(result.errors) == 1
        with database.session() as session:
            good = session.get(Track, good_id)
            bad = session.get(Track, bad_id)
            assert good is not None and good.genre_classification_status == "classified"
            assert bad is not None and bad.genre_classification_status == "failed"
            assert "synthetic decoder failure" in (bad.genre_classification_error or "")
    finally:
        database.close()


def test_rank_genre_scores_returns_top_and_close_secondary_only() -> None:
    result = rank_genre_scores(
        ["Afrobeats", "Dancehall", "Classical"],
        [0.42, 0.40, 0.10],
        max_genres=3,
        temperature=0.07,
        min_relative_confidence=0.1,
    )

    assert [prediction.genre for prediction in result] == ["Afrobeats", "Dancehall"]
    assert 0.0 < result[0].confidence <= 1.0
    assert sum(prediction.confidence for prediction in result) < 1.0


def test_rank_genre_scores_rejects_low_relative_confidence() -> None:
    result = rank_genre_scores(
        ["Pop", "Rock", "Jazz", "Classical"],
        [0.11, 0.109, 0.108, 0.107],
        min_relative_confidence=0.8,
    )
    assert result == []


def test_unavailable_track_is_retried_after_it_reappears(tmp_path: Path) -> None:
    classifier = FakeClassifier([GenrePrediction("Reggae", 0.74)], [])
    database, root, service = _service(tmp_path, classifier)
    try:
        track_id = _make_track(database, root, "returning-track.mp3")
        with database.session() as session:
            track = session.get(Track, track_id)
            assert track is not None
            track.genre_classification_status = "unavailable"

        result = service.classify_missing()
        assert result.classified == 1
        assert classifier.calls == [root / "returning-track.mp3"]
    finally:
        database.close()


def test_segment_selection_covers_opening_middle_and_end() -> None:
    starts = PyAVAudioSegmentReader._segment_starts(300.0, 10.0, 3)
    assert starts == [0.0, 145.0, 290.0]


def test_segment_selection_handles_short_and_unknown_duration() -> None:
    assert PyAVAudioSegmentReader._segment_starts(8.0, 10.0, 3) == [0.0]
    assert PyAVAudioSegmentReader._segment_starts(None, 10.0, 3) == [0.0]
    assert PyAVAudioSegmentReader._segment_starts(0.0, 10.0, 0) == []


def test_model_manager_requires_processor_and_checkpoint_files(tmp_path: Path) -> None:
    manager = GenreModelManager(tmp_path / "models" / "clap")
    assert not manager.is_installed()
    manager.model_directory.mkdir(parents=True)
    (manager.model_directory / "config.json").write_text("{}", encoding="utf-8")
    (manager.model_directory / "preprocessor_config.json").write_text("{}", encoding="utf-8")
    (manager.model_directory / "pytorch_model.bin").write_bytes(b"checkpoint")
    assert not manager.is_installed()
    for filename in (
        "tokenizer.json",
        "tokenizer_config.json",
        "vocab.json",
        "merges.txt",
        "special_tokens_map.json",
    ):
        (manager.model_directory / filename).write_text("{}", encoding="utf-8")
    assert manager.is_installed()


def test_embedding_extractor_accepts_tensor_tuple_and_model_output() -> None:
    tensor = object()
    assert _as_embedding_tensor(tensor) is tensor
    assert _as_embedding_tensor((tensor, "hidden-state")) is tensor

    class ModelOutput:
        pooler_output = tensor

    assert _as_embedding_tensor(ModelOutput()) is tensor

