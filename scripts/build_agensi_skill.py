"""Build a small, deterministic Agensi upload archive for the Unmess skill."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

PACKAGE_FILES: dict[str, str] = {
    "SKILL.md": "SKILL.md",
    "LICENSE": "LICENSE",
    "agents/openai.yaml": "agents/openai.yaml",
    "references/output-schema.md": "references/output-schema.md",
    "scripts/process_pdf.py": "scripts/process_pdf.py",
    "pyproject.toml": "packaging/agensi/pyproject.toml",
    "uv.lock": "packaging/agensi/uv.lock",
    "fixtures/synthetic-gst-invoice.pdf": "eval/datasets/pdf/synthetic-gst_invoice-00.pdf",
    "src/unmess/__init__.py": "src/unmess/__init__.py",
    "src/unmess/config.py": "src/unmess/config.py",
    "src/unmess/models.py": "src/unmess/models.py",
    "src/unmess/observability.py": "src/unmess/observability.py",
    "src/unmess/skill_cli.py": "src/unmess/skill_cli.py",
    "src/unmess/chunking/__init__.py": "src/unmess/chunking/__init__.py",
    "src/unmess/chunking/schema.py": "src/unmess/chunking/schema.py",
    "src/unmess/chunking/structure_aware.py": "src/unmess/chunking/structure_aware.py",
    "src/unmess/chunking/tables.py": "src/unmess/chunking/tables.py",
    "src/unmess/parsing/__init__.py": "src/unmess/parsing/__init__.py",
    "src/unmess/parsing/base.py": "src/unmess/parsing/base.py",
    "src/unmess/parsing/pymupdf_parser.py": "src/unmess/parsing/pymupdf_parser.py",
    "src/unmess/security/__init__.py": "src/unmess/security/__init__.py",
    "src/unmess/security/pdf_inspection.py": "src/unmess/security/pdf_inspection.py",
    "src/unmess/security/pdf_inspection_worker.py": "src/unmess/security/pdf_inspection_worker.py",
    "src/unmess/store/__init__.py": "src/unmess/store/__init__.py",
    "src/unmess/store/dedupe.py": "src/unmess/store/dedupe.py",
}


def _archive_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def build(output: Path, *, force: bool = False) -> dict[str, object]:
    output = Path(os.path.abspath(os.fspath(output.expanduser())))
    if output.suffix.casefold() != ".zip":
        raise ValueError("output must use the .zip extension")
    if output.is_symlink():
        raise ValueError("symbolic-link outputs are not accepted")
    if output.exists() and not force:
        raise FileExistsError("output already exists; use --force to replace it")
    missing = [
        source for source in PACKAGE_FILES.values() if not (REPOSITORY_ROOT / source).is_file()
    ]
    if missing:
        raise FileNotFoundError(f"package inputs are missing: {', '.join(sorted(missing))}")

    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=output.parent, prefix=f".{output.name}.", suffix=".tmp"
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(temporary, "w") as archive:
            for destination, source in sorted(PACKAGE_FILES.items()):
                archive.writestr(
                    _archive_info(destination),
                    (REPOSITORY_ROOT / source).read_bytes(),
                )
        if force:
            os.replace(temporary, output)
        else:
            os.link(temporary, output)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)

    content = output.read_bytes()
    return {
        "status": "ok",
        "output": os.fspath(output),
        "files": len(PACKAGE_FILES),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        summary = build(args.output, force=args.force)
    except (FileExistsError, FileNotFoundError, OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        return 1
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
