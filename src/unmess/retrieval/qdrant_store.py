"""Qdrant persistence and transparent dense/sparse RRF retrieval."""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from pydantic import ValidationError
from qdrant_client import QdrantClient
from qdrant_client.http import models

from unmess.config import Settings
from unmess.embeddings.schema import EmbeddingMetadata, EncodedChunk, EncodedQuery, SparseVector
from unmess.retrieval.rrf import reciprocal_rank_fusion
from unmess.retrieval.schema import (
    IndexResult,
    SearchHit,
    StoredChunkPayload,
    StoredEmbedding,
    StoredTable,
)


class RetrievalStoreError(RuntimeError):
    """Base class for explicit persistence/retrieval failures."""


class CollectionSchemaError(RetrievalStoreError):
    """Raised instead of destructively replacing an incompatible collection."""


class EmbeddingMismatchError(RetrievalStoreError):
    """Raised when vectors do not match the store's configured model contract."""


class RetrievalPayloadError(RetrievalStoreError):
    """Raised when stored provenance cannot be validated."""


def stable_point_id(document_id: str, chunk_id: str) -> str:
    identity = json.dumps([document_id, chunk_id], ensure_ascii=False, separators=(",", ":"))
    return str(uuid5(NAMESPACE_URL, f"unmess:{identity}"))


def embedding_signature(metadata: EmbeddingMetadata) -> str:
    serialized = json.dumps(asdict(metadata), sort_keys=True, separators=(",", ":"))
    return sha256(serialized.encode()).hexdigest()


