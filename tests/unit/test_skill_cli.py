from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import cast

import pymupdf
import pytest

from unmess.skill_cli import main


def _pdf(path: Path, *, text: str | None = "Fictional local invoice total INR 125.00") -> Path:
    document = pymupdf.open()
    page = document.new_page(width=612, height=792)
    if text is not None:
        page.insert_text((72, 72), text)
    document.save(path)
    document.close()
    return path


def _stderr_payload(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    captured = capsys.readouterr()
    assert captured.out == ""
    return cast(dict[str, object], json.loads(captured.err))


def test_skill_extracts_citable_chunks_without_source_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _pdf(tmp_path / "PRIVATE-customer-name.pdf")
    output = tmp_path / "result.json"

    assert main([str(source), "--output", str(output)]) == 0

    summary = json.loads(capsys.readouterr().out)
    payload = json.loads(output.read_text(encoding="utf-8"))
    serialized = json.dumps(payload)
    assert summary == {
        "status": "ok",
        "output": str(output),
        "pages": 1,
        "chunks": 1,
        "review_required": False,
    }
    assert payload["status"] == "ok"
    assert payload["review_reasons"] == []
    assert payload["chunks"][0]["page_numbers"] == [1]
    assert payload["chunks"][0]["bboxes"][0]["page"] == 1
    assert "PRIVATE-customer-name" not in serialized
    assert str(source) not in serialized
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


def test_skill_flags_textless_pdf_for_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _pdf(tmp_path / "scan.pdf", text=None)
    output = tmp_path / "result.json"

    assert main([str(source), "--output", str(output)]) == 0

    capsys.readouterr()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["review_required"] is True
    assert payload["review_reasons"] == [
        "page_1_no_extractable_text",
        "no_chunks_produced",
    ]
    assert payload["chunks"] == []


def test_skill_refuses_existing_output_unless_force_is_explicit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _pdf(tmp_path / "input.pdf")
    output = tmp_path / "result.json"
    output.write_text("do not replace", encoding="utf-8")

    assert main([str(source), "--output", str(output)]) == 3
    error = _stderr_payload(capsys)
    assert error["code"] == "processing_failed"
    assert output.read_text(encoding="utf-8") == "do not replace"

    assert main([str(source), "--output", str(output), "--force"]) == 0
    capsys.readouterr()
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "ok"
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


def test_skill_rejects_symlink_input_without_exposing_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = _pdf(tmp_path / "PRIVATE-target.pdf")
    link = tmp_path / "link.pdf"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are unavailable on this platform")

    assert main([str(link), "--output", str(tmp_path / "result.json")]) == 2

    error = _stderr_payload(capsys)
    assert error["status"] == "rejected"
    assert error["code"] == "symlink_rejected"
    assert "PRIVATE" not in str(error)
    assert str(target) not in str(error)


def test_skill_rejects_invalid_pdf_with_typed_private_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "PRIVATE-not-a-pdf.pdf"
    source.write_text("not a PDF", encoding="utf-8")

    assert main([str(source), "--output", str(tmp_path / "result.json")]) == 2

    error = _stderr_payload(capsys)
    assert error["status"] == "rejected"
    assert error["code"] == "invalid_signature"
    assert "PRIVATE" not in str(error)
    assert str(source) not in str(error)
