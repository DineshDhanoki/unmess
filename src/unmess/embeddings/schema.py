"""Typed dense/sparse vectors and their reproducibility metadata."""

from __future__ import annotations

import math
from dataclasses import dataclass

from unmess.chunking.schema import ChunkRecord


@dataclass(frozen=True)
class DenseSparseBatch:
    """Backend-neutral vectors in input order."""

    dense: tuple[tuple[float, ...], ...]
    sparse: tuple[dict[int, float], ...]


@dataclass(frozen=True)
class SparseVector:
    indices: tuple[int, ...]
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.indices) != len(self.values):
            raise ValueError("sparse indices and values must align")
        if tuple(sorted(set(self.indices))) != self.indices:
            raise ValueError("sparse indices must be unique and sorted")
        if any(index < 0 for index in self.indices):
            raise ValueError("sparse indices must be non-negative")
        if any(not math.isfinite(value) or value <= 0 for value in self.values):
            raise ValueError("sparse values must be finite and positive")


@dataclass(frozen=True)
class EmbeddingMetadata:
    provider: str
    model: str
    revision: str
    dense_dimension: int
    sparse_dimension: int
    representation_version: str


@dataclass(frozen=True)
class EncodedChunk:
    """Vectors paired with the complete source chunk and its provenance."""

    chunk: ChunkRecord
    dense: tuple[float, ...]
    sparse: SparseVector
    metadata: EmbeddingMetadata
    representation_hash: str


@dataclass(frozen=True)
class EncodedQuery:
    dense: tuple[float, ...]
    sparse: SparseVector
    metadata: EmbeddingMetadata
    query_hash: str
