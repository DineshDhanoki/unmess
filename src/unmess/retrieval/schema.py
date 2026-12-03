"""Validated Qdrant payload and hybrid-search result contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from unmess.chunking.schema import ChunkKind, ChunkRecord, StructuredTable
from unmess.embeddings.schema import EmbeddingMetadata
from unmess.models import BBox


class PayloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StoredTable(PayloadModel):
    columns: list[str]
    rows: list[list[str]]
    row_indices: list[int]
    source_table_ids: list[str]

    @classmethod
    def from_table(cls, table: StructuredTable) -> StoredTable:
        return cls(
            columns=list(table.columns),
            rows=[list(row) for row in table.rows],
            row_indices=list(table.row_indices),
            source_table_ids=list(table.source_table_ids),
        )

    def to_table(self) -> StructuredTable:
        return StructuredTable(
            columns=tuple(self.columns),
            rows=tuple(tuple(row) for row in self.rows),
            row_indices=tuple(self.row_indices),
            source_table_ids=tuple(self.source_table_ids),
        )


class StoredEmbedding(PayloadModel):
    provider: str
    model: str
    revision: str
    dense_dimension: int
    sparse_dimension: int
    representation_version: str

    @classmethod
    def from_metadata(cls, metadata: EmbeddingMetadata) -> StoredEmbedding:
        return cls(**metadata.__dict__)


class StoredChunkPayload(PayloadModel):
    schema_version: Literal["1"] = "1"
    document_id: str
    chunk_id: str
    kind: ChunkKind
    markdown: str
    file_hash: str
    page_hashes: list[str]
    page_numbers: list[int]
    bboxes: list[BBox]
    section_path: list[str]
    parser_names: list[str]
    content_hash: str
    structured_table: StoredTable | None = None
    context: str | None = None
    block_ids: list[str]
    representation_hash: str
    embedding_signature: str
    embedding: StoredEmbedding

    def to_chunk(self) -> ChunkRecord:
        return ChunkRecord(
            chunk_id=self.chunk_id,
            kind=self.kind,
            markdown=self.markdown,
            file_hash=self.file_hash,
            page_hashes=tuple(self.page_hashes),
            page_numbers=tuple(self.page_numbers),
            bboxes=tuple(self.bboxes),
            section_path=tuple(self.section_path),
            parser_names=tuple(self.parser_names),
            content_hash=self.content_hash,
            structured_table=(
                self.structured_table.to_table() if self.structured_table is not None else None
            ),
            context=self.context,
            block_ids=tuple(self.block_ids),
        )


@dataclass(frozen=True)
class IndexResult:
    upserted: int
    deleted: int


@dataclass(frozen=True)
class SearchHit:
    point_id: str
    document_id: str
    chunk: ChunkRecord
    score: float
    dense_rank: int | None
    sparse_rank: int | None
    dense_score: float | None
    sparse_score: float | None
    fused_rank: int | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None
