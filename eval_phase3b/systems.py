"""The retrieval systems compared by the Phase 3b benchmark.

Lexical systems (`bm25_fixed`, `bm25_unmess`) need no model. The model systems (`dense`,
`sparse`, `hybrid_rrf`, `hybrid_rerank`) all come from one production-path call: the Qdrant
store searches with a candidate limit at least as large as the pool, so every chunk carries
its dense rank and its sparse rank. Dense-only and sparse-only orderings are read from those
ranks, the hybrid order is the store's RRF order, and reranking is the shipped `LocalReranker`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from time import perf_counter

from qdrant_client import QdrantClient

from eval.baselines.bm25 import rank_bm25, tokens
from eval_phase3b.corpus import PoolChunk, Ranked, naive_ranked
from unmess.embeddings.encoder import ChunkEncoder
from unmess.models import Chunk
from unmess.retrieval.qdrant_store import QdrantChunkStore
from unmess.retrieval.reranker import LocalReranker
from unmess.retrieval.schema import SearchHit

LEXICAL_SYSTEMS = ("bm25_fixed", "bm25_unmess")
MODEL_SYSTEMS = ("dense", "sparse", "hybrid_rrf", "hybrid_rerank")
ALL_SYSTEMS = (*LEXICAL_SYSTEMS, *MODEL_SYSTEMS)


class Bm25System:
    """BM25 over a fixed chunk list; chunks sharing no query term are not retrieved."""

    def __init__(self, name: str, chunks: Sequence[Chunk], by_id: dict[str, Ranked]) -> None:
        self.name = name
        self._chunks = list(chunks)
        self._by_id = by_id
        self._tokens = {chunk.id: set(tokens(chunk.text)) for chunk in self._chunks}

    def rank(self, query: str, limit: int) -> list[Ranked]:
        wanted = set(tokens(query))
        ordered = rank_bm25(query, self._chunks)
        hits = [chunk for chunk in ordered if wanted & self._tokens[chunk.id]]
        return [self._by_id[chunk.id] for chunk in hits[:limit]]


def _pool_to_chunk(item: PoolChunk) -> Chunk:
    record = item.record
    chunk_id = f"{item.document_id}:{record.chunk_id}"
    return Chunk(
        id=chunk_id,
        doc_id=item.document_id,
        text=record.markdown,
        page_numbers=list(record.page_numbers),
        bboxes=list(record.bboxes),
        parser_used="pymupdf",
        quality_score=1.0,
        content_hash=hashlib.sha256(record.markdown.encode()).hexdigest(),
    )


def build_lexical_systems(
    pool: Sequence[PoolChunk], naive: Sequence[Chunk]
) -> dict[str, Bm25System]:
    unmess_chunks = [_pool_to_chunk(item) for item in pool]
    unmess_index = {
        chunk.id: Ranked(
            document_id=chunk.doc_id,
            chunk_id=chunk.id,
            text=chunk.text,
            page_numbers=tuple(chunk.page_numbers),
            bboxes=tuple(chunk.bboxes),
        )
        for chunk in unmess_chunks
    }
    naive_index = {chunk.id: naive_ranked(chunk) for chunk in naive}
    return {
        "bm25_fixed": Bm25System("bm25_fixed", naive, naive_index),
        "bm25_unmess": Bm25System("bm25_unmess", unmess_chunks, unmess_index),
    }


@dataclass(frozen=True)
class ModelSearch:
    rankings: dict[str, list[Ranked]]
    encode_ms: float
    search_ms: float
    rerank_ms: float
    rerank_status: str
    rerank_failure: str | None = None


@dataclass
class ModelSuite:
    """Dense, sparse, hybrid, and reranked retrieval through the real Qdrant store."""

    encoder: ChunkEncoder
    store: QdrantChunkStore
    reranker: LocalReranker
    pool_size: int
    indexed_chunks: int = 0
    rerank_statuses: dict[str, int] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        client: QdrantClient,
        *,
        collection: str,
        encoder: ChunkEncoder,
        reranker: LocalReranker,
        pool_size: int,
        rrf_k: int,
        dense_name: str = "dense",
        sparse_name: str = "sparse",
    ) -> ModelSuite:
        if pool_size <= 0:
            raise ValueError("pool size must be positive")
        if client.collection_exists(collection):
            if not collection.startswith("unmess_phase3b_"):
                raise ValueError("refusing to recreate a non-benchmark collection")
            client.delete_collection(collection)
        store = QdrantChunkStore(
            client,
            collection_name=collection,
            metadata=encoder.metadata,
            dense_vector_name=dense_name,
            sparse_vector_name=sparse_name,
            candidate_limit=pool_size,
            default_limit=pool_size,
            rrf_k=rrf_k,
        )
        return cls(encoder=encoder, store=store, reranker=reranker, pool_size=pool_size)

    def index(self, pool: Sequence[PoolChunk]) -> None:
        by_document: dict[str, list[PoolChunk]] = {}
        for item in pool:
            by_document.setdefault(item.document_id, []).append(item)
        for document_id, items in by_document.items():
            encoded = self.encoder.encode_chunks([item.record for item in items])
            self.store.replace_document(document_id, encoded)
            self.indexed_chunks += len(encoded)

    def search(self, query: str) -> ModelSearch:
        started = perf_counter()
        encoded_query = self.encoder.encode_query(query)
        encode_ms = (perf_counter() - started) * 1000
        started = perf_counter()
        fused = self.store.hybrid_search(encoded_query, limit=self.pool_size)
        search_ms = (perf_counter() - started) * 1000
        reranked = self.reranker.rerank(query, fused)
        status = reranked.status
        self.rerank_statuses[status] = self.rerank_statuses.get(status, 0) + 1
        dense = sorted(
            (hit for hit in fused if hit.dense_rank is not None),
            key=lambda hit: (hit.dense_rank or 0, hit.point_id),
        )
        sparse = sorted(
            (hit for hit in fused if hit.sparse_rank is not None),
            key=lambda hit: (hit.sparse_rank or 0, hit.point_id),
        )
        rankings = {
            "dense": [_ranked(hit) for hit in dense],
            "sparse": [_ranked(hit) for hit in sparse],
            "hybrid_rrf": [_ranked(hit) for hit in fused],
        }
        if status == "applied":
            rankings["hybrid_rerank"] = [_ranked(hit) for hit in reranked.hits]
        return ModelSearch(
            rankings=rankings,
            encode_ms=encode_ms,
            search_ms=search_ms,
            rerank_ms=reranked.elapsed_ms,
            rerank_status=status,
            rerank_failure=reranked.failure_code,
        )


def _ranked(hit: SearchHit) -> Ranked:
    return Ranked(
        document_id=hit.document_id,
        chunk_id=hit.chunk.chunk_id,
        text=hit.chunk.markdown,
        page_numbers=hit.chunk.page_numbers,
        bboxes=hit.chunk.bboxes,
    )
