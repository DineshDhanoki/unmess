from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unmess.chunking.schema import ChunkRecord, StructuredTable, content_hash
from unmess.config import Settings
from unmess.embeddings.bge_m3 import BGEM3Backend
from unmess.embeddings.encoder import (
    EncoderDisabled,
    EncoderUnavailable,
    EncodingError,
    LocalChunkEncoder,
    chunk_embedding_text,
)
from unmess.embeddings.schema import DenseSparseBatch
from unmess.models import BBox


def _text_chunk(markdown: str = "Fictional invoice total INR 10,000") -> ChunkRecord:
    return ChunkRecord(
        chunk_id="text-1",
        kind="text",
        markdown=markdown,
        file_hash="file-hash",
        page_hashes=("page-hash",),
        page_numbers=(1,),
        bboxes=(BBox(page=1, x0=0.1, y0=0.1, x1=0.9, y1=0.3),),
        section_path=("Invoice", "Totals"),
        parser_names=("pymupdf",),
        content_hash=content_hash(markdown),
        context="A fictional invoice summary.",
    )


def _table_chunk() -> ChunkRecord:
    table = StructuredTable(
        columns=("Item", "Amount"),
        rows=(("Synthetic service", "10000"),),
        row_indices=(0,),
        source_table_ids=("table-1",),
    )
    markdown = "| Item | Amount |\n|---|---:|\n| Synthetic service | 10000 |"
    return ChunkRecord(
        chunk_id="table-1",
        kind="table",
        markdown=markdown,
        file_hash="file-hash",
        page_hashes=("page-hash",),
        page_numbers=(1,),
        bboxes=(BBox(page=1, x0=0.1, y0=0.3, x1=0.9, y1=0.8),),
        section_path=("Line items",),
        parser_names=("docling",),
        content_hash=content_hash(markdown + table.as_json()),
        structured_table=table,
    )


