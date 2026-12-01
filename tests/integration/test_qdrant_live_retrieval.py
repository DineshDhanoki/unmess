from __future__ import annotations

import os
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from unmess.chunking.schema import ChunkRecord, content_hash
from unmess.embeddings.schema import (
    EmbeddingMetadata,
    EncodedChunk,
    EncodedQuery,
    SparseVector,
)
from unmess.models import BBox
from unmess.retrieval.qdrant_store import QdrantChunkStore, stable_point_id

pytestmark = pytest.mark.integration


def _chunk(chunk_id: str, text: str, page: int) -> EncodedChunk:
    source = ChunkRecord(
        chunk_id=chunk_id,
        kind="text",
        markdown=text,
        file_hash="synthetic-file",
        page_hashes=(f"synthetic-page-{page}",),
        page_numbers=(page,),
        bboxes=(BBox(page=page, x0=0.1, y0=0.1, x1=0.9, y1=0.4),),
        section_path=("Integration",),
        parser_names=("synthetic",),
        content_hash=content_hash(text),
    )
    return EncodedChunk(
        chunk=source,
        dense=(1.0, 0.0, 0.0) if page == 1 else (0.8, 0.2, 0.0),
        sparse=SparseVector(indices=(page,), values=(1.0,)),
        metadata=METADATA,
        representation_hash=content_hash(f"representation:{text}"),
    )


METADATA = EmbeddingMetadata(
    provider="integration-fixture",
    model="synthetic/model",
    revision="fixture-v1",
    dense_dimension=3,
    sparse_dimension=16,
    representation_version="fixture-v1",
)


def test_live_qdrant_insert_reindex_search_delete_and_citation_round_trip() -> None:
    url = os.environ.get("UNMESS_TEST_QDRANT_URL", "http://localhost:6333")
    client = QdrantClient(url=url, timeout=10)
    client.get_collections()
    collection = f"unmess_integration_{uuid4().hex}"
    store = QdrantChunkStore(
        client,
        collection_name=collection,
        metadata=METADATA,
        candidate_limit=10,
    )
    first = _chunk("first", "Fictional first chunk", 1)
    stale = _chunk("stale", "Fictional stale chunk", 2)
    replacement = _chunk("replacement", "Fictional replacement chunk", 2)
    query = EncodedQuery(
        dense=(1.0, 0.0, 0.0),
        sparse=SparseVector(indices=(1,), values=(1.0,)),
        metadata=METADATA,
        query_hash=content_hash("fictional query"),
    )
    try:
        assert store.replace_document("synthetic-doc", [first, stale]).upserted == 2
        hit = store.hybrid_search(query, document_id="synthetic-doc")[0]
        assert hit.chunk == first.chunk
        assert hit.chunk.bboxes == first.chunk.bboxes

        result = store.replace_document("synthetic-doc", [first, replacement])
        assert result == result.__class__(upserted=2, deleted=1)
        assert client.retrieve(collection, [stable_point_id("synthetic-doc", "stale")]) == []

        assert store.delete_chunks("synthetic-doc", ["first"]) == 1
        assert store.delete_document("synthetic-doc") == 1
        assert client.count(collection, exact=True).count == 0
    finally:
        if client.collection_exists(collection):
            client.delete_collection(collection)
