"""Local model management for offline music genre classification."""

from __future__ import annotations

import importlib.util
from pathlib import Path

MODEL_ID = "laion/larger_clap_music"
MODEL_REVISION = "a0b4534a14f58e20944452dff00a22a06ce629d1"
MODEL_SIZE_NOTE = "approximately 776 MB"


class GenreModelManager:
    """Install and locate the pinned CLAP model snapshot on local storage."""

    def __init__(self, model_directory: Path) -> None:
        self.model_directory = model_directory.expanduser().resolve()

    @staticmethod
    def dependencies_available() -> bool:
        """Return whether optional local inference dependencies are importable."""

        return all(
            importlib.util.find_spec(module_name) is not None
            for module_name in ("torch", "transformers", "av", "huggingface_hub")
        )

    def is_installed(self) -> bool:
        """Check for the minimum files required to load the pinned model offline."""

        required_files = (
            "config.json",
            "preprocessor_config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "vocab.json",
            "merges.txt",
            "special_tokens_map.json",
        )
        has_checkpoint = any(
            (self.model_directory / filename).is_file()
            for filename in ("pytorch_model.bin", "model.safetensors")
        )
        return has_checkpoint and all(
            (self.model_directory / filename).is_file() for filename in required_files
        )

    def install(self) -> Path:
        """Download the pinned model once; subsequent inference is local-only."""

        try:
            from huggingface_hub import snapshot_download
        except ImportError as exc:  # pragma: no cover - exercised by Windows setup check
            raise RuntimeError(
                'Genre AI dependencies are missing. Run: '
                'python -m pip install -e ".[dev,genre-ai]"'
            ) from exc

        self.model_directory.parent.mkdir(parents=True, exist_ok=True)
        snapshot_download(
            repo_id=MODEL_ID,
            revision=MODEL_REVISION,
            local_dir=str(self.model_directory),
        )
        if not self.is_installed():
            raise RuntimeError(
                "The model download finished, but required model files are missing. "
                "Check the download and try again."
            )
        return self.model_directory
