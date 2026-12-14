from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any

import pytest
from qdrant_client import QdrantClient

from eval_phase3b import run_dev
from eval_phase3b.corpus import Ranked, build_corpus
from eval_phase3b.grounding import answer_boxes
from eval_phase3b.queries import in_scope_dev_documents, load_queries
from eval_phase3b.systems import ALL_SYSTEMS, ModelSuite
from unmess.config import Settings
from unmess.embeddings.encoder import LocalChunkEncoder
from unmess.embeddings.schema import DenseSparseBatch
from unmess.retrieval.reranker import LocalReranker

DENSE_DIM = 64
SPARSE_DIM = 4096


def _terms(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _slot(term: str, size: int) -> int:
    return int.from_bytes(hashlib.sha256(term.encode()).digest()[:4], "big") % size


class HashingBackend:
    """Deterministic bag-of-words stand-in for BGE-M3 (no weights, no network)."""

    provider = "hashing-test"

    def _one(self, text: str) -> tuple[tuple[float, ...], dict[int, float]]:
        dense = [0.0] * DENSE_DIM
        sparse: dict[int, float] = {}
        for term in _terms(text):
            dense[_slot(term, DENSE_DIM)] += 1.0
            index = _slot(term, SPARSE_DIM)
            sparse[index] = sparse.get(index, 0.0) + 1.0
        norm = math.sqrt(sum(v * v for v in dense)) or 1.0
        return tuple(v / norm for v in dense), sparse

    def _batch(self, texts: Sequence[str]) -> DenseSparseBatch:
        pairs = [self._one(text) for text in texts]
        return DenseSparseBatch(dense=tuple(p[0] for p in pairs), sparse=tuple(p[1] for p in pairs))

    def encode(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        return self._batch(texts)

    def encode_queries(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        return self._batch(texts)


class OverlapScorer:
    def score(self, pairs: Sequence[tuple[str, str]], *, batch_size: int) -> Sequence[float]:
        return [float(len(set(_terms(q)) & set(_terms(d)))) for q, d in pairs]


class BrokenScorer:
    def score(self, pairs: Sequence[tuple[str, str]], *, batch_size: int) -> Sequence[float]:
        raise RuntimeError("boom")


def _encoder() -> LocalChunkEncoder:
    return LocalChunkEncoder(
        HashingBackend(),
        model="hashing/test",
        revision="r1",
        dense_dimension=DENSE_DIM,
        sparse_dimension=SPARSE_DIM,
        batch_size=8,
    )


def _reranker(backend: Any) -> LocalReranker:
    return LocalReranker(
        backend,
        enabled=True,
        model="overlap/test",
        revision="r1",
        candidate_limit=20,
        batch_size=8,
        unavailable_reason=None if backend else "model_unavailable",
    )


def test_corpus_every_in_scope_document_yields_chunks() -> None:
    corpus = build_corpus(in_scope_dev_documents())
    assert len(corpus.document_ids) == 27
    assert all(corpus.chunks_for(doc_id) for doc_id in corpus.document_ids)
    assert min(len(corpus.chunks_for(doc_id)) for doc_id in corpus.document_ids) >= 2
    assert corpus.naive_chunks


def test_wrong_chunk_in_correct_document_gets_document_credit_only() -> None:
    query = load_queries()[0]
    wrong = Ranked(
        document_id=query.document_id,
        chunk_id="wrong-region",
        text="unrelated nearby content",
        page_numbers=query.answering_pages,
        bboxes=tuple(answer_boxes(query)),
    )
    grade = run_dev._grade(query, [wrong])
    assert grade["document_recall@1"] == 1.0
    assert grade["recall@1"] == 0.0
    assert grade["citation_correct@1"] == 0.0


def test_full_pipeline_with_fake_models_reports_every_system() -> None:
    report = run_dev.evaluate(
        client=QdrantClient(":memory:"),
        encoder=_encoder(),
        reranker=_reranker(OverlapScorer()),
    )
    assert set(report["systems"]) == set(ALL_SYSTEMS)
    for name, system in report["systems"].items():
        assert system["status"] == "evaluated", name
        assert system["hard"]["queries"] == 256
        assert system["overall"]["queries"] == 378
        assert system["latency_scope"]
    assert report["pool"]["min_chunks_per_document"] >= 2
    assert report["config"]["runtime"]["git_revision"]
    assert set(report["criteria"]) >= {
        "C1_chunking_not_worse_than_fixed",
        "C2_hybrid_beats_bm25",
        "C5_top1_citation_floor",
    }
    assert "hybrid_rerank" in run_dev.markdown(report)


def test_reranker_fallback_marks_rerank_unavailable_not_zero() -> None:
    report = run_dev.evaluate(
        client=QdrantClient(":memory:"),
        encoder=_encoder(),
        reranker=_reranker(BrokenScorer()),
    )
    rerank = report["systems"]["hybrid_rerank"]
    assert rerank["status"] == "unavailable"
    assert report["systems"]["hybrid_rrf"]["status"] == "evaluated"
    assert report["criteria"]["C4_rerank_improves_mrr"]["status"] == "NOT_EVALUATED"


def test_missing_encoder_reports_models_unavailable() -> None:
    corpus = build_corpus(in_scope_dev_documents())

    class DownClient(QdrantClient):
        def get_collections(self, **kwargs: Any) -> Any:
            raise ConnectionError("down")

    setup = run_dev.prepare_models(
        corpus,
        Settings(),
        client=DownClient(":memory:"),
        encoder=_encoder(),
        reranker=_reranker(None),
    )
    assert setup.suite is None
    assert setup.reason is not None and setup.reason.startswith("qdrant_unreachable")


def test_suite_refuses_to_recreate_a_non_benchmark_collection() -> None:
    client = QdrantClient(":memory:")
    suite = ModelSuite.create(
        client,
        collection="unmess_phase3b_x",
        encoder=_encoder(),
        reranker=_reranker(None),
        pool_size=5,
        rrf_k=60,
    )
    assert suite.pool_size == 5
    client.create_collection("production_chunks", vectors_config={})
    with pytest.raises(ValueError, match="non-benchmark"):
        ModelSuite.create(
            client,
            collection="production_chunks",
            encoder=_encoder(),
            reranker=_reranker(None),
            pool_size=5,
            rrf_k=60,
        )


def test_criteria_logic_pass_fail_and_not_evaluated() -> None:
    def system(recall3: float, mrr: float = 0.5, citation: float = 0.95) -> dict[str, Any]:
        return {
            "status": "evaluated",
            "hard": {"recall@3": recall3, "mrr@10": mrr, "citation_correct@1": citation},
        }

    unavailable = {"status": "unavailable", "reason": "x"}
    base = {
        "bm25_fixed": system(0.4),
        "bm25_unmess": system(0.6),
        "dense": unavailable,
        "sparse": unavailable,
        "hybrid_rrf": unavailable,
        "hybrid_rerank": unavailable,
    }
    verdicts = run_dev.evaluate_criteria(base)
    assert verdicts["C1_chunking_not_worse_than_fixed"]["status"] == "PASS"
    assert verdicts["C2_hybrid_beats_bm25"]["status"] == "NOT_EVALUATED"

    full = {
        **base,
        "dense": system(0.7),
        "sparse": system(0.8),
        "hybrid_rrf": system(0.9, mrr=0.6),
        "hybrid_rerank": system(0.9, mrr=0.7, citation=0.5),
    }
    verdicts = run_dev.evaluate_criteria(full)
    assert verdicts["C2_hybrid_beats_bm25"]["status"] == "PASS"
    assert verdicts["C3_hybrid_not_worse_than_components"]["status"] == "PASS"
    assert verdicts["C4_rerank_improves_mrr"]["status"] == "PASS"
    assert verdicts["C5_top1_citation_floor"]["status"] == "FAIL"

    worse = {**full, "hybrid_rrf": system(0.62), "bm25_unmess": system(0.6)}
    assert run_dev.evaluate_criteria(worse)["C2_hybrid_beats_bm25"]["status"] == "FAIL"
