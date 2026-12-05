"""Zero-shot local music genre classification using LAION CLAP."""

from __future__ import annotations

from dataclasses import dataclass
from math import exp
from pathlib import Path
from typing import Protocol

from meloreel.music.genres.audio_reader import AudioSegmentReader, PyAVAudioSegmentReader
from meloreel.music.genres.model_manager import MODEL_ID


@dataclass(frozen=True, slots=True)
class GenrePrediction:
    genre: str
    confidence: float


class GenreClassifier(Protocol):
    @property
    def model_id(self) -> str: ...

    def classify(self, path: Path) -> list[GenrePrediction]: ...


# These are broad, user-facing categories. Specific embedded tags are retained as-is;
# the classifier is intended primarily for tracks whose embedded genre is absent.
GENRE_PROMPTS: tuple[tuple[str, str], ...] = (
    ("Afrobeats", "A contemporary Afrobeats song with West African rhythms and pop production."),
    ("Amapiano", "An Amapiano dance track with South African log drums and deep house grooves."),
    ("Dancehall", "A Jamaican dancehall track with syncopated riddims and a strong vocal groove."),
    ("Hip-Hop", "A hip hop or rap song with rhythmic spoken vocals and a beat."),
    ("R&B", "A contemporary rhythm and blues song with soulful vocals and modern production."),
    ("Reggae", "A reggae song with offbeat guitar or keyboard rhythms and a relaxed bass groove."),
    ("Soul", "A soul music recording with expressive vocals and a warm rhythm section."),
    ("Gospel", "A gospel music recording with devotional lyrics, choir or uplifting vocals."),
    ("Pop", "A mainstream pop song with a catchy melody and polished production."),
    ("Rock", "A rock song driven by electric guitars, bass and drums."),
    ("Alternative Rock", "An alternative rock song with unconventional rock arrangements."),
    ("Jazz", "A jazz performance with improvisation, swing or jazz harmony."),
    ("Blues", "A blues recording with blues harmony, expressive vocals or guitar."),
    ("Electronic", "Electronic music built from synthesizers, samples and programmed rhythms."),
    ("House", "A house music track with a steady four-on-the-floor dance beat."),
    ("Techno", "A techno track with repetitive electronic rhythms and synthesizer textures."),
    ("Dance", "Up-tempo dance music made for a dance floor."),
    ("Metal", "A heavy metal song with distorted guitars and powerful drums."),
    ("Punk", "A punk rock song with fast, raw and energetic guitar-driven music."),
    ("Country", "A country song with country instrumentation and storytelling vocals."),
    ("Folk", "A folk song with acoustic instruments and traditional or singer-songwriter style."),
    ("Classical", "A classical music composition performed by orchestral or chamber instruments."),
    ("Latin", "A Latin music recording with Latin American rhythms and instrumentation."),
    ("World Music", "A traditional or contemporary world music recording rooted in regional styles."),
    ("Soundtrack", "A film, television or video game soundtrack or musical score."),
    ("Ambient", "Ambient music with atmospheric textures and little emphasis on a strong beat."),
    ("Funk", "A funk recording with syncopated bass, drums and rhythmic groove."),
    ("Instrumental", "An instrumental music recording without prominent lead vocals."),
)


