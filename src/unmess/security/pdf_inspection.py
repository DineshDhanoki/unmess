"""Bounded PDF inspection in a disposable subprocess."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast

import pymupdf

from unmess.config import Settings

PDFRejectionCode = Literal[
    "not_regular_file",
    "symlink_rejected",
    "empty_file",
    "file_too_large",
    "invalid_signature",
    "malformed_pdf",
    "encrypted_pdf",
    "empty_pdf",
    "too_many_pages",
    "invalid_page_geometry",
    "page_too_large",
    "document_too_large",
    "inspection_timeout",
    "inspection_failed",
]


@dataclass(frozen=True)
class PDFLimits:
    max_bytes: int
    max_pages: int
    max_page_pixels: int
    max_total_pixels: int
    raster_dpi: int

    def __post_init__(self) -> None:
        if (
            min(
                self.max_bytes,
                self.max_pages,
                self.max_page_pixels,
                self.max_total_pixels,
                self.raster_dpi,
            )
            <= 0
        ):
            raise ValueError("PDF inspection limits must be positive")

    @classmethod
    def from_settings(cls, settings: Settings) -> PDFLimits:
        return cls(
            max_bytes=settings.document_max_bytes,
            max_pages=settings.document_max_pages,
            max_page_pixels=settings.document_max_page_pixels,
            max_total_pixels=settings.document_max_total_pixels,
            raster_dpi=settings.vision_raster_dpi,
        )


@dataclass(frozen=True)
class PDFInspection:
    sha256: str
    byte_count: int
    page_count: int
    maximum_page_pixels: int
    total_page_pixels: int


class PDFInspectionError(RuntimeError):
    """A privacy-safe rejection that never includes a source path or document content."""

    def __init__(self, code: PDFRejectionCode, message: str) -> None:
        super().__init__(message)
        self.code = code


def inspect_pdf(
    source: Path,
    settings: Settings,
    *,
    timeout_s: float | None = None,
) -> PDFInspection:
    """Inspect an untrusted PDF in a subprocess and return only bounded metadata."""
    timeout = settings.document_inspection_timeout_s if timeout_s is None else timeout_s
    if timeout <= 0:
        raise ValueError("inspection timeout must be positive")
    request = {
        "source": os.fspath(source),
        "limits": asdict(PDFLimits.from_settings(settings)),
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "unmess.security.pdf_inspection_worker"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=_offline_environment(),
        )
    except subprocess.TimeoutExpired as exc:
        raise PDFInspectionError(
            "inspection_timeout", "PDF inspection exceeded the configured time limit"
        ) from exc
    if completed.returncode != 0:
        raise PDFInspectionError("inspection_failed", "PDF inspection process failed safely")
    try:
        payload: Any = json.loads(completed.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise PDFInspectionError(
            "inspection_failed", "PDF inspection returned an invalid response"
        ) from exc
    if not isinstance(payload, dict):
        raise PDFInspectionError("inspection_failed", "PDF inspection returned an invalid response")
    if payload.get("ok") is not True:
        code = payload.get("code")
        message = payload.get("message")
        if not isinstance(code, str) or not isinstance(message, str):
            raise PDFInspectionError(
                "inspection_failed", "PDF inspection returned an invalid rejection"
            )
        raise PDFInspectionError(_validated_code(code), message)
    try:
        result = payload["inspection"]
        if not isinstance(result, dict):
            raise TypeError
        return PDFInspection(
            sha256=str(result["sha256"]),
            byte_count=int(result["byte_count"]),
            page_count=int(result["page_count"]),
            maximum_page_pixels=int(result["maximum_page_pixels"]),
            total_page_pixels=int(result["total_page_pixels"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PDFInspectionError(
            "inspection_failed", "PDF inspection returned invalid metadata"
        ) from exc


def inspect_pdf_in_process(source: Path, limits: PDFLimits) -> PDFInspection:
    """Worker implementation; callers handling untrusted input should use `inspect_pdf`."""
    if source.is_symlink():
        raise PDFInspectionError("symlink_rejected", "symbolic-link PDF inputs are not accepted")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(source, flags)
    except OSError as exc:
        raise PDFInspectionError(
            "not_regular_file", "PDF input is not a readable regular file"
        ) from exc
    digest = hashlib.sha256()
    try:
        with os.fdopen(descriptor, "rb") as handle:
            opened_stat = os.fstat(handle.fileno())
            if not stat.S_ISREG(opened_stat.st_mode):
                raise PDFInspectionError(
                    "not_regular_file", "PDF input is not a readable regular file"
                )
            if opened_stat.st_size <= 0:
                raise PDFInspectionError("empty_file", "PDF input is empty")
            if opened_stat.st_size > limits.max_bytes:
                raise PDFInspectionError(
                    "file_too_large", "PDF input exceeds the configured byte limit"
                )
            raw = bytearray()
            while True:
                remaining = limits.max_bytes - len(raw) + 1
                block = handle.read(min(1024 * 1024, remaining))
                if not block:
                    break
                raw.extend(block)
                digest.update(block)
                if len(raw) > limits.max_bytes:
                    raise PDFInspectionError(
                        "file_too_large", "PDF input exceeds the configured byte limit"
                    )
    except PDFInspectionError:
        raise
    except OSError as exc:
        raise PDFInspectionError("not_regular_file", "PDF input could not be read safely") from exc
    byte_count = len(raw)
    if b"%PDF-" not in raw[:1024]:
        raise PDFInspectionError("invalid_signature", "input does not contain a PDF signature")

    try:
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            if document.needs_pass or document.is_encrypted:
                raise PDFInspectionError("encrypted_pdf", "encrypted PDFs are not accepted")
            page_count = len(document)
            if page_count <= 0:
                raise PDFInspectionError("empty_pdf", "PDF contains no pages")
            if page_count > limits.max_pages:
                raise PDFInspectionError(
                    "too_many_pages", "PDF exceeds the configured page-count limit"
                )
            maximum_page_pixels = 0
            total_page_pixels = 0
            for page in document:
                width = float(page.rect.width)
                height = float(page.rect.height)
                if (
                    not math.isfinite(width)
                    or not math.isfinite(height)
                    or width <= 0
                    or height <= 0
                ):
                    raise PDFInspectionError(
                        "invalid_page_geometry", "PDF contains invalid page geometry"
                    )
                pixel_width = math.ceil(width * limits.raster_dpi / 72)
                pixel_height = math.ceil(height * limits.raster_dpi / 72)
                page_pixels = pixel_width * pixel_height
                if page_pixels > limits.max_page_pixels:
                    raise PDFInspectionError(
                        "page_too_large", "PDF page exceeds the configured rendered-pixel limit"
                    )
                maximum_page_pixels = max(maximum_page_pixels, page_pixels)
                total_page_pixels += page_pixels
                if total_page_pixels > limits.max_total_pixels:
                    raise PDFInspectionError(
                        "document_too_large",
                        "PDF exceeds the configured total rendered-pixel limit",
                    )
    except PDFInspectionError:
        raise
    except Exception as exc:
        raise PDFInspectionError("malformed_pdf", "PDF could not be parsed safely") from exc

    return PDFInspection(
        sha256=digest.hexdigest(),
        byte_count=byte_count,
        page_count=page_count,
        maximum_page_pixels=maximum_page_pixels,
        total_page_pixels=total_page_pixels,
    )


def _offline_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment["HF_HUB_OFFLINE"] = "1"
    environment["TRANSFORMERS_OFFLINE"] = "1"
    return environment


def _validated_code(value: str) -> PDFRejectionCode:
    allowed: set[str] = {
        "not_regular_file",
        "symlink_rejected",
        "empty_file",
        "file_too_large",
        "invalid_signature",
        "malformed_pdf",
        "encrypted_pdf",
        "empty_pdf",
        "too_many_pages",
        "invalid_page_geometry",
        "page_too_large",
        "document_too_large",
        "inspection_timeout",
        "inspection_failed",
    }
    if value not in allowed:
        return "inspection_failed"
    return cast(PDFRejectionCode, value)
