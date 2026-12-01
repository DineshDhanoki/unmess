"""Offline-only adapter for BGE-M3 dense and lexical embeddings."""

from __future__ import annotations

import importlib
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from unmess.embeddings.schema import DenseSparseBatch


class BGEModelUnavailable(RuntimeError):
    """Raised when the optional backend or local model files are unavailable."""


class BGEM3Backend:
    """Load BGE-M3 from a local directory and return dense plus sparse output."""

    provider = "FlagEmbedding"

    def __init__(
        self,
        model_path: Path,
        *,
        device: str,
        use_fp16: bool,
        max_length: int,
    ) -> None:
        resolved = model_path.expanduser().resolve()
        if not resolved.is_dir():
            raise BGEModelUnavailable(f"local embedding model directory not found: {resolved}")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        try:
            module = importlib.import_module("FlagEmbedding")
            model_class = module.BGEM3FlagModel
        except (ImportError, AttributeError) as exc:
            raise BGEModelUnavailable(
                "FlagEmbedding unavailable: install the [embeddings] extra"
            ) from exc
        try:
            self._model: Any = model_class(
                str(resolved),
                devices=device,
                use_fp16=use_fp16,
                trust_remote_code=False,
            )
        except Exception as exc:
            raise BGEModelUnavailable(
                f"failed to load the local embedding model: {type(exc).__name__}"
            ) from exc
        self.max_length = max_length

    def encode(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        return self._encode("encode", texts, batch_size=batch_size)

    def encode_queries(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        return self._encode("encode_queries", texts, batch_size=batch_size)

    def _encode(
        self, method_name: str, texts: Sequence[str], *, batch_size: int
    ) -> DenseSparseBatch:
        try:
            method = getattr(self._model, method_name)
            output: Any = method(
                list(texts),
                batch_size=batch_size,
                max_length=self.max_length,
                return_dense=True,
                return_sparse=True,
                return_colbert_vecs=False,
            )
        except Exception as exc:
            raise RuntimeError(f"BGE-M3 inference failed: {type(exc).__name__}") from exc
        try:
            dense = tuple(tuple(float(value) for value in row) for row in output["dense_vecs"])
            sparse = tuple(
                {int(index): float(value) for index, value in weights.items()}
                for weights in output["lexical_weights"]
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("BGE-M3 returned an invalid dense/sparse payload") from exc
        return DenseSparseBatch(dense=dense, sparse=sparse)
