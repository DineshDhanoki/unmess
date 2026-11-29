"""Deterministic Phase 3a DEV evaluation for chunking, stitching, and citations."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import pymupdf

from eval.baselines.naive_fixed_chunking import fixed_chunks
from eval_phase3.evaluate_stitching_dev import _oracle_pages
from unmess.chunking.schema import ChunkRecord
from unmess.chunking.structure_aware import ChunkingConfig, chunk_pages
from unmess.chunking.tables import DEFAULT_STITCH_CONFIG, fragments_from_pages
from unmess.models import BBox, Chunk
from unmess.parsing.base import ParsedPage

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "results/phase3a-dev.json"
CONFIG = ChunkingConfig()


@dataclass(frozen=True)
class ReferenceTable:
    pages: tuple[int, ...]
    regions: tuple[BBox, ...]
    cells: tuple[str, ...]


@dataclass(frozen=True)
class DevCase:
    document_id: str
    category: str
    positive: bool
    expected_rows: tuple[tuple[str, ...], ...]
    pages: tuple[ParsedPage, ...]
    references: tuple[ReferenceTable, ...]
    structured_chunks: tuple[ChunkRecord, ...]
    naive_chunks: tuple[Chunk, ...]


class CitedChunk(Protocol):
    @property
    def page_numbers(self) -> tuple[int, ...] | list[int]: ...

    @property
    def bboxes(self) -> tuple[BBox, ...] | list[BBox]: ...


def _bbox(page: int, values: list[float]) -> BBox:
    return BBox(page=page, x0=values[0], y0=values[1], x1=values[2], y1=values[3])


def _normalize(value: str) -> str:
    return " ".join(value.casefold().replace("|", " ").split())


def _intersects(left: BBox, right: BBox) -> bool:
    return (
        left.page == right.page
        and left.x0 < right.x1
        and right.x0 < left.x1
        and left.y0 < right.y1
        and right.y0 < left.y1
    )


def _reference_tables(truth: dict[str, Any]) -> tuple[ReferenceTable, ...]:
    elements = [
        (int(page["page"]), element)
        for page in truth["pages"]
        for element in page["elements"]
        if element["kind"] == "table"
    ]
    should_stitch = bool(truth["stitch_pair"]["should_stitch"])
    groups = [elements] if should_stitch else [[item] for item in elements]
    references: list[ReferenceTable] = []
    for group in groups:
        references.append(
            ReferenceTable(
                pages=tuple(dict.fromkeys(page for page, _element in group)),
                regions=tuple(_bbox(page, element["bbox"]) for page, element in group),
                cells=(
                    tuple(
                        str(cell)
                        for row in truth["expected_stitched_rows"]
                        for cell in row
                        if str(cell).strip()
                    )
                    if should_stitch
                    else tuple(
                        str(cell["text"])
                        for _page, element in group
                        for cell in element["cells"]
                        if str(cell["text"]).strip()
                    )
                ),
            )
        )
    return tuple(references)


def _structured_text(chunk: ChunkRecord) -> str:
    structured = chunk.structured_table.as_json() if chunk.structured_table else ""
    return _normalize(f"{chunk.markdown} {structured}")


def _contains_reference(chunk: CitedChunk, text: str, reference: ReferenceTable) -> bool:
    pages = set(chunk.page_numbers)
    if not set(reference.pages).issubset(pages):
        return False
    if not all(
        any(_intersects(box, region) for box in chunk.bboxes) for region in reference.regions
    ):
        return False
    normalized = _normalize(text)
    return all(_normalize(cell) in normalized for cell in reference.cells)


def _load_case(item: dict[str, Any], truth: dict[str, Any]) -> DevCase:
    document_id = str(item["document_id"])
    pages = tuple(_oracle_pages(truth))
    file_hash = hashlib.sha256(document_id.encode()).hexdigest()
    page_hashes = {
        page.page_number: hashlib.sha256(f"{document_id}:{page.page_number}".encode()).hexdigest()
        for page in pages
    }
    structured = tuple(
        chunk_pages(
            list(pages),
            file_hash=file_hash,
            page_hashes=page_hashes,
            config=CONFIG,
        )
    )
    naive: list[Chunk] = []
    with pymupdf.open(ROOT / item["pdf"]) as document:
        for page in document:
            naive.extend(
                fixed_chunks(
                    page,
                    document_id,
                    "pymupdf",
                    size=CONFIG.target_tokens,
                    overlap=CONFIG.overlap_tokens,
                )
            )
    expected = truth["expected_stitched_rows"] or []
    return DevCase(
        document_id=document_id,
        category=str(item["category"]),
        positive=bool(item["positive_stitch_pairs"]),
        expected_rows=tuple(tuple(str(cell) for cell in row) for row in expected),
        pages=pages,
        references=_reference_tables(truth),
        structured_chunks=structured,
        naive_chunks=tuple(naive),
    )


def load_dev_cases() -> list[DevCase]:
    manifest = json.loads((ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    cases: list[DevCase] = []
    for item in manifest["documents"]:
        if item["split"] != "dev":
            continue
        truth = json.loads((ROOT / item["ground_truth"]).read_text(encoding="utf-8"))
        cases.append(_load_case(item, truth))
    return cases


def _split_counts(cases: list[DevCase], *, naive: bool) -> tuple[int, int]:
    split = total = 0
    for case in cases:
        chunks = case.naive_chunks if naive else case.structured_chunks
        for reference in case.references:
            total += 1
            intact = any(
                _contains_reference(
                    chunk,
                    chunk.text if isinstance(chunk, Chunk) else _structured_text(chunk),
                    reference,
                )
                for chunk in chunks
                if isinstance(chunk, Chunk) or chunk.kind == "table"
            )
            split += not intact
    return split, total


def _citation_counts(cases: list[DevCase]) -> tuple[int, int]:
    correct = total = 0
    for case in cases:
        for chunk in case.structured_chunks:
            if chunk.kind != "table":
                continue
            total += 1
            matches = [
                reference
                for reference in case.references
                if any(
                    _intersects(box, region) for box in chunk.bboxes for region in reference.regions
                )
            ]
            if len(matches) != 1:
                continue
            reference = matches[0]
            if set(chunk.page_numbers) != set(reference.pages):
                continue
            if all(
                any(_intersects(box, region) for box in chunk.bboxes)
                for region in reference.regions
            ):
                correct += 1
    return correct, total


def _cells(rows: tuple[tuple[str, ...], ...]) -> set[tuple[int, int, str]]:
    return {
        (row_index, column_index, _normalize(value))
        for row_index, row in enumerate(rows)
        for column_index, value in enumerate(row)
    }


def _cell_f1(cases: list[DevCase], *, stitched: bool) -> float:
    true_positive = false_positive = false_negative = 0
    for case in cases:
        if not case.positive:
            continue
        expected = _cells(case.expected_rows)
        if stitched:
            candidates = [
                chunk.structured_table
                for chunk in case.structured_chunks
                if chunk.kind == "table" and chunk.structured_table is not None
            ]
            table = max(candidates, key=lambda candidate: len(candidate.rows))
            actual_rows = (table.columns, *table.rows)
        else:
            fragments = fragments_from_pages(list(case.pages))
            fragment = max(fragments, key=lambda candidate: len(candidate.structured.rows))
            actual_rows = (fragment.structured.columns, *fragment.structured.rows)
        actual = _cells(actual_rows)
        true_positive += len(expected & actual)
        false_positive += len(actual - expected)
        false_negative += len(expected - actual)
    precision = true_positive / (true_positive + false_positive) if true_positive else 0.0
    recall = true_positive / (true_positive + false_negative) if true_positive else 0.0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _false_merges(cases: list[DevCase]) -> int:
    return sum(
        not case.positive
        and any(
            chunk.kind == "table" and len(chunk.page_numbers) > 1
            for chunk in case.structured_chunks
        )
        for case in cases
    )


def summarize(cases: list[DevCase]) -> dict[str, Any]:
    structured_split, reference_tables = _split_counts(cases, naive=False)
    naive_split, naive_tables = _split_counts(cases, naive=True)
    citation_correct, citation_chunks = _citation_counts(cases)
    before_f1 = _cell_f1(cases, stitched=False)
    after_f1 = _cell_f1(cases, stitched=True)
    false_merges = _false_merges(cases)
    negatives = sum(not case.positive for case in cases)
    table_chunks = [
        chunk for case in cases for chunk in case.structured_chunks if chunk.kind == "table"
    ]
    return {
        "documents": len(cases),
        "positive_pairs": sum(case.positive for case in cases),
        "negative_pairs": negatives,
        "chunk_integrity": {
            "split_reference_tables": structured_split,
            "reference_tables": reference_tables,
            "table_split_rate": structured_split / reference_tables if reference_tables else None,
            "dual_format_table_chunks": sum(
                bool(chunk.markdown.strip() and chunk.structured_table) for chunk in table_chunks
            ),
            "emitted_table_chunks": len(table_chunks),
        },
        "naive_fixed_chunking": {
            "split_reference_tables": naive_split,
            "reference_tables": naive_tables,
            "table_split_rate": naive_split / naive_tables if naive_tables else None,
            "structured_table_cell_f1": 0.0,
        },
        "citations": {
            "correct": citation_correct,
            "chunks": citation_chunks,
            "accuracy": citation_correct / citation_chunks if citation_chunks else None,
        },
        "reconstruction": {
            "documents": sum(case.positive for case in cases),
            "before_cell_f1": before_f1,
            "after_cell_f1": after_f1,
            "absolute_improvement": after_f1 - before_f1,
        },
        "false_merges": {
            "count": false_merges,
            "hard_negatives": negatives,
            "rate": false_merges / negatives if negatives else None,
        },
    }


def evaluate() -> dict[str, Any]:
    cases = load_dev_cases()
    grouped: dict[str, list[DevCase]] = defaultdict(list)
    for case in cases:
        grouped[case.category].append(case)
    overall = summarize(cases)
    integrity = overall["chunk_integrity"]
    naive = overall["naive_fixed_chunking"]
    citations = overall["citations"]
    reconstruction = overall["reconstruction"]
    false_merges = overall["false_merges"]
    return {
        "fixture_version": "phase3a-v2",
        "split": "dev",
        "input": "synthetic ground truth converted to parser-independent ParsedPage records",
        "configuration": {
            "chunking": asdict(CONFIG),
            "stitching": asdict(DEFAULT_STITCH_CONFIG),
            "naive_fixed_chunking": {
                "size": CONFIG.target_tokens,
                "overlap": CONFIG.overlap_tokens,
            },
        },
        "overall": overall,
        "categories": {category: summarize(group) for category, group in sorted(grouped.items())},
        "criteria": {
            "chunk_integrity": integrity["table_split_rate"] == 0.0
            and integrity["table_split_rate"] <= naive["table_split_rate"],
            "citation_accuracy": citations["accuracy"] is not None
            and citations["accuracy"] >= 0.95,
            "spanning_table_reconstruction": reconstruction["after_cell_f1"] >= 0.80
            and reconstruction["after_cell_f1"] > naive["structured_table_cell_f1"]
            and reconstruction["absolute_improvement"] >= 0.15,
            "false_merges": false_merges["rate"] == 0.0,
        },
        "documents": [
            {
                "document_id": case.document_id,
                "category": case.category,
                "expected_stitch": case.positive,
                "reference_tables": len(case.references),
                "structured_table_chunks": sum(
                    chunk.kind == "table" for chunk in case.structured_chunks
                ),
                "naive_chunks": len(case.naive_chunks),
            }
            for case in cases
        ],
    }


def markdown(report: dict[str, Any]) -> str:
    overall = report["overall"]
    integrity = overall["chunk_integrity"]
    naive = overall["naive_fixed_chunking"]
    citations = overall["citations"]
    reconstruction = overall["reconstruction"]
    false_merges = overall["false_merges"]
    lines = [
        "# Phase 3a deterministic DEV evaluation",
        "",
        "Run `uv run python -m eval_phase3.run_dev` from the repository root to regenerate "
        "this report and its JSON companion.",
        "",
        "This DEV-only evaluation converts synthetic ground truth into parser-independent "
        "`ParsedPage` records, then runs the real structure-aware chunker and table stitcher. "
        "It also runs the real PyMuPDF fixed-window baseline against the same PDFs. It measures "
        "chunking and provenance behavior, not parser accuracy or real-document performance.",
        "",
        "## Overall results",
        "",
        "| Metric | Unmess | Naive fixed chunks |",
        "|---|---:|---:|",
        f"| Table split rate | {integrity['split_reference_tables']}/"
        f"{integrity['reference_tables']} "
        f"({integrity['table_split_rate']:.3f}) | {naive['split_reference_tables']}/"
        f"{naive['reference_tables']} ({naive['table_split_rate']:.3f}) |",
        f"| Structured spanning-table cell F1 | {reconstruction['after_cell_f1']:.3f} | "
        f"{naive['structured_table_cell_f1']:.3f} |",
        f"| Citation accuracy | {citations['correct']}/{citations['chunks']} "
        f"({citations['accuracy']:.3f}) | not applicable |",
        f"| False-merge rate | {false_merges['count']}/{false_merges['hard_negatives']} "
        f"({false_merges['rate']:.3f}) | not applicable |",
        "",
        f"Pre-stitch cell F1 was {reconstruction['before_cell_f1']:.3f}; stitching improved it "
        f"by {reconstruction['absolute_improvement']:.3f} across "
        f"{reconstruction['documents']} positive documents.",
        "",
        "## Preregistered criteria",
        "",
        *[
            f"- {'PASS' if passed else 'FAIL'} — {name.replace('_', ' ')}"
            for name, passed in report["criteria"].items()
        ],
        "",
        "## Category breakdown",
        "",
        "| Category | Docs | Table splits | Naive splits | Citations | Before F1 | After F1 | "
        "False merges |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for category, result in report["categories"].items():
        category_integrity = result["chunk_integrity"]
        category_naive = result["naive_fixed_chunking"]
        category_citations = result["citations"]
        category_reconstruction = result["reconstruction"]
        category_false_merges = result["false_merges"]
        citation_value = (
            "undefined"
            if category_citations["accuracy"] is None
            else f"{category_citations['correct']}/{category_citations['chunks']} "
            f"({category_citations['accuracy']:.3f})"
        )
        lines.append(
            f"| {category} | {result['documents']} | "
            f"{category_integrity['split_reference_tables']}/"
            f"{category_integrity['reference_tables']} | "
            f"{category_naive['split_reference_tables']}/"
            f"{category_naive['reference_tables']} | {citation_value} | "
            f"{category_reconstruction['before_cell_f1']:.3f} | "
            f"{category_reconstruction['after_cell_f1']:.3f} | "
            f"{category_false_merges['count']}/{category_false_merges['hard_negatives']} |"
        )
    lines.extend(
        [
            "",
            "All 29 DEV documents, including every failure, remain in the applicable "
            "denominators. No Phase 3 test ground truth was opened. Real-document validation "
            "remains pending.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    report = evaluate()
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    arguments.output.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    print(
        f"wrote documents={report['overall']['documents']} result_files=2 output={arguments.output}"
    )


if __name__ == "__main__":
    main()
