# Unmess

[![CI](https://github.com/DineshDhanoki/unmess/actions/workflows/ci.yml/badge.svg)](https://github.com/DineshDhanoki/unmess/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

**[Try the live synthetic demo](https://unmess-demo.streamlit.app/)** · [Find a good first issue](https://github.com/DineshDhanoki/unmess/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)

**Turn messy PDF pages into inspectable, citable chunks—locally.**

An invoice says the total is **INR 10,000**. But what if a table continues onto the next page, a line was missed, or two tables were joined by mistake? A plausible number is not enough. Someone needs to see the source that produced it.

Unmess is an open-source Python project building that evidence trail. It uses existing parsers, keeps page locations attached to extracted chunks, and tests where document processing fails. The mission is to make private document answers easier to **check**, not merely easier to generate. Today you can run extraction, chunking, provenance, evaluation, and optional local retrieval components. A complete search API and review UI are future work.

## See the evidence, then try it

This is a real output of the local demo using a **fictional GST-style invoice included in the repository**:

<img src="docs/images/synthetic-invoice-highlight.png" width="680" alt="Synthetic GST invoice page with an orange outline and yellow shading over the cited source chunk, including the fictional seller and Total INR 10,000." />

The demo extracts `Total INR: 10,000`, records page 1 as its source, and can render the cited **chunk** on that page. The highlighted area is deliberately broader than the total line; it shows the region represented by the current chunk, not a claim that Unmess identified the exact answer text. The invoice is synthetic. No document is uploaded, and this demo makes no model or network call.

Prefer a browser? [Try the public synthetic demo](https://unmess-demo.streamlit.app/) and choose among three fictional invoices. Press **Run the real pipeline** to use the same Python parsing path. It has no file upload. The [live demo guide](docs/live-demo.md) explains how to run it locally.

From a fresh clone, install [uv](https://docs.astral.sh/uv/) and Python 3.11 or 3.12, then run:

```bash
git clone https://github.com/DineshDhanoki/unmess.git
cd unmess
uv sync --dev --locked
uv run python -m scripts.demo
```

You should see output like:

```text
Unmess local demo — fictional invoice; no upload or model required
Input: eval/datasets/pdf/synthetic-gst_invoice-00.pdf
Parser: pymupdf
Extracted: Fictional seller: Demo Vendor 00; Total INR: 10,000
Citable chunk: text-9f029e03df396fd9b1da (page 1)
Current scope: extraction, chunking, and source provenance. Search and UI are planned.
```

### Five terms used in the demo

- **Chunk:** a manageable piece of extracted page content that stays together for inspection and, later, retrieval. In this demo, the chunk containing the fictional total is the unit linked back to the invoice page.
- **Provenance:** the recorded trail from extracted content back to its source, such as the document, page, parser, and page region. The demo uses that trail to report page 1 and render the source highlight.
- **Bounding box:** a rectangle that records where content appeared on a page. The orange outline shows the current chunk's box, which is intentionally broader than the exact total line.
- **Routing:** the current routing component can inspect each page and choose a parser suited to clean text, complex layouts, or scans. This small demo calls PyMuPDF directly, so it does not demonstrate parser selection.
- **Review gate:** current quality rules can flag a weak or failed page, with reasons, for later human checking. The flagging logic exists today; the full review interface is still planned.

See the [architecture](ARCHITECTURE.md) for the implemented and planned data flow, and the [evaluation notes](EVAL.md) for how routing and review behavior are measured on synthetic documents.

To save the highlighted preview yourself, run:

```bash
uv run python -m scripts.demo --highlight-output unmess-source.png
```

Open `unmess-source.png` and compare it with the [synthetic source PDF](eval/datasets/pdf/synthetic-gst_invoice-00.pdf). The output path is relative to your current directory and works on macOS, Linux, and Windows. Never commit a real invoice, receipt, ID, or customer document.

## What happens to the document?

```text
Bundled fictional PDF
       ↓  PyMuPDF adapter
Page content with source locations
       ↓  structure-aware chunking
Chunk linked to its source page and region
       ↓  local demo
Extracted total + optional highlighted preview
```

That is the path exercised by the demo. Other adapters, page-quality signals, table stitching, and synthetic evaluation code are also in the repository; they are not all exercised by this one command. The [architecture](ARCHITECTURE.md) explains how the pieces fit together, and the [evaluation notes](EVAL.md) explain what the current experiments can and cannot show.

## Use Unmess as an agent skill

The root [SKILL.md](SKILL.md) teaches compatible coding agents to run the same local extraction
path on an explicitly selected PDF and return citable JSON. The skill keeps document content local,
refuses implicit overwrites, applies bounded PDF inspection, and flags pages without embedded text
for review. It does not claim OCR support for scan-only documents.

Run the skill entry point directly:

```bash
uv run python scripts/process_pdf.py /absolute/path/input.pdf \
  --output /absolute/path/unmess-output.json
```

Build the small marketplace archive with only the required runtime modules and locked dependencies:

```bash
uv run python scripts/build_agensi_skill.py --output unmess-agensi-skill.zip
```

The generated ZIP places `SKILL.md` at its root and uses a minimal locked runtime instead of
carrying the repository's development and optional integration dependencies.

## The project, honestly

| Available in this repository | Still to build |
| --- | --- |
| PyMuPDF adapter, optional Docling and local vision adapters, page routing and quality signals | A complete ingestion service and background jobs |
| Structure-aware chunks, conservative table stitching, source provenance, optional local encoding, Qdrant hybrid RRF search, and optional local reranking | Retrieval evaluation and answer-generation APIs |
| Synthetic corpora, evaluation harnesses, and development reports | Review UI, MCP tools, and real-document validation results |

The [roadmap](ROADMAP.md) describes the planned sequence. Measurements so far use synthetic data and have [known limitations](EVAL.md); they are not production accuracy or speed claims. Optional parsers and local models require extra setup. The demo above deliberately avoids them.

## Build it with us

You do not need to own the whole architecture to make Unmess better. Pick a problem that matches the kind of work you enjoy:

| If you enjoy… | Start here | What your contribution would add |
| --- | --- | --- |
| Explaining technical ideas in plain language | [Explain five Unmess terms beside the demo (#18)](https://github.com/DineshDhanoki/unmess/issues/18) | Help a newcomer understand chunks, provenance, and review without reading the architecture first. |
| Designing tricky test cases | [Add synthetic table hard negatives (#3)](https://github.com/DineshDhanoki/unmess/issues/3) | Catch cases where unrelated tables could be joined by mistake. |
| Evaluation and failure analysis | [Test the review gate on more bad pages (#9)](https://github.com/DineshDhanoki/unmess/issues/9) | Show which synthetic failure types the current gate catches or misses. |

Check the issue before starting in case someone has claimed it. Comment there to coordinate, then use the [first contribution guide](CONTRIBUTING.md) for setup and PR steps. We review code and evidence together. If you have a question or a story about an answer you could not verify, join the [welcome discussion](https://github.com/DineshDhanoki/unmess/discussions/20).

The project especially welcomes people interested in document parsing, Python, evaluation, privacy, and bilingual or region-specific documents. You do **not** need to supply real documents. Every shared fixture must be synthetic.

## Deeper setup

The normal contribution checks are `make lint`, `make format-check`, `make typecheck`, and `make test`. The reproducibility tests need a pinned Noto Sans Devanagari font; run `bash scripts/pull_font.sh` first in a Bash environment. Docker is only needed for infrastructure work: `make up` starts Qdrant and Redis, **not** a working Unmess app. See [CONTRIBUTING.md](CONTRIBUTING.md) for the exact path and [EVAL.md](EVAL.md) for evaluation rules.

Apache License 2.0. See [LICENSE](LICENSE).
