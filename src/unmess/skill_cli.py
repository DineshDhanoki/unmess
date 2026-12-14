"""Safe local-PDF entry point for the Unmess agent skill."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, TextIO

from unmess import __version__
from unmess.chunking.schema import ChunkRecord
from unmess.chunking.structure_aware import chunk_pages
from unmess.config import Settings
from unmess.parsing.pymupdf_parser import PyMuPDFParser
from unmess.security.pdf_inspection import PDFInspectionError, inspect_pdf
from unmess.store.dedupe import hash_page

DEFAULT_MAX_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_PAGES = 100
HARD_MAX_BYTES = 100 * 1024 * 1024
HARD_MAX_PAGES = 500
MAX_PAGE_PIXELS = 40_000_000
MAX_TOTAL_PIXELS = 500_000_000
INSPECTION_TIMEOUT_SECONDS = 10.0
RASTER_DPI = 110


def _positive_bounded(value: str, *, maximum: int, label: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{label} must be an integer") from exc
    if parsed <= 0 or parsed > maximum:
        raise argparse.ArgumentTypeError(f"{label} must be between 1 and {maximum}")
    return parsed


def _chunk_payload(chunk: ChunkRecord) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "kind": chunk.kind,
        "markdown": chunk.markdown,
        "file_hash": chunk.file_hash,
        "page_hashes": list(chunk.page_hashes),
        "page_numbers": list(chunk.page_numbers),
        "bboxes": [box.model_dump(mode="json") for box in chunk.bboxes],
        "section_path": list(chunk.section_path),
        "parser_names": list(chunk.parser_names),
        "content_hash": chunk.content_hash,
        "structured_table": (
            asdict(chunk.structured_table) if chunk.structured_table is not None else None
        ),
        "context": chunk.context,
        "block_ids": list(chunk.block_ids),
    }


def _stage_pdf(source: Path, destination: Path, *, max_bytes: int) -> None:
    """Copy a bounded regular file into a private snapshot without following symlinks."""
    if source.is_symlink():
        raise PDFInspectionError("symlink_rejected", "symbolic-link PDF inputs are not accepted")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        source_descriptor = os.open(source, flags)
    except OSError as exc:
        raise PDFInspectionError(
            "not_regular_file", "PDF input is not a readable regular file"
        ) from exc
    try:
        metadata = os.fstat(source_descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise PDFInspectionError("not_regular_file", "PDF input is not a readable regular file")
        if metadata.st_size > max_bytes:
            raise PDFInspectionError(
                "file_too_large", "PDF input exceeds the configured byte limit"
            )
        destination_descriptor = os.open(
            destination,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        try:
            with (
                os.fdopen(source_descriptor, "rb") as source_handle,
                os.fdopen(destination_descriptor, "wb") as destination_handle,
            ):
                source_descriptor = -1
                destination_descriptor = -1
                copied = 0
                while block := source_handle.read(min(1024 * 1024, max_bytes - copied + 1)):
                    copied += len(block)
                    if copied > max_bytes:
                        raise PDFInspectionError(
                            "file_too_large", "PDF input exceeds the configured byte limit"
                        )
                    destination_handle.write(block)
        finally:
            if destination_descriptor >= 0:
                os.close(destination_descriptor)
    finally:
        if source_descriptor >= 0:
            os.close(source_descriptor)


def _write_private_json(output: Path, payload: dict[str, Any], *, force: bool) -> None:
    if output.is_symlink():
        raise ValueError("symbolic-link outputs are not accepted")
    if output.exists() and not force:
        raise FileExistsError("output already exists; choose a new path or explicitly use --force")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=output.parent,
        prefix=f".{output.name}.",
        suffix=".tmp",
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        if force:
            os.replace(temporary, output)
        else:
            # Hard-link publication is atomic and cannot overwrite a file created
            # after the initial existence check.
            os.link(temporary, output)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safely extract local PDF text into structured, page-citable JSON."
    )
    parser.add_argument("pdf", type=Path, help="local PDF to process")
    parser.add_argument("--output", type=Path, required=True, help="new JSON output path")
    parser.add_argument("--force", action="store_true", help="replace an existing output")
    parser.add_argument(
        "--max-bytes",
        type=lambda value: _positive_bounded(value, maximum=HARD_MAX_BYTES, label="max-bytes"),
        default=DEFAULT_MAX_BYTES,
        help=f"input byte limit (default: {DEFAULT_MAX_BYTES})",
    )
    parser.add_argument(
        "--max-pages",
        type=lambda value: _positive_bounded(value, maximum=HARD_MAX_PAGES, label="max-pages"),
        default=DEFAULT_MAX_PAGES,
        help=f"input page limit (default: {DEFAULT_MAX_PAGES})",
    )
    return parser


def _emit(stream: TextIO, payload: dict[str, object]) -> None:
    print(json.dumps(payload), file=stream)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # abspath normalizes relative paths but deliberately does not resolve symlinks.
    source = Path(os.path.abspath(os.fspath(args.pdf.expanduser())))
    output = Path(os.path.abspath(os.fspath(args.output.expanduser())))
    if source == output:
        _emit(
            sys.stderr,
            {
                "status": "error",
                "code": "same_input_output",
                "message": "input and output must differ",
            },
        )
        return 2

    try:
        settings = Settings(
            document_max_bytes=args.max_bytes,
            document_max_pages=args.max_pages,
            document_max_page_pixels=MAX_PAGE_PIXELS,
            document_max_total_pixels=MAX_TOTAL_PIXELS,
            document_inspection_timeout_s=INSPECTION_TIMEOUT_SECONDS,
            vision_raster_dpi=RASTER_DPI,
        )
        with tempfile.TemporaryDirectory(prefix="unmess-pdf-") as workspace:
            staged_source = Path(workspace) / "input.pdf"
            _stage_pdf(source, staged_source, max_bytes=args.max_bytes)
            inspection = inspect_pdf(staged_source, settings)
            parser = PyMuPDFParser()
            pages = [
                parser.parse_page(staged_source, page)
                for page in range(1, inspection.page_count + 1)
            ]
            page_hashes = {page.page_number: hash_page(page.text.encode("utf-8")) for page in pages}
            chunks = chunk_pages(pages, file_hash=inspection.sha256, page_hashes=page_hashes)
            review_reasons = [
                f"page_{page.page_number}_no_extractable_text"
                for page in pages
                if not page.text.strip()
            ]
            if not chunks:
                review_reasons.append("no_chunks_produced")
            payload: dict[str, Any] = {
                "schema_version": "1",
                "status": "ok",
                "document": asdict(inspection),
                "pipeline": {
                    "unmess_version": __version__,
                    "parser": parser.name,
                    "chunker": "structure_aware",
                },
                "review_required": bool(review_reasons),
                "review_reasons": review_reasons,
                "pages": [
                    {
                        "page_number": page.page_number,
                        "parser": page.parser_name,
                        "success": page.success,
                        "character_count": len(page.text),
                    }
                    for page in pages
                ],
                "chunks": [_chunk_payload(chunk) for chunk in chunks],
            }
            _write_private_json(output, payload, force=args.force)
    except PDFInspectionError as exc:
        _emit(sys.stderr, {"status": "rejected", "code": exc.code, "message": str(exc)})
        return 2
    except (FileExistsError, OSError, ValueError) as exc:
        _emit(
            sys.stderr,
            {"status": "error", "code": "processing_failed", "message": str(exc)},
        )
        return 3
    except Exception:
        _emit(
            sys.stderr,
            {
                "status": "error",
                "code": "processing_failed",
                "message": "PDF processing failed without exposing document content",
            },
        )
        return 3

    _emit(
        sys.stdout,
        {
            "status": "ok",
            "output": os.fspath(output),
            "pages": inspection.page_count,
            "chunks": len(chunks),
            "review_required": bool(review_reasons),
        },
    )
    return 0
