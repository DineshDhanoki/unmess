from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf
import pytest

from unmess.config import Settings
from unmess.security.pdf_inspection import PDFInspectionError, inspect_pdf


def _pdf(path: Path, *, pages: int = 1, width: float = 612, height: float = 792) -> Path:
    document = pymupdf.open()
    for number in range(pages):
        page = document.new_page(width=width, height=height)
        page.insert_text((72, 72), f"Fictional test page {number + 1}")
    document.save(path)
    document.close()
    return path


def _rejection(path: Path, **settings: object) -> PDFInspectionError:
    with pytest.raises(PDFInspectionError) as caught:
        inspect_pdf(path, Settings.model_validate(settings))
    return caught.value


def test_valid_pdf_is_inspected_in_subprocess_with_bounded_metadata(tmp_path: Path) -> None:
    source = _pdf(tmp_path / "fictional.pdf", pages=2)

    result = inspect_pdf(source, Settings())

    assert result.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    assert result.byte_count == source.stat().st_size
    assert result.page_count == 2
    assert 0 < result.maximum_page_pixels <= result.total_page_pixels


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "empty_file"),
        (b"not a PDF", "invalid_signature"),
        (b"%PDF-1.7\nnot structurally valid", "malformed_pdf"),
    ],
)
def test_invalid_inputs_return_typed_safe_rejections(
    tmp_path: Path, content: bytes, code: str
) -> None:
    source = tmp_path / "PRIVATE-customer-name.pdf"
    source.write_bytes(content)

    error = _rejection(source)

    assert error.code == code
    assert "PRIVATE" not in str(error)
    assert str(source) not in str(error)


def test_byte_page_and_render_limits_are_enforced(tmp_path: Path) -> None:
    one_page = _pdf(tmp_path / "one.pdf")
    assert _rejection(one_page, document_max_bytes=10).code == "file_too_large"

    two_pages = _pdf(tmp_path / "two.pdf", pages=2)
    assert _rejection(two_pages, document_max_pages=1).code == "too_many_pages"

    large_page = _pdf(tmp_path / "large.pdf", width=2000, height=2000)
    assert _rejection(large_page, document_max_page_pixels=1_000_000).code == "page_too_large"

    assert _rejection(two_pages, document_max_total_pixels=1_000_000).code == "document_too_large"


def test_encrypted_pdf_is_rejected_without_exposing_its_password(tmp_path: Path) -> None:
    encrypted = tmp_path / "encrypted.pdf"
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Fictional secret marker")
    document.save(
        encrypted,
        encryption=int(vars(pymupdf)["PDF_ENCRYPT_AES_256"]),
        owner_pw="PRIVATE-owner-password",
        user_pw="PRIVATE-user-password",
    )
    document.close()
    error = _rejection(encrypted)

    assert error.code == "encrypted_pdf"
    assert "PRIVATE" not in str(error)


def test_symlink_and_non_file_inputs_are_rejected(tmp_path: Path) -> None:
    target = _pdf(tmp_path / "target.pdf")
    link = tmp_path / "link.pdf"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are unavailable on this platform")

    assert _rejection(link).code == "symlink_rejected"
    assert _rejection(tmp_path).code == "not_regular_file"


def test_subprocess_timeout_is_typed_and_safe(tmp_path: Path) -> None:
    source = _pdf(tmp_path / "fictional.pdf")

    error = _rejection(source, document_inspection_timeout_s=0.000001)

    assert error.code == "inspection_timeout"
    assert str(source) not in str(error)
