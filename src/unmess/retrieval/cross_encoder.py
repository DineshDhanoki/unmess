"""Offline-only sentence-transformers cross-encoder adapter."""

from __future__ import annotations

import importlib
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any


class CrossEncoderModelUnavailable(RuntimeError):
    """Raised when the optional dependency or local model cannot be loaded."""


class SentenceTransformersCrossEncoder:
    """Score query/document pairs with a model loaded only from a local directory."""

    provider = "sentence-transformers"

    def __init__(self, model_path: Path, *, device: str, max_length: int) -> None:
        resolved = model_path.expanduser().resolve()
        if not resolved.is_dir():
            raise CrossEncoderModelUnavailable("local reranker model directory is unavailable")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        try:
            module = importlib.import_module("sentence_transformers")
            model_class = module.CrossEncoder
        except (ImportError, AttributeError) as exc:
            raise CrossEncoderModelUnavailable(
                "sentence-transformers unavailable: install the [rerank] extra"
            ) from exc
        try:
            self._model: Any = model_class(
                str(resolved),
                device=device,
                max_length=max_length,
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as exc:
            raise CrossEncoderModelUnavailable(
                f"failed to load the local reranker: {type(exc).__name__}"
            ) from exc

    def score(self, pairs: Sequence[tuple[str, str]], *, batch_size: int) -> Sequence[float]:
        try:
            values: Any = self._model.predict(
                list(pairs),
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
            return [float(value) for value in values]
        except Exception as exc:
            raise RuntimeError(f"cross-encoder inference failed: {type(exc).__name__}") from exc
