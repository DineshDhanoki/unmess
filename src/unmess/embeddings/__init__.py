"""Local dense and sparse embedding contracts."""

from unmess.embeddings.encoder import (
    ChunkEncoder,
    EncoderDisabled,
    EncoderUnavailable,
    EncodingError,
    LocalChunkEncoder,
    chunk_embedding_text,
)
from unmess.embeddings.schema import (
    DenseSparseBatch,
    EmbeddingMetadata,
    EncodedChunk,
    EncodedQuery,
    SparseVector,
)

__all__ = [
    "ChunkEncoder",
    "DenseSparseBatch",
    "EmbeddingMetadata",
    "EncodedChunk",
    "EncodedQuery",
    "EncoderDisabled",
    "EncoderUnavailable",
    "EncodingError",
    "LocalChunkEncoder",
    "SparseVector",
    "chunk_embedding_text",
]
