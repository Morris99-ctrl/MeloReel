"""Persist local genre-classifier results without overwriting embedded genre tags."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from meloreel.database.connection import Database
from meloreel.database.models import Genre, Track, TrackGenre
from meloreel.music.genres.classifier import GenreClassifier, GenrePrediction
from meloreel.music.genres.taxonomy import canonical_genre


@dataclass(frozen=True, slots=True)
class GenreClassificationProgress:
    current: int
    total: int
    path: Path


@dataclass(frozen=True, slots=True)
class GenreClassificationResult:
    candidates: int
    classified: int
    no_match: int
    skipped: int
    failed: int
    errors: tuple[str, ...]


class GenreClassificationService:
    """Run genre inference in small transactions so each result is durable."""

    ML_SOURCE = "ml_clap"

    def __init__(self, database: Database, classifier: GenreClassifier) -> None:
        self.database = database
        self.classifier = classifier

    def count_unclassified(self, *, location_id: int | None = None) -> int:
        return len(self._candidate_tracks(location_id=location_id, reclassify=False))

    def classify_missing(
        self,
        *,
        location_id: int | None = None,
        reclassify: bool = False,
        progress: Callable[[GenreClassificationProgress], None] | None = None,
    ) -> GenreClassificationResult:
        """Classify tracks without embedded tags; existing embedded tags always win."""

        candidates = self._candidate_tracks(location_id=location_id, reclassify=reclassify)
        classified = no_match = skipped = failed = 0
        errors: list[str] = []
        total = len(candidates)

        for index, (track_id, path_text) in enumerate(candidates, start=1):
            path = Path(path_text)
            try:
                if not path.is_file():
                    skipped += 1
                    self._mark_result(
                        track_id,
                        status="unavailable",
                        model_id=self.classifier.model_id,
                        error="Source file is unavailable.",
                    )
                else:
                    predictions = self.classifier.classify(path)
                    saved_count = self._save_predictions(track_id, predictions)
                    if saved_count:
                        classified += 1
                    else:
                        no_match += 1
            except Exception as exc:
                failed += 1
                message = f"{path}: {type(exc).__name__}: {exc}"
                errors.append(message)
                self._mark_result(
                    track_id,
                    status="failed",
                    model_id=self.classifier.model_id,
                    error=message[:4000],
                )

            if progress is not None:
                progress(GenreClassificationProgress(index, total, path))

        return GenreClassificationResult(
            candidates=total,
            classified=classified,
            no_match=no_match,
            skipped=skipped,
            failed=failed,
            errors=tuple(errors),
        )

    def _candidate_tracks(
        self,
        *,
        location_id: int | None,
        reclassify: bool,
    ) -> list[tuple[int, str]]:
        statement = (
            select(Track)
            .options(selectinload(Track.track_genres))
            .where(Track.is_available.is_(True))
            .order_by(Track.id)
        )
        if location_id is not None:
            statement = statement.where(Track.library_location_id == location_id)

        with self.database.session() as session:
            tracks = session.scalars(statement).unique().all()
            results: list[tuple[int, str]] = []
            for track in tracks:
                # Embedded genres are treated as user/source metadata and are never
                # replaced by an ML guess in this first release.
                if any(link.source == "embedded" for link in track.track_genres):
                    continue
                if not reclassify and track.genre_classification_status in {
                    "classified", "no_match"
                }:
                    continue
                results.append((track.id, track.path))
            return results

    def _save_predictions(
        self,
        track_id: int,
        predictions: list[GenrePrediction],
    ) -> int:
        now = datetime.now(UTC)
        persisted = 0
        with self.database.session() as session:
            track = session.scalar(
                select(Track)
                .options(selectinload(Track.track_genres))
                .where(Track.id == track_id)
            )
            if track is None or not track.is_available:
                return 0
            if any(link.source == "embedded" for link in track.track_genres):
                # A scanner may have refreshed metadata while classification was running.
                return 0

            track.track_genres[:] = [
                link for link in track.track_genres if link.source != self.ML_SOURCE
            ]
            seen_keys: set[str] = set()
            for prediction in predictions:
                canonical = canonical_genre(prediction.genre)
                confidence = float(prediction.confidence)
                if canonical is None or not 0.0 <= confidence <= 1.0:
                    continue
                display_name, key = canonical
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                genre = session.scalar(select(Genre).where(Genre.name_key == key))
                if genre is None:
                    genre = Genre(name=display_name, name_key=key)
                    session.add(genre)
                    session.flush()
                track.track_genres.append(
                    TrackGenre(
                        genre=genre,
                        source=self.ML_SOURCE,
                        confidence=confidence,
                        model_id=self.classifier.model_id,
                        classified_at=now,
                    )
                )
                persisted += 1

            track.genre_classification_status = "classified" if persisted else "no_match"
            track.genre_model_id = self.classifier.model_id
            track.genre_classified_at = now
            track.genre_classification_error = None
        return persisted

    def _mark_result(
        self,
        track_id: int,
        *,
        status: str,
        model_id: str,
        error: str | None,
    ) -> None:
        with self.database.session() as session:
            track = session.get(Track, track_id)
            if track is None:
                return
            track.genre_classification_status = status
            track.genre_model_id = model_id
            track.genre_classified_at = datetime.now(UTC)
            track.genre_classification_error = error
