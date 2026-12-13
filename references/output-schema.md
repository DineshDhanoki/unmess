# Output schema

`scripts/process_pdf.py` writes one UTF-8 JSON object with these top-level fields:

- `schema_version`: currently `1`.
- `status`: `ok` after inspection and extraction complete.
- `document`: privacy-limited metadata: SHA-256, byte count, page count, and rendered-pixel bounds.
- `pipeline`: parser and chunker identifiers plus the package version.
- `review_required`: true when a page has no extractable embedded text or no chunks were produced.
- `review_reasons`: stable warnings such as `page_2_no_extractable_text`.
- `pages`: per-page parser status and extracted character count. Raw text is held in chunks.
- `chunks`: ordered extraction records.

Each chunk contains:

- `chunk_id`, `kind`, and `markdown`;
- `page_numbers` and normalized `bboxes` (`x0`, `y0`, `x1`, `y1` range from 0 to 1);
- `section_path`, `parser_names`, `content_hash`, `file_hash`, `page_hashes`, and `block_ids`;
- `structured_table` when `kind` is `table`, otherwise null.

The JSON does not contain the source filesystem path or filename. Inspection failures are emitted
to stderr as a small JSON object with `status: "rejected"`, a stable `code`, and a privacy-safe
message. Processing failures use `status: "error"` and never echo document content.
