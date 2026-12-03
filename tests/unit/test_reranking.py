from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unmess.chunking.schema import ChunkRecord, content_hash
from unmess.config import Settings
from unmess.embeddings.encoder import chunk_embedding_text
from unmess.models import BBox
from unmess.retrieval.cross_encoder import SentenceTransformersCrossEncoder
from unmess.retrieval.reranker import LocalReranker
from unmess.retrieval.schema import SearchHit


def _hit(point_id: str, markdown: str, rank: int) -> SearchHit:
    chunk = ChunkRecord(
        chunk_id=point_id,
        kind="text",
        markdown=markdown,
        file_hash="fictional-file",
        page_hashes=(f"page-{rank}",),
        page_numbers=(rank,),
        bboxes=(BBox(page=rank, x0=0.1, y0=0.1, x1=0.9, y1=0.3),),
        section_path=("Synthetic",),
        parser_names=("pymupdf",),
        content_hash=content_hash(markdown),
    )
    return SearchHit(
        point_id=point_id,
        document_id="fictional-doc",
        chunk=chunk,
        score=1 / (60 + rank - 1),
        dense_rank=rank,
        sparse_rank=rank,
        dense_score=1 / rank,
        sparse_score=1 / rank,
        fused_rank=rank,
    )


class FakeBackend:
    provider = "deterministic-test"

    def __init__(self, scores: Sequence[float] | Exception) -> None:
        self.scores = scores
        self.pairs: list[tuple[str, str]] = []
        self.batch_size = 0

    def score(self, pairs: Sequence[tuple[str, str]], *, batch_size: int) -> Sequence[float]:
        self.pairs = list(pairs)
        self.batch_size = batch_size
        if isinstance(self.scores, Exception):
            raise self.scores
        return self.scores


def _reranker(backend: FakeBackend | None, **kwargs: Any) -> LocalReranker:
    return LocalReranker(
        backend,
        enabled=kwargs.pop("enabled", True),
        model="test/reranker",
        revision="test-revision",
        candidate_limit=kwargs.pop("candidate_limit", 2),
        batch_size=kwargs.pop("batch_size", 4),
        **kwargs,
    )


def test_reranking_is_bounded_deterministic_and_preserves_citations() -> None:
    backend = FakeBackend([0.2, 0.9])
    hits = [
        _hit("first", "first passage", 1),
        _hit("second", "answer", 2),
        _hit("tail", "tail", 3),
    ]
    ticks = iter([10.0, 10.025])

    result = _reranker(backend, clock=lambda: next(ticks)).rerank("  fictional query  ", hits)

    assert result.status == "applied"
    assert result.elapsed_ms == pytest.approx(25.0)
    assert result.candidate_count == 2
    assert [hit.point_id for hit in result.hits] == ["second", "first", "tail"]
    assert backend.pairs == [
        ("fictional query", chunk_embedding_text(hits[0].chunk)),
        ("fictional query", chunk_embedding_text(hits[1].chunk)),
    ]
    assert backend.batch_size == 4
    assert result.hits[0].rerank_score == 0.9
    assert result.hits[0].rerank_rank == 1
    assert result.hits[0].fused_rank == 2
    assert result.hits[0].chunk.bboxes[0].page == 2
    assert result.hits[2] is hits[2]


def test_disabled_and_backend_failure_return_the_exact_baseline_order() -> None:
    hits = [_hit("a", "private marker A", 1), _hit("b", "private marker B", 2)]
    disabled_backend = FakeBackend(AssertionError("must not be called"))
    disabled = _reranker(disabled_backend, enabled=False).rerank("query", hits)
    assert disabled.status == "disabled"
    assert disabled.hits == tuple(hits)
    assert disabled.model is None
    assert disabled_backend.pairs == []

    ticks = iter([3.0, 3.01])
    failed = _reranker(
        FakeBackend(RuntimeError("PRIVATE QUERY OR DOCUMENT")), clock=lambda: next(ticks)
    ).rerank("private query", hits)
    assert failed.status == "fallback"
    assert failed.hits == tuple(hits)
    assert failed.failure_code == "backend_error:RuntimeError"
    assert "PRIVATE" not in (failed.failure_code or "")


def test_invalid_scores_fall_back_and_ties_keep_fused_order() -> None:
    hits = [_hit("a", "a", 1), _hit("b", "b", 2)]
    tied = _reranker(FakeBackend([0.5, 0.5])).rerank("query", hits)
    assert [hit.point_id for hit in tied.hits] == ["a", "b"]

    wrong_count = _reranker(FakeBackend([0.5])).rerank("query", hits)
    assert wrong_count.status == "fallback"
    assert wrong_count.failure_code == "backend_error:ValueError"

    nonfinite = _reranker(FakeBackend([0.5, float("nan")])).rerank("query", hits)
    assert nonfinite.status == "fallback"
    assert nonfinite.hits == tuple(hits)


def test_settings_factory_is_off_by_default_and_missing_model_falls_back(tmp_path: Path) -> None:
    disabled = LocalReranker.from_settings(Settings(rerank_model_path=tmp_path / "missing"))
    assert disabled.rerank("query", [_hit("a", "a", 1)]).status == "disabled"

    enabled = LocalReranker.from_settings(
        Settings(rerank_enabled=True, rerank_model_path=tmp_path / "missing")
    )
    result = enabled.rerank("query", [_hit("a", "a", 1)])
    assert result.status == "fallback"
    assert result.failure_code == "model_unavailable"


def test_empty_query_is_rejected_and_empty_results_do_not_call_backend() -> None:
    backend = FakeBackend(AssertionError("must not be called"))
    reranker = _reranker(backend)
    with pytest.raises(ValueError, match="must not be empty"):
        reranker.rerank("  ", [_hit("a", "a", 1)])

    result = reranker.rerank("query", [])
    assert result.status == "applied"
    assert result.hits == ()
    assert result.candidate_count == 0
    assert backend.pairs == []


def test_sentence_transformers_adapter_forces_offline_local_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed: dict[str, Any] = {}

    class FakeCrossEncoder:
        def __init__(self, path: str, **kwargs: Any) -> None:
            observed["path"] = path
            observed["constructor"] = kwargs

        def predict(self, pairs: list[tuple[str, str]], **kwargs: Any) -> list[float]:
            observed["pairs"] = pairs
            observed["predict"] = kwargs
            return [0.75]

    model_path = tmp_path / "reranker"
    model_path.mkdir()
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)
    monkeypatch.setattr(
        "unmess.retrieval.cross_encoder.importlib.import_module",
        lambda _name: SimpleNamespace(CrossEncoder=FakeCrossEncoder),
    )

    backend = SentenceTransformersCrossEncoder(model_path, device="cpu", max_length=512)
    assert backend.score([("query", "passage")], batch_size=2) == [0.75]
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"
    assert observed["path"] == str(model_path.resolve())
    assert observed["constructor"] == {
        "device": "cpu",
        "max_length": 512,
        "local_files_only": True,
        "trust_remote_code": False,
    }
    assert observed["predict"] == {
        "batch_size": 2,
        "show_progress_bar": False,
        "convert_to_numpy": True,
    }