class QdrantChunkStore:
    def __init__(
        self,
        client: QdrantClient,
        *,
        collection_name: str,
        metadata: EmbeddingMetadata,
        dense_vector_name: str = "dense",
        sparse_vector_name: str = "sparse",
        candidate_limit: int = 50,
        default_limit: int = 10,
        rrf_k: int = 60,
    ) -> None:
        if not collection_name.strip():
            raise ValueError("collection name must not be empty")
        if candidate_limit <= 0 or default_limit <= 0 or rrf_k <= 0:
            raise ValueError("retrieval limits and RRF k must be positive")
        self.client = client
        self.collection_name = collection_name
        self.metadata = metadata
        self.dense_vector_name = dense_vector_name
        self.sparse_vector_name = sparse_vector_name
        self.candidate_limit = candidate_limit
        self.default_limit = default_limit
        self.rrf_k = rrf_k
        self.signature = embedding_signature(metadata)

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        metadata: EmbeddingMetadata,
        *,
        client: QdrantClient | None = None,
    ) -> QdrantChunkStore:
        active_client = client or QdrantClient(
            url=str(settings.qdrant_url), timeout=settings.qdrant_timeout_s
        )
        return cls(
            active_client,
            collection_name=settings.qdrant_collection,
            metadata=metadata,
            dense_vector_name=settings.qdrant_dense_vector_name,
            sparse_vector_name=settings.qdrant_sparse_vector_name,
            candidate_limit=settings.retrieval_candidate_limit,
            default_limit=settings.retrieval_default_limit,
            rrf_k=settings.retrieval_rrf_k,
        )

    def ensure_collection(self) -> bool:
        """Create the named-vector schema or validate it without destructive repair."""
        if not self.client.collection_exists(self.collection_name):
            return self.client.create_collection(
                self.collection_name,
                vectors_config={
                    self.dense_vector_name: models.VectorParams(
                        size=self.metadata.dense_dimension,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    self.sparse_vector_name: models.SparseVectorParams(
                        index=models.SparseIndexParams(on_disk=False)
                    )
                },
            )
        info = self.client.get_collection(self.collection_name)
        vectors = info.config.params.vectors
        if not isinstance(vectors, dict):
            raise CollectionSchemaError("collection does not use named dense vectors")
        dense = vectors.get(self.dense_vector_name)
        if dense is None:
            raise CollectionSchemaError(
                f"collection is missing dense vector {self.dense_vector_name!r}"
            )
        if dense.size != self.metadata.dense_dimension or dense.distance != models.Distance.COSINE:
            raise CollectionSchemaError(
                "existing dense vector size/distance does not match configured metadata"
            )
        sparse_vectors = info.config.params.sparse_vectors or {}
        if self.sparse_vector_name not in sparse_vectors:
            raise CollectionSchemaError(
                f"collection is missing sparse vector {self.sparse_vector_name!r}"
            )
        return False

    def replace_document(self, document_id: str, chunks: list[EncodedChunk]) -> IndexResult:
        """Upsert the new document view, then delete point IDs no longer present."""
        if not document_id.strip():
            raise ValueError("document ID must not be empty")
        self.ensure_collection()
        points = [self._point(document_id, chunk) for chunk in chunks]
        new_ids = [str(point.id) for point in points]
        if len(set(new_ids)) != len(new_ids):
            raise RetrievalStoreError("document contains duplicate chunk IDs")
        existing_ids = self._document_point_ids(document_id)
        if points:
            self.client.upsert(self.collection_name, points=points, wait=True)
        stale: list[models.ExtendedPointId] = sorted(existing_ids - set(new_ids))
        if stale:
            self.client.delete(
                self.collection_name,
                points_selector=models.PointIdsList(points=stale),
                wait=True,
            )
        return IndexResult(upserted=len(points), deleted=len(stale))

    def delete_chunks(self, document_id: str, chunk_ids: list[str]) -> int:
        self.ensure_collection()
        point_ids: list[models.ExtendedPointId] = sorted(
            {stable_point_id(document_id, chunk_id) for chunk_id in chunk_ids}
        )
        if not point_ids:
            return 0
        self.client.delete(
            self.collection_name,
            points_selector=models.PointIdsList(points=point_ids),
            wait=True,
        )
        return len(point_ids)

    def delete_document(self, document_id: str) -> int:
        self.ensure_collection()
        point_ids: list[models.ExtendedPointId] = sorted(self._document_point_ids(document_id))
        if not point_ids:
            return 0
        self.client.delete(
            self.collection_name,
            points_selector=models.PointIdsList(points=point_ids),
            wait=True,
        )
        return len(point_ids)

    def hybrid_search(
        self,
        query: EncodedQuery,
        *,
        limit: int | None = None,
        document_id: str | None = None,
    ) -> list[SearchHit]:
        self.ensure_collection()
        self._require_metadata(query.metadata)
        self._validate_vectors(query.dense, query.sparse)
        result_limit = self.default_limit if limit is None else limit
        if result_limit <= 0:
            raise ValueError("search limit must be positive")
        candidate_limit = max(result_limit, self.candidate_limit)
        query_filter = self._filter(document_id=document_id, require_signature=True)
        dense = self.client.query_points(
            self.collection_name,
            query=list(query.dense),
            using=self.dense_vector_name,
            query_filter=query_filter,
            limit=candidate_limit,
            with_payload=True,
        ).points
        sparse = self.client.query_points(
            self.collection_name,
            query=models.SparseVector(
                indices=list(query.sparse.indices), values=list(query.sparse.values)
            ),
            using=self.sparse_vector_name,
            query_filter=query_filter,
            limit=candidate_limit,
            with_payload=True,
        ).points
        dense_by_id = {str(point.id): point for point in dense}
        sparse_by_id = {str(point.id): point for point in sparse}
        fused = reciprocal_rank_fusion(list(dense_by_id), list(sparse_by_id), k=self.rrf_k)[
            :result_limit
        ]
        hits: list[SearchHit] = []
        for rank in fused:
            dense_point = dense_by_id.get(rank.point_id)
            sparse_point = sparse_by_id.get(rank.point_id)
            point = dense_point or sparse_point
            if point is None or point.payload is None:
                raise RetrievalPayloadError("retrieval result is missing its source payload")
            try:
                payload = StoredChunkPayload.model_validate(point.payload)
            except ValidationError as exc:
                raise RetrievalPayloadError(
                    "retrieval result has an invalid source payload"
                ) from exc
            hits.append(
                SearchHit(
                    point_id=rank.point_id,
                    document_id=payload.document_id,
                    chunk=payload.to_chunk(),
                    score=rank.score,
                    dense_rank=rank.dense_rank,
                    sparse_rank=rank.sparse_rank,
                    dense_score=dense_point.score if dense_point is not None else None,
                    sparse_score=sparse_point.score if sparse_point is not None else None,
                    fused_rank=len(hits) + 1,
                )
            )
        return hits

    def _point(self, document_id: str, encoded: EncodedChunk) -> models.PointStruct:
        self._require_metadata(encoded.metadata)
        self._validate_vectors(encoded.dense, encoded.sparse)
        chunk = encoded.chunk
        payload = StoredChunkPayload(
            document_id=document_id,
            chunk_id=chunk.chunk_id,
            kind=chunk.kind,
            markdown=chunk.markdown,
            file_hash=chunk.file_hash,
            page_hashes=list(chunk.page_hashes),
            page_numbers=list(chunk.page_numbers),
            bboxes=list(chunk.bboxes),
            section_path=list(chunk.section_path),
            parser_names=list(chunk.parser_names),
            content_hash=chunk.content_hash,
            structured_table=(
                StoredTable.from_table(chunk.structured_table)
                if chunk.structured_table is not None
                else None
            ),
            context=chunk.context,
            block_ids=list(chunk.block_ids),
            representation_hash=encoded.representation_hash,
            embedding_signature=self.signature,
            embedding=StoredEmbedding.from_metadata(encoded.metadata),
        )
        return models.PointStruct(
            id=stable_point_id(document_id, chunk.chunk_id),
            vector={
                self.dense_vector_name: list(encoded.dense),
                self.sparse_vector_name: models.SparseVector(
                    indices=list(encoded.sparse.indices), values=list(encoded.sparse.values)
                ),
            },
            payload=payload.model_dump(mode="json"),
        )

    def _require_metadata(self, metadata: EmbeddingMetadata) -> None:
        if metadata != self.metadata:
            raise EmbeddingMismatchError(
                "embedding metadata does not match the collection's configured contract"
            )

    def _validate_vectors(self, dense: tuple[float, ...], sparse: SparseVector) -> None:
        if len(dense) != self.metadata.dense_dimension:
            raise EmbeddingMismatchError(
                "dense vector dimension does not match collection metadata"
            )
        if not dense or any(not math.isfinite(value) for value in dense):
            raise EmbeddingMismatchError("dense vector must contain only finite values")
        if not any(value != 0 for value in dense):
            raise EmbeddingMismatchError("dense vector must not be all zero")
        if len(sparse.indices) != len(sparse.values) or not sparse.indices:
            raise EmbeddingMismatchError("sparse vector must contain aligned nonempty values")
        if any(index < 0 or index >= self.metadata.sparse_dimension for index in sparse.indices):
            raise EmbeddingMismatchError("sparse vector index exceeds collection metadata")

    def _filter(self, *, document_id: str | None, require_signature: bool) -> models.Filter:
        conditions: list[models.Condition] = []
        if require_signature:
            conditions.append(
                models.FieldCondition(
                    key="embedding_signature",
                    match=models.MatchValue(value=self.signature),
                )
            )
        if document_id is not None:
            conditions.append(
                models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))
            )
        return models.Filter(must=conditions)

    def _document_point_ids(self, document_id: str) -> set[str]:
        point_ids: set[str] = set()
        offset: Any = None
        while True:
            records, offset = self.client.scroll(
                self.collection_name,
                scroll_filter=self._filter(document_id=document_id, require_signature=False),
                limit=256,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            point_ids.update(str(record.id) for record in records)
            if offset is None:
                return point_ids
