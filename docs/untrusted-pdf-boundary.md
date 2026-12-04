# Untrusted PDF inspection boundary

`unmess.security.inspect_pdf(path, settings)` is the required pre-ingest inspection contract for a
future upload/API or worker entry point. It runs PyMuPDF inspection in a disposable subprocess and
returns the source SHA-256, byte count, page count, maximum estimated page pixels, and estimated
total pixels.

The default limits are intentionally configurable rather than presented as universal safe values:

```dotenv
UNMESS_DOCUMENT_MAX_BYTES=104857600
UNMESS_DOCUMENT_MAX_PAGES=500
UNMESS_DOCUMENT_MAX_PAGE_PIXELS=40000000
UNMESS_DOCUMENT_MAX_TOTAL_PIXELS=500000000
UNMESS_DOCUMENT_INSPECTION_TIMEOUT_S=10
```

Rendered-pixel estimates use `UNMESS_VISION_RASTER_DPI`, because the local VLM path is the most
expensive raster consumer. Rejections have stable codes for non-files, symlinks, empty/large files,
missing signatures, malformed/encrypted/empty PDFs, excess pages or pixels, timeouts, and internal
inspection failure. Messages never include document content or its local path.

## What this does not prove

This boundary rejects common structural and resource extremes before parsing, but it is not a
complete sandbox. It does not currently enforce a hard child memory limit, scan for malware, or
isolate subsequent parser/model calls. File contents can also change between inspection and later
use. Phase 4 ingestion must copy an accepted file into a private managed directory, verify the
recorded hash, and run parsing with separate CPU, memory, timeout, cancellation, and cleanup rules.

No API/worker exists yet, so this module is deliberately not described as active upload protection.
It is a tested contract ready for those entry points.
