# Ingestion initialization profile

Run `2026-11-30T21:15:32.303892+00:00` on `macOS-27.0.1-arm64-arm-64bit` with Python `3.12.13`.

This compares the former eager adapter construction policy with lazy construction. It is a single local diagnostic run, not a general speed claim. Optional model calls and downloads were disabled; therefore model startup spans were not exercised unless a fixture selected an optional parser.

| Mode | Pass | Wall s | Peak bytes | Parser hits | Storage hits | Failures | Parsers initialized |
|---|---|---:|---:|---:|---:|---:|---|
| eager_reference | cold | 0.109792 | 1145479 | 0 | 0 | 1 | docling, pymupdf, vlm |
| eager_reference | warm | 0.103785 | 1107955 | 0 | 3 | 1 | docling, pymupdf, vlm |
| lazy | cold | 0.103195 | 1111867 | 0 | 0 | 1 | pymupdf, vlm |
| lazy | warm | 0.103819 | 1107431 | 0 | 3 | 1 | pymupdf, vlm |

Quality/failure parity: `True`; chunk parity: `True`.

Fixtures:

- `eval/datasets/pdf/synthetic-clean-00.pdf` (`f02c1f786c64fd8ceff3e0def82297a28c46b7838cfc70c4f14c92b70e66dbde`)
- `eval/datasets/pdf/synthetic-bilingual-00.pdf` (`cb1f68b95829b56aabb3d86e3911c6fd8ff1b1ff6ce4f99fcdb5d7205be5f150`)
- `eval/datasets/pdf/synthetic-receipt-00.pdf` (`29ba8189f78882262043df6a971dc3c55d040055d668bdc82e46bd2bfcd76696`)

Reproduce with `uv run python -m eval.profile_ingestion`. The JSON artifact contains every structured span and its attributes.

Brutal limitation: this fixture subset happened to exercise only the selected routes shown above. It proves unused adapters are not initialized and verifies output parity; it does not prove a statistically significant latency or memory improvement, nor does it characterize real Docling/Ollama startup.
