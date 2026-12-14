"""DEV retrieval pool built by the real pipeline: PyMuPDF pages into structure-aware chunks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import pymupdf

from eval.baselines.naive_fixed_chunking import fixed_chunks
from eval_phase3b.queries import DevDocument
from unmess.chunking.schema import ChunkRecord
from unmess.chunking.structure_aware import ChunkingConfig, chunk_pages
from unmess.models import BBox, Chunk
from unmess.parsing.base import ParsedPage
from unmess.parsing.pymupdf_parser import PyMuPDFParser

# The production default (600 tokens) collapses these deliberately tiny synthetic documents into
# one chunk and therefore cannot exercise chunk retrieval. Phase 3b v2 uses the same shipped
# structure-aware chunker with a registered eight-token target and no overlap. The fixed baseline
# uses the identical word budget so C1 compares retrieval units rather than whole documents with
# windows.
CHUNK_TARGET_WORDS = 8
CHUNK_OVERLAP_WORDS = 0
CHUNKING = ChunkingConfig(
    target_tokens=CHUNK_TARGET_WORDS,
    overlap_tokens=CHUNK_OVERLAP_WORDS,
)


@dataclass(frozen=True)
class Ranked:
    """A retrieved chunk with the provenance needed to grade it."""

    document_id: str
    chunk_id: str
    text: str
    page_numbers: tuple[int, ...]
    bboxes: tuple[BBox, ...]


@dataclass(frozen=True)
class PoolChunk:
    document_id: str
    record: ChunkRecord

    def ranked(self) -> Ranked:
        return Ranked(
            document_id=self.document_id,
            chunk_id=self.record.chunk_id,
            text=self.record.markdown,
            page_numbers=self.record.page_numbers,
            bboxes=self.record.bboxes,
        )


@dataclass(frozen=True)
class Corpus:
    document_ids: tuple[str, ...]
    chunks: tuple[PoolChunk, ...]
    naive_chunks: tuple[Chunk, ...]

    def chunks_for(self, document_id: str) -> list[ChunkRecord]:
        return [item.record for item in self.chunks if item.document_id == document_id]


def build_corpus(documents: list[DevDocument]) -> Corpus:
    parser = PyMuPDFParser()
    pool: list[PoolChunk] = []
    naive: list[Chunk] = []
    for doc in documents:
        file_hash = hashlib.sha256(doc.pdf.read_bytes()).hexdigest()
        with pymupdf.open(doc.pdf) as pdf:
            page_count = len(pdf)
            for page in pdf:
                naive.extend(
                    fixed_chunks(
                        page,
                        doc.document_id,
                        "pymupdf",
                        size=CHUNK_TARGET_WORDS,
                        overlap=CHUNK_OVERLAP_WORDS,
                    )
                )
        pages: list[ParsedPage] = [
            parser.parse_page(doc.pdf, number) for number in range(1, page_count + 1)
        ]
        page_hashes = {
            page.page_number: hashlib.sha256(page.text.encode()).hexdigest() for page in pages
        }
        records = chunk_pages(pages, file_hash=file_hash, page_hashes=page_hashes, config=CHUNKING)
        pool.extend(PoolChunk(doc.document_id, record) for record in records)
    return Corpus(
        document_ids=tuple(doc.document_id for doc in documents),
        chunks=tuple(pool),
        naive_chunks=tuple(naive),
    )


def naive_ranked(chunk: Chunk) -> Ranked:
    return Ranked(
        document_id=chunk.doc_id,
        chunk_id=chunk.id,
        text=chunk.text,
        page_numbers=tuple(chunk.page_numbers),
        bboxes=tuple(chunk.bboxes),
    )
