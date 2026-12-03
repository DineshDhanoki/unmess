from __future__ import annotations

from dataclasses import replace

import pytest
from qdrant_client import QdrantClient
from qdrant_client.http import models

from unmess.chunking.schema import ChunkRecord, StructuredTable, content_hash
from unmess.embeddings.schema import (
    EmbeddingMetadata,
    EncodedChunk,
    EncodedQuery,
    SparseVector,
)
from unmess.models import BBox
from unmess.retrieval.qdrant_store import (
    CollectionSchemaError,
    EmbeddingMismatchError,
    QdrantChunkStore,
    stable_point_id,
)
from unmess.retrieval.rrf import reciprocal_rank_fusion

METADATA = EmbeddingMetadata(
    provider="deterministic-test",
    model="test/model",
    revision="revision-1",
    dense_dimension=3,
    sparse_dimension=16,
    representation_version="test-v1",
)


def _chunk(chunk_id: str, text: str, page: int = 1, *, table: bool = False) -> ChunkRecord:
    structured = (
        StructuredTable(
            columns=("Item", "Amount"),
            rows=((text, "100"),),
            row_indices=(0,),
            source_table_ids=(f"source-{chunk_id}",),
        )
        if table
        else None
    )
    markdown = f"| Item | Amount |\n|---|---:|\n| {text} | 100 |" if table else text
    return ChunkRecord(
        chunk_id=chunk_id,
        kind="table" if table else "text",
        markdown=markdown,
        file_hash="file-hash",
        page_hashes=(f"page-{page}",),
        page_numbers=(page,),
        bboxes=(BBox(page=page, x0=0.1, y0=0.1, x1=0.9, y1=0.8),),
        section_path=("Synthetic",),
        parser_names=("pymupdf",),
        content_hash=content_hash(markdown + (structured.as_json() if structured else "")),
        structured_table=structured,
        block_ids=(f"block-{chunk_id}",),
    )


def _encoded(
    chunk_id: str,
    text: str,
    dense: tuple[float, float, float],
    sparse_index: int,
    *,
    page: int = 1,
    table: bool = False,
    metadata: EmbeddingMetadata = METADATA,
) -> EncodedChunk:
    return EncodedChunk(
        chunk=_chunk(chunk_id, text, page, table=table),
        dense=dense,
        sparse=SparseVector(indices=(sparse_index,), values=(1.0,)),
        metadata=metadata,
        representation_hash=content_hash(f"representation:{text}"),
    )


def _query() -> EncodedQuery:
    return EncodedQuery(
        dense=(1.0, 0.0, 0.0),
        sparse=SparseVector(indices=(2,), values=(1.0,)),
        metadata=METADATA,
        query_hash=content_hash("synthetic query"),
    )


def _store(client: QdrantClient | None = None) -> QdrantChunkStore:
    return QdrantChunkStore(
        client or QdrantClient(":memory:"),
        collection_name="chunks",
        metadata=METADATA,
        candidate_limit=10,
        default_limit=5,
        rrf_k=60,
    )


def test_collection_schema_is_reproducible_and_mismatch_is_not_recreated() -> None:
    client = QdrantClient(":memory:")
    store = _store(client)
    assert store.ensure_collection()
    assert not store.ensure_collection()
    info = client.get_collection("chunks")
    vectors = info.config.params.vectors
    assert isinstance(vectors, dict)
    assert vectors["dense"].size == 3
    assert vectors["dense"].distance == models.Distance.COSINE
    assert "sparse" in (info.config.params.sparse_vectors or {})

    client.create_collection(
        "wrong",
        vectors_config={"dense": models.VectorParams(size=2, distance=models.Distance.COSINE)},
        sparse_vectors_config={"sparse": models.SparseVectorParams()},
    )
    wrong = QdrantChunkStore(client, collection_name="wrong", metadata=METADATA)
    with pytest.raises(CollectionSchemaError, match="size/distance"):
        wrong.ensure_collection()
    assert client.get_collection("wrong").points_count == 0


