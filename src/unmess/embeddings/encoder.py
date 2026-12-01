"""Chunk-to-vector orchestration with explicit offline model metadata."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Protocol

from unmess.chunking.schema import ChunkRecord, content_hash
from unmess.config import Settings
from unmess.embeddings.bge_m3 import BGEM3Backend, BGEModelUnavailable
from unmess.embeddings.schema import (
    DenseSparseBatch,
    EmbeddingMetadata,
    EncodedChunk,
    EncodedQuery,
    SparseVector,
)

REPRESENTATION_VERSION = "chunk-markdown-table-json-v1"


class EncodingError(RuntimeError):
    """Raised when input or backend output cannot produce trustworthy vectors."""


class EncoderDisabled(EncodingError):
    """Raised when callers request the optional encoder while it is disabled."""


class EncoderUnavailable(EncodingError):
    """Raised when the configured local model cannot be loaded."""


class DenseSparseBackend(Protocol):
    provider: str

    def encode(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch: ...

    def encode_queries(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch: ...


class ChunkEncoder(Protocol):
    metadata: EmbeddingMetadata

    def encode_chunks(self, chunks: Sequence[ChunkRecord]) -> list[EncodedChunk]: ...

    def encode_query(self, query: str) -> EncodedQuery: ...


def chunk_embedding_text(chunk: ChunkRecord) -> str:
    """Create the versioned source representation used for both vector types."""
    parts: list[str] = []
    if chunk.section_path:
        parts.append("section:\n" + " > ".join(chunk.section_path))
    if chunk.context and chunk.context.strip():
        parts.append("context:\n" + chunk.context.strip())
    if chunk.markdown.strip():
        parts.append("markdown:\n" + chunk.markdown.strip())
    if chunk.structured_table is not None:
        parts.append("structured_table_json:\n" + chunk.structured_table.as_json())
    return "\n\n".join(parts)


class LocalChunkEncoder:
    """Validate a local backend and preserve source chunks alongside both vectors."""

    def __init__(
        self,
        backend: DenseSparseBackend,
        *,
        model: str,
        revision: str,
        dense_dimension: int,
        sparse_dimension: int,
        batch_size: int,
    ) -> None:
        self.backend = backend
        self.batch_size = batch_size
        self.metadata = EmbeddingMetadata(
            provider=backend.provider,
            model=model,
            revision=revision,
            dense_dimension=dense_dimension,
            sparse_dimension=sparse_dimension,
            representation_version=REPRESENTATION_VERSION,
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> LocalChunkEncoder:
        if not settings.embed_enabled:
            raise EncoderDisabled("local embeddings are disabled")
        try:
            backend = BGEM3Backend(
                settings.embed_model_path,
                device=settings.embed_device,
                use_fp16=settings.embed_use_fp16,
                max_length=settings.embed_max_length,
            )
        except BGEModelUnavailable as exc:
            raise EncoderUnavailable(str(exc)) from exc
        return cls(
            backend,
            model=settings.embed_model,
            revision=settings.embed_model_revision,
            dense_dimension=settings.embed_dense_dimension,
            sparse_dimension=settings.embed_sparse_dimension,
            batch_size=settings.embed_batch_size,
        )

    def encode_chunks(self, chunks: Sequence[ChunkRecord]) -> list[EncodedChunk]:
        if not chunks:
            return []
        texts = [chunk_embedding_text(chunk) for chunk in chunks]
        empty = [chunk.chunk_id for chunk, text in zip(chunks, texts, strict=True) if not text]
        if empty:
            raise EncodingError(f"chunks have no embeddable source content: {', '.join(empty)}")
        try:
            batch = self.backend.encode(texts, batch_size=self.batch_size)
        except Exception as exc:
            raise EncodingError(
                f"{self.metadata.provider} failed to encode {len(chunks)} chunks: "
                f"{type(exc).__name__}"
            ) from exc
        if len(batch.dense) != len(chunks) or len(batch.sparse) != len(chunks):
            raise EncodingError("embedding backend changed the batch cardinality")
        return [
            self._encoded(chunk, text, dense, sparse)
            for chunk, text, dense, sparse in zip(
                chunks, texts, batch.dense, batch.sparse, strict=True
            )
        ]

    def encode_query(self, query: str) -> EncodedQuery:
        normalized = query.strip()
        if not normalized:
            raise EncodingError("query must not be empty")
        try:
            batch = self.backend.encode_queries([normalized], batch_size=1)
        except Exception as exc:
            raise EncodingError(
                f"{self.metadata.provider} failed to encode the query: {type(exc).__name__}"
            ) from exc
        if len(batch.dense) != 1 or len(batch.sparse) != 1:
            raise EncodingError("embedding backend returned invalid query cardinality")
        dense, sparse = batch.dense[0], batch.sparse[0]
        return EncodedQuery(
            dense=dense,
            sparse=self._validated_vectors(dense, sparse),
            metadata=self.metadata,
            query_hash=content_hash(normalized),
        )

    def _encoded(
        self,
        chunk: ChunkRecord,
        text: str,
        dense: tuple[float, ...],
        sparse: dict[int, float],
    ) -> EncodedChunk:
        sparse_vector = self._validated_vectors(dense, sparse)
        return EncodedChunk(
            chunk=chunk,
            dense=dense,
            sparse=sparse_vector,
            metadata=self.metadata,
            representation_hash=content_hash(text),
        )

    def _validated_vectors(
        self, dense: tuple[float, ...], sparse: dict[int, float]
    ) -> SparseVector:
        if len(dense) != self.metadata.dense_dimension:
            raise EncodingError(
                f"dense dimension {len(dense)} does not match configured "
                f"{self.metadata.dense_dimension}"
            )
        if any(not math.isfinite(value) for value in dense):
            raise EncodingError("dense vector contains a non-finite value")
        if not any(value != 0 for value in dense):
            raise EncodingError("dense vector is all zero")
        if not sparse:
            raise EncodingError("sparse vector is empty")
        if any(index >= self.metadata.sparse_dimension for index in sparse):
            raise EncodingError("sparse index exceeds the configured dimension")
        ordered = sorted(sparse.items())
        try:
            sparse_vector = SparseVector(
                indices=tuple(index for index, _value in ordered),
                values=tuple(value for _index, value in ordered),
            )
        except ValueError as exc:
            raise EncodingError(str(exc)) from exc
        return sparse_vector