class CLAPGenreClassifier:
    """Classify short excerpts locally; no network calls are made during inference."""

    def __init__(
        self,
        model_directory: Path,
        *,
        audio_reader: AudioSegmentReader | None = None,
        max_genres: int = 3,
        min_relative_confidence: float = 0.10,
        temperature: float = 0.07,
    ) -> None:
        try:
            import torch
            import torch.nn.functional as functional
            from transformers import ClapModel, ClapProcessor
        except ImportError as exc:  # pragma: no cover - exercised by setup instructions
            raise RuntimeError(
                'Genre AI dependencies are missing. Run: '
                'python -m pip install -e ".[dev,genre-ai]"'
            ) from exc

        model_directory = model_directory.expanduser().resolve()
        if not (model_directory / "config.json").is_file():
            raise FileNotFoundError(
                "The local CLAP model is not installed. Use 'Download AI Model' in Music first."
            )

        self._torch = torch
        self._functional = functional
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._processor = ClapProcessor.from_pretrained(
            str(model_directory), local_files_only=True
        )
        self._model = ClapModel.from_pretrained(
            str(model_directory), local_files_only=True, use_safetensors=False
        ).to(self._device)
        self._model.eval()
        self._audio_reader = audio_reader or PyAVAudioSegmentReader()
        self._max_genres = max(1, min(int(max_genres), 5))
        self._min_relative_confidence = min_relative_confidence
        self._temperature = max(0.01, temperature)
        self._prompts = [prompt for _label, prompt in GENRE_PROMPTS]
        self._labels = [label for label, _prompt in GENRE_PROMPTS]
        self._text_features = self._build_text_features()

    @property
    def model_id(self) -> str:
        return MODEL_ID

    @property
    def device(self) -> str:
        return self._device

    def _build_text_features(self):
        inputs = self._processor(text=self._prompts, return_tensors="pt", padding=True)
        inputs = {key: value.to(self._device) for key, value in inputs.items()}
        with self._torch.inference_mode():
            features = self._model.get_text_features(**inputs)
            features = _as_embedding_tensor(features)
            return self._functional.normalize(features.float(), dim=-1)

    def classify(self, path: Path) -> list[GenrePrediction]:
        segments = self._audio_reader.read_segments(
            path, sample_rate=48_000, segment_seconds=10.0, max_segments=3
        )
        inputs = self._processor(
            audios=segments,
            sampling_rate=48_000,
            return_tensors="pt",
            padding=True,
        )
        inputs = {key: value.to(self._device) for key, value in inputs.items()}
        with self._torch.inference_mode():
            audio_features = self._model.get_audio_features(**inputs)
            audio_features = _as_embedding_tensor(audio_features)
            audio_features = self._functional.normalize(audio_features.float(), dim=-1)
            similarities = (audio_features @ self._text_features.T).mean(dim=0)
            values = similarities.detach().cpu().tolist()
        return rank_genre_scores(
            self._labels,
            values,
            max_genres=self._max_genres,
            min_relative_confidence=self._min_relative_confidence,
            temperature=self._temperature,
        )


def _as_embedding_tensor(output):
    """Extract projected embeddings from Tensor or Transformers model outputs."""

    if hasattr(output, "pooler_output") and output.pooler_output is not None:
        return output.pooler_output
    if isinstance(output, (tuple, list)):
        if not output:
            raise ValueError("The CLAP model returned an empty feature result.")
        return output[0]
    return output


def rank_genre_scores(
    labels: list[str] | tuple[str, ...],
    similarities: list[float] | tuple[float, ...],
    *,
    max_genres: int = 3,
    min_relative_confidence: float = 0.10,
    temperature: float = 0.07,
) -> list[GenrePrediction]:
    """Turn cosine similarities into ranked relative scores.

    The returned confidence is a softmax-normalised comparison among the supplied
    genre prompts, not a calibrated probability that a genre is objectively correct.
    Secondary labels must also be close to the leading similarity to avoid over-tagging.
    """

    if len(labels) != len(similarities) or not labels:
        return []
    clean_scores = [float(score) for score in similarities]
    if any(not (-1.0 <= score <= 1.0) for score in clean_scores):
        raise ValueError("CLAP cosine similarities must be between -1 and 1.")

    temp = max(0.01, float(temperature))
    scaled = [score / temp for score in clean_scores]
    peak = max(scaled)
    exponentials = [exp(value - peak) for value in scaled]
    denominator = sum(exponentials)
    probabilities = [value / denominator for value in exponentials]
    ranked_indices = sorted(range(len(labels)), key=lambda index: clean_scores[index], reverse=True)
    if not ranked_indices:
        return []

    best_score = clean_scores[ranked_indices[0]]
    best_probability = probabilities[ranked_indices[0]]
    selected: list[GenrePrediction] = []
    for index in ranked_indices:
        probability = probabilities[index]
        score_gap = best_score - clean_scores[index]
        if not selected:
            if probability < min_relative_confidence:
                return []
        else:
            if len(selected) >= max(1, max_genres):
                break
            if probability < max(min_relative_confidence, best_probability * 0.55):
                break
            if score_gap > 0.035:
                break
        selected.append(GenrePrediction(labels[index], round(probability, 4)))
    return selected