class FakeBackend:
    provider = "deterministic-test"

    def __init__(self, batch: DenseSparseBatch | None = None) -> None:
        self.batch = batch
        self.texts: list[str] = []
        self.batch_size = 0
        self.query_calls = 0

    def encode(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        self.texts = list(texts)
        self.batch_size = batch_size
        if self.batch is not None:
            return self.batch
        return DenseSparseBatch(
            dense=tuple((0.1, 0.2, 0.3) for _text in texts),
            sparse=tuple({12: 0.4, 3: 0.8} for _text in texts),
        )

    def encode_queries(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
        self.query_calls += 1
        return self.encode(texts, batch_size=batch_size)


def _encoder(backend: FakeBackend) -> LocalChunkEncoder:
    return LocalChunkEncoder(
        backend,
        model="test/model",
        revision="revision-sha",
        dense_dimension=3,
        sparse_dimension=32,
        batch_size=4,
    )


def test_encoder_preserves_provenance_and_records_reproducibility_metadata() -> None:
    backend = FakeBackend()
    chunk = _text_chunk()
    encoded = _encoder(backend).encode_chunks([chunk])[0]

    assert encoded.chunk is chunk
    assert encoded.chunk.page_numbers == (1,)
    assert encoded.dense == (0.1, 0.2, 0.3)
    assert encoded.sparse.indices == (3, 12)
    assert encoded.sparse.values == (0.8, 0.4)
    assert encoded.metadata.model == "test/model"
    assert encoded.metadata.revision == "revision-sha"
    assert encoded.metadata.dense_dimension == 3
    assert encoded.metadata.sparse_dimension == 32
    assert encoded.metadata.representation_version == "chunk-markdown-table-json-v1"
    assert encoded.representation_hash == content_hash(backend.texts[0])
    assert backend.batch_size == 4


def test_table_representation_contains_markdown_and_canonical_json() -> None:
    chunk = _table_chunk()
    text = chunk_embedding_text(chunk)

    assert chunk.structured_table is not None
    assert "markdown:\n| Item | Amount |" in text
    assert "structured_table_json:\n" + chunk.structured_table.as_json() in text
    assert '"source_table_ids": ["table-1"]' in text


def test_query_uses_validated_query_specific_backend_path() -> None:
    backend = FakeBackend()
    encoded = _encoder(backend).encode_query("  fictional total  ")

    assert backend.texts == ["fictional total"]
    assert backend.batch_size == 1
    assert backend.query_calls == 1
    assert encoded.dense == (0.1, 0.2, 0.3)
    assert encoded.sparse.indices == (3, 12)
    assert encoded.metadata.model == "test/model"

    with pytest.raises(EncodingError, match="query must not be empty"):
        _encoder(backend).encode_query("  ")


def test_empty_content_and_invalid_backend_output_fail_explicitly() -> None:
    empty = replace(_text_chunk(""), section_path=(), context=None)
    with pytest.raises(EncodingError, match="text-1"):
        _encoder(FakeBackend()).encode_chunks([empty])

    wrong_dense = FakeBackend(DenseSparseBatch(dense=((0.1,),), sparse=({1: 0.2},)))
    with pytest.raises(EncodingError, match="dense dimension"):
        _encoder(wrong_dense).encode_chunks([_text_chunk()])

    nonfinite = FakeBackend(DenseSparseBatch(dense=((0.1, float("nan"), 0.3),), sparse=({1: 0.2},)))
    with pytest.raises(EncodingError, match="non-finite"):
        _encoder(nonfinite).encode_chunks([_text_chunk()])

    invalid_sparse = FakeBackend(DenseSparseBatch(dense=((0.1, 0.2, 0.3),), sparse=({32: 0.2},)))
    with pytest.raises(EncodingError, match="sparse index"):
        _encoder(invalid_sparse).encode_chunks([_text_chunk()])

    zero_dense = FakeBackend(DenseSparseBatch(dense=((0.0, 0.0, 0.0),), sparse=({1: 0.2},)))
    with pytest.raises(EncodingError, match="all zero"):
        _encoder(zero_dense).encode_chunks([_text_chunk()])

    empty_sparse = FakeBackend(DenseSparseBatch(dense=((0.1, 0.2, 0.3),), sparse=({},)))
    with pytest.raises(EncodingError, match="sparse vector is empty"):
        _encoder(empty_sparse).encode_chunks([_text_chunk()])


def test_backend_failure_does_not_echo_document_content() -> None:
    class BrokenBackend(FakeBackend):
        def encode(self, texts: Sequence[str], *, batch_size: int) -> DenseSparseBatch:
            raise RuntimeError(texts[0])

    secret_marker = "PRIVATE-DOCUMENT-MARKER"
    with pytest.raises(EncodingError) as caught:
        _encoder(BrokenBackend()).encode_chunks([_text_chunk(secret_marker)])
    assert secret_marker not in str(caught.value)


def test_settings_factory_is_off_by_default_and_requires_local_model(tmp_path: Path) -> None:
    with pytest.raises(EncoderDisabled):
        LocalChunkEncoder.from_settings(Settings())
    with pytest.raises(EncoderUnavailable, match="local embedding model directory not found"):
        LocalChunkEncoder.from_settings(
            Settings(embed_enabled=True, embed_model_path=tmp_path / "missing")
        )


def test_bge_adapter_forces_offline_local_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed: dict[str, Any] = {}

    class FakeModel:
        def __init__(self, path: str, **kwargs: Any) -> None:
            observed["path"] = path
            observed["constructor"] = kwargs

        def encode(self, texts: list[str], **kwargs: Any) -> dict[str, object]:
            observed["texts"] = texts
            observed["encode"] = kwargs
            return {"dense_vecs": [[0.1, 0.2]], "lexical_weights": [{"7": 0.5}]}

        def encode_queries(self, texts: list[str], **kwargs: Any) -> dict[str, object]:
            observed["query_texts"] = texts
            observed["query_encode"] = kwargs
            return {"dense_vecs": [[0.2, 0.1]], "lexical_weights": [{"8": 0.6}]}

    model_path = tmp_path / "model"
    model_path.mkdir()
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)
    monkeypatch.setattr(
        "unmess.embeddings.bge_m3.importlib.import_module",
        lambda _name: SimpleNamespace(BGEM3FlagModel=FakeModel),
    )

    backend = BGEM3Backend(
        model_path,
        device="cpu",
        use_fp16=False,
        max_length=512,
    )
    result = backend.encode(["synthetic text"], batch_size=2)
    query_result = backend.encode_queries(["synthetic query"], batch_size=1)

    assert observed["path"] == str(model_path.resolve())
    assert observed["constructor"] == {
        "devices": "cpu",
        "use_fp16": False,
        "trust_remote_code": False,
    }
    assert observed["encode"] == {
        "batch_size": 2,
        "max_length": 512,
        "return_dense": True,
        "return_sparse": True,
        "return_colbert_vecs": False,
    }
    assert result == DenseSparseBatch(dense=((0.1, 0.2),), sparse=({7: 0.5},))
    assert query_result == DenseSparseBatch(dense=((0.2, 0.1),), sparse=({8: 0.6},))
    assert observed["query_texts"] == ["synthetic query"]
    assert observed["query_encode"] == {
        "batch_size": 1,
        "max_length": 512,
        "return_dense": True,
        "return_sparse": True,
        "return_colbert_vecs": False,
    }
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"