def test_hybrid_search_fuses_ranks_and_round_trips_table_citations() -> None:
    store = _store()
    dense_first = _encoded("a", "dense first", (1.0, 0.0, 0.0), 1)
    sparse_first = _encoded("b", "sparse first", (0.9, 0.1, 0.0), 2, page=2, table=True)
    assert store.replace_document("doc-1", [dense_first, sparse_first]).upserted == 2

    hits = store.hybrid_search(_query(), limit=2, document_id="doc-1")

    assert [hit.chunk.chunk_id for hit in hits] == ["b", "a"]
    assert hits[0].dense_rank == 2
    assert hits[0].sparse_rank == 1
    assert hits[0].fused_rank == 1
    assert hits[0].document_id == "doc-1"
    assert hits[0].chunk == sparse_first.chunk
    assert hits[0].chunk.structured_table is not None
    assert hits[0].chunk.bboxes[0].page == 2
    assert hits[0].point_id == stable_point_id("doc-1", "b")


def test_replace_removes_stale_points_and_delete_is_document_scoped() -> None:
    client = QdrantClient(":memory:")
    store = _store(client)
    first = _encoded("a", "first", (1.0, 0.0, 0.0), 1)
    stale = _encoded("b", "stale", (0.0, 1.0, 0.0), 2)
    other = _encoded("a", "other document", (1.0, 0.0, 0.0), 1)
    store.replace_document("doc-1", [first, stale])
    store.replace_document("doc-2", [other])

    replacement = _encoded("c", "replacement", (0.0, 0.0, 1.0), 3)
    result = store.replace_document("doc-1", [first, replacement])
    assert result.deleted == 1
    assert client.retrieve("chunks", [stable_point_id("doc-1", "b")]) == []
    assert client.retrieve("chunks", [stable_point_id("doc-2", "a")])

    assert store.delete_chunks("doc-1", ["a"]) == 1
    assert store.delete_document("doc-1") == 1
    assert store.delete_document("doc-1") == 0
    assert client.count("chunks", exact=True).count == 1


def test_model_revision_filter_excludes_stale_embeddings() -> None:
    client = QdrantClient(":memory:")
    current = _store(client)
    old_metadata = replace(METADATA, revision="old-revision")
    old_store = QdrantChunkStore(client, collection_name="chunks", metadata=old_metadata)
    current.replace_document("current", [_encoded("a", "current", (1.0, 0.0, 0.0), 2)])
    old_store.replace_document(
        "old",
        [_encoded("a", "old", (1.0, 0.0, 0.0), 2, metadata=old_metadata)],
    )

    hits = current.hybrid_search(_query())
    assert [hit.chunk.markdown for hit in hits] == ["current"]

    with pytest.raises(EmbeddingMismatchError):
        current.replace_document(
            "wrong",
            [_encoded("x", "wrong", (1.0, 0.0, 0.0), 2, metadata=old_metadata)],
        )

    malformed = replace(
        _encoded("bad", "bad", (1.0, 0.0, 0.0), 2),
        dense=(1.0, 0.0),
    )
    with pytest.raises(EmbeddingMismatchError, match="dense vector dimension"):
        current.replace_document("bad", [malformed])


def test_rrf_is_score_scale_independent_and_deterministic() -> None:
    fused = reciprocal_rank_fusion(["dense-only", "both"], ["sparse-only", "both"], k=60)

    assert [item.point_id for item in fused] == ["both", "dense-only", "sparse-only"]
    assert fused[0].dense_rank == 2
    assert fused[0].sparse_rank == 2
    assert fused[1].score == fused[2].score
    with pytest.raises(ValueError, match="positive"):
        reciprocal_rank_fusion([], [], k=0)


def test_point_identity_is_stable_and_document_scoped() -> None:
    assert stable_point_id("doc", "chunk") == stable_point_id("doc", "chunk")
    assert stable_point_id("doc-a", "chunk") != stable_point_id("doc-b", "chunk")
