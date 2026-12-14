---
name: unmess
description: Process user-authorized local PDFs into structured text chunks with source pages, normalized bounding boxes, hashes, and review warnings. Use for local PDF extraction, chunking, and citation inspection; do not use for non-PDF files, remote uploads, or unsupported OCR-accuracy claims.
---

# Unmess

Use the bundled local pipeline to extract inspectable chunks from a PDF without uploading the
document or calling a remote service.

## Run

Require an explicit local PDF path and a new output path from the user's request or current task
context. Do not scan directories or infer a broad input location.

Install the locked environment once when needed:

```bash
uv sync --locked
```

Process a PDF from the repository or unpacked skill directory:

```bash
uv run python scripts/process_pdf.py /absolute/path/input.pdf \
  --output /absolute/path/unmess-output.json
```

Python 3.11 or 3.12 and [`uv`](https://docs.astral.sh/uv/) are required.

## Interpret the result

- Treat `status: "ok"` as successful bounded extraction, not proof that every page was understood.
- Read `review_required` and `review_reasons` before using extracted text.
- Cite claims with the corresponding `chunk_id`, `page_numbers`, and `bboxes`.
- Treat each bounding box as the source region represented by the chunk, not an exact answer span.
- If a page has no embedded text or no chunks were produced, report that review or a separately
  configured OCR/parser workflow is required. Never invent missing content.
- Read [references/output-schema.md](references/output-schema.md) when consuming the JSON
  programmatically or explaining its fields.

Summarize the outcome and return the output file path. Do not paste an entire document into chat
unless the user asks for that content.

## Safety and boundaries

- Process only PDFs the user is authorized to access.
- Keep input and output local. The provided command makes no network call.
- The pipeline snapshots the input, then rejects symlinks, encrypted or malformed PDFs, and
  documents above bounded byte, page, or rendered-pixel limits.
- Never place document text, paths, or filenames in telemetry, external tools, or remote services.
- Output JSON can contain sensitive document text; do not commit it or place it in a shared folder
  without permission.
- Do not overwrite an existing output unless the user explicitly authorizes replacement and
  `--force` is supplied.
- This entry point uses embedded-text PyMuPDF extraction. It does not claim production OCR,
  retrieval, question answering, or benchmark-level accuracy.
