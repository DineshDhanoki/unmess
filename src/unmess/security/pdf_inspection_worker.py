"""Private subprocess entry point for bounded PDF inspection."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from unmess.security.pdf_inspection import (
    PDFInspectionError,
    PDFLimits,
    inspect_pdf_in_process,
)


def main() -> int:
    try:
        request: Any = json.load(sys.stdin)
        if not isinstance(request, dict) or not isinstance(request.get("limits"), dict):
            raise TypeError
        source = Path(str(request["source"]))
        limits = PDFLimits(**request["limits"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        _write({"ok": False, "code": "inspection_failed", "message": "invalid request"})
        return 2
    try:
        inspection = inspect_pdf_in_process(source, limits)
    except PDFInspectionError as exc:
        _write({"ok": False, "code": exc.code, "message": str(exc)})
        return 0
    except Exception:
        _write(
            {
                "ok": False,
                "code": "inspection_failed",
                "message": "PDF inspection failed safely",
            }
        )
        return 0
    _write({"ok": True, "inspection": asdict(inspection)})
    return 0


def _write(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    raise SystemExit(main())
