from __future__ import annotations

import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path


def _build(output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/build_agensi_skill.py", "--output", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_agensi_package_is_deterministic_minimal_and_rooted(tmp_path: Path) -> None:
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"

    assert _build(first).returncode == 0
    assert _build(second).returncode == 0
    assert (
        hashlib.sha256(first.read_bytes()).digest() == hashlib.sha256(second.read_bytes()).digest()
    )

    with zipfile.ZipFile(first) as archive:
        names = set(archive.namelist())
        assert archive.testzip() is None
        assert "SKILL.md" in names
        assert "pyproject.toml" in names
        assert "uv.lock" in names
        assert "scripts/process_pdf.py" in names
        assert "src/unmess/skill_cli.py" in names
        assert not any(name.startswith((".git/", ".venv/", "tests/", "eval/")) for name in names)
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)


def test_agensi_package_refuses_implicit_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "skill.zip"

    assert _build(output).returncode == 0
    original = output.read_bytes()
    repeated = _build(output)

    assert repeated.returncode == 1
    assert "already exists" in repeated.stdout
    assert output.read_bytes() == original
