"""Bounded optional reranking with an explicit baseline fallback."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from time import perf_counter
from typing import Literal, Protocol

from unmess.config import Settings
from unmess.embeddings.encoder import chunk_embedding_text
from unmess.retrieval.cross_encoder import (
    CrossEncoderModelUnavailable,
    SentenceTransformersCrossEncoder,
)
from unmess.retrieval.schema import SearchHit


class RerankerBackend(Protocol):
    provider: str

    def score(self, pairs: Sequence[tuple[str, str]], *, batch_size: int) -> Sequence[float]: ...


RerankStatus = Literal["disabled", "applied", "fallback"]


@dataclass(frozen=True)
class RerankResult:
    hits: tuple[SearchHit, ...]
    status: RerankStatus
    elapsed_ms: float
    candidate_count: int
    model: str | None
    revision: str | None
    failure_code: str | None = None


class LocalReranker:
    """Rerank only the bounded fused prefix and retain its original rank metadata."""

    def __init__(
        self,
        backend: RerankerBackend | None,
        *,
        enabled: bool,
        model: str,
        revision: str,
        candidate_limit: int,
        batch_size: int,
        unavailable_reason: str | None = None,
        clock: Callable[[], float] = perf_counter,
    ) -> None:
        if candidate_limit <= 0 or batch_size <= 0:
            raise ValueError("reranker candidate limit and batch size must be positive")
        self.backend = backend
        self.enabled = enabled
        self.model = model
        self.revision = revision
        self.candidate_limit = candidate_limit
        self.batch_size = batch_size
        self.unavailable_reason = unavailable_reason
        self.clock = clock

    @classmethod
    def from_settings(cls, settings: Settings) -> LocalReranker:
        if not settings.rerank_enabled:
            return cls(
                None,
                enabled=False,
                model=settings.rerank_model,
                revision=settings.rerank_model_revision,
                candidate_limit=settings.rerank_candidate_limit,
                batch_size=settings.rerank_batch_size,
            )
        try:
            backend: RerankerBackend | None = SentenceTransformersCrossEncoder(
                settings.rerank_model_path,
                device=settings.rerank_device,
                max_length=settings.rerank_max_length,
            )
            unavailable_reason = None
        except CrossEncoderModelUnavailable:
            backend = None
            unavailable_reason = "model_unavailable"
        return cls(
            backend,
            enabled=True,
            model=settings.rerank_model,
            revision=settings.rerank_model_revision,
            candidate_limit=settings.rerank_candidate_limit,
            batch_size=settings.rerank_batch_size,
            unavailable_reason=unavailable_reason,
        )

    def rerank(self, query: str, hits: Sequence[SearchHit]) -> RerankResult:
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("rerank query must not be empty")
        baseline = tuple(hits)
        candidate_count = min(len(baseline), self.candidate_limit)
        if not self.enabled:
            return self._result(baseline, "disabled", 0.0, candidate_count)
        if not baseline:
            return self._result(baseline, "applied", 0.0, 0)
        if self.backend is None:
            return self._result(
                baseline,
                "fallback",
                0.0,
                candidate_count,
                self.unavailable_reason or "model_unavailable",
            )

        candidates = baseline[:candidate_count]
        pairs = [(normalized_query, chunk_embedding_text(hit.chunk)) for hit in candidates]
        started = self.clock()
        try:
            raw_scores = self.backend.score(pairs, batch_size=self.batch_size)
            scores = tuple(float(score) for score in raw_scores)
            if len(scores) != candidate_count:
                raise ValueError("reranker changed candidate cardinality")
            if any(not math.isfinite(score) for score in scores):
                raise ValueError("reranker returned a non-finite score")
        except Exception as exc:
            elapsed_ms = max(0.0, (self.clock() - started) * 1000)
            return self._result(
                baseline,
                "fallback",
                elapsed_ms,
                candidate_count,
                f"backend_error:{type(exc).__name__}",
            )
        elapsed_ms = max(0.0, (self.clock() - started) * 1000)
        scored = sorted(
            enumerate(zip(candidates, scores, strict=True), start=1),
            key=lambda item: (-item[1][1], item[0], item[1][0].point_id),
        )
        reranked = tuple(
            replace(
                hit,
                fused_rank=hit.fused_rank or original_rank,
                rerank_score=score,
                rerank_rank=rerank_rank,
            )
            for rerank_rank, (original_rank, (hit, score)) in enumerate(scored, start=1)
        )
        return self._result(
            reranked + baseline[candidate_count:],
            "applied",
            elapsed_ms,
            candidate_count,
        )

    def _result(
        self,
        hits: tuple[SearchHit, ...],
        status: RerankStatus,
        elapsed_ms: float,
        candidate_count: int,
        failure_code: str | None = None,
    ) -> RerankResult:
        return RerankResult(
            hits=hits,
            status=status,
            elapsed_ms=elapsed_ms,
            candidate_count=candidate_count,
            model=self.model if self.enabled else None,
            revision=self.revision if self.enabled else None,
            failure_code=failure_code,
        )
