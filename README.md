# Unmess

[![CI](https://github.com/DineshDhanoki/unmess/actions/workflows/ci.yml/badge.svg)](https://github.com/DineshDhanoki/unmess/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python 3.11–3.12](https://img.shields.io/badge/Python-3.11%E2%80%933.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Local first](https://img.shields.io/badge/Privacy-local--first-0F766E)](#what-happens-to-the-document)
[![Agensi skill](https://img.shields.io/badge/Agensi-skill%20listed-6D5DFC)](https://www.agensi.io/skills?search=unmess)

### The local-first evidence layer for document AI

**Turn messy PDFs into structured, inspectable, citable chunks—and keep the document on your
machine.**

**[Try the live synthetic demo](https://unmess-demo.streamlit.app/)** ·
**[Use the free Agensi skill](https://www.agensi.io/skills?search=unmess)** ·
**[Contribute to Unmess](CONTRIBUTING.md)**

An invoice says the total is **INR 10,000**. But what if a table continues onto the next page, a
line was missed, or two unrelated tables were joined by mistake? A plausible answer is not enough.
People and agents need to inspect the evidence that produced it.

Unmess is an open-source Python project building that evidence layer. It wraps mature parsers,
preserves page and region provenance, creates retrieval-ready chunks, and measures where document
processing fails. The goal is ambitious: make private document intelligence easier to **trust**, not
merely easier to generate.

| Try it your way | Best for | Start here |
| --- | --- | --- |
| **Browser demo** | Seeing a real citation path in under a minute | [Run the synthetic demo](https://unmess-demo.streamlit.app/) |
| **Local Python project** | Development, evaluation, and retrieval experiments | [Clone and run](#run-it-locally) |
| **Free agent skill** | Letting a compatible coding agent extract a user-selected PDF locally | [Find Unmess on Agensi](https://www.agensi.io/skills?search=unmess) |

## Why Unmess has room to become important

Document AI has many excellent parsers and increasingly capable models. The difficult gap is what
happens **after** extraction: retaining evidence, detecting weak output, testing retrieval, and
giving a reviewer a clear path back to the source. Unmess is designed around that gap.

- **Evidence before confidence.** Chunks retain source pages, normalized regions, parser details,
  and hashes so downstream answers can be inspected instead of accepted on faith.
- **Private by default.** The core demo and packaged skill run locally and make no remote model call.
- **Evaluation before marketing.** Synthetic benchmarks preserve failed criteria and limitations;
  the project does not turn partial experiments into production claims.
- **Built to compose.** Parser, embedding, storage, retrieval, and reranking boundaries are explicit
  so contributors can improve one layer without rewriting the entire system.
- **Real-world document focus.** The roadmap includes tables, scans, Indian invoices and GST-style
  documents, and bilingual English/Hindi layouts—areas where clean-text demos are not enough.
- **Agent-ready distribution.** Unmess is now both a Python repository and a listed skill, creating a
  direct path from open-source improvement to useful agent workflows.

Today the repository includes local extraction, structure-aware chunking, provenance, quality and
review signals, synthetic evaluation, hybrid retrieval components, and a Phase 3b retrieval
benchmark. A complete service, public search API, and review UI remain future work.

## See the evidence, then try it

This is a real output of the local demo using a **fictional GST-style invoice included in the repository**:

<img src="docs/images/synthetic-invoice-highlight.png" width="680" alt="Synthetic GST invoice page with an orange outline and yellow shading over the cited source chunk, including the fictional seller and Total INR 10,000." />

The demo extracts `Total INR: 10,000`, records page 1 as its source, and can render the cited **chunk** on that page. The highlighted area is deliberately broader than the total line; it shows the region represented by the current chunk, not a claim that Unmess identified the exact answer text. The invoice is synthetic. No document is uploaded, and this demo makes no model or network call.

Prefer a browser? [Try the public synthetic demo](https://unmess-demo.streamlit.app/) and choose among three fictional invoices. Press **Run the real pipeline** to use the same Python parsing path. It has no file upload. The [live demo guide](docs/live-demo.md) explains how to run it locally.

## Run it locally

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

**Unmess is now listed as the free _“Unmess: Local PDF Text Extractor with Citations”_ skill on
[Agensi](https://www.agensi.io/skills?search=unmess).** This makes the repository's guarded local
workflow discoverable to people using compatible coding agents, while keeping the implementation
open for inspection and improvement here on GitHub.

The root [SKILL.md](SKILL.md) teaches an agent to run the local extraction path on one explicitly
selected PDF and return citable JSON. The skill keeps document content local, refuses implicit
overwrites, applies bounded PDF inspection, and flags pages without embedded text for review. Its
scope is intentionally narrow: it does not claim OCR support for scan-only documents, remote
uploads, question answering, or production accuracy.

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

The marketplace listing is free. If you try it, please [share what worked or failed](https://github.com/DineshDhanoki/unmess/issues/new/choose).
Useful, reproducible feedback is a contribution.

## The project, honestly

| Available in this repository | Still to build |
| --- | --- |
| Bounded local PDF skill; PyMuPDF adapter; optional Docling and local vision adapters; page routing and quality signals | A complete ingestion service and background jobs |
| Structure-aware chunks, conservative table stitching, source provenance, optional local encoding, Qdrant hybrid RRF search, and optional local reranking | Versioned search, citation, and answer-generation APIs |
| Synthetic corpora, parsing evaluations, and a chunk-grounded Phase 3b retrieval benchmark | Review UI, MCP tools, release proof, and real-document validation results |

The [roadmap](ROADMAP.md) describes the planned sequence. Measurements so far use synthetic data and have [known limitations](EVAL.md); they are not production accuracy or speed claims. Optional parsers and local models require extra setup. The demo above deliberately avoids them.

## Build it with us

Unmess can become foundational infrastructure only if it is shaped by more than one perspective.
We welcome first-time contributors, experienced maintainers, researchers, designers, technical
writers, document-processing practitioners, and people who simply found a PDF that broke a
workflow. You do not need to understand the whole architecture to improve one honest part of it.

| If you care about… | Active direction | What your contribution could unlock |
| --- | --- | --- |
| **Python, APIs, and workers** | [Phase 4 service issues](https://github.com/DineshDhanoki/unmess/issues?q=is%3Aissue+is%3Aopen+label%3A%22phase%3A+4%22) | A reliable path from local library to asynchronous application service |
| **Security and privacy** | [Bound untrusted PDF processing (#34)](https://github.com/DineshDhanoki/unmess/issues/34) | Safer handling of hostile, oversized, or malformed inputs |
| **Retrieval and evaluation** | [Retrieval benchmark follow-up (#7)](https://github.com/DineshDhanoki/unmess/issues/7) | Better evidence about what retrieval systems get right and wrong |
| **UX and accessibility** | [Local review queue (#15)](https://github.com/DineshDhanoki/unmess/issues/15) | A humane way to inspect weak pages and cited source regions |
| **Agents and interoperability** | [Local MCP tools (#16)](https://github.com/DineshDhanoki/unmess/issues/16) | Secure ingest, search, and citation tools for agent workflows |
| **Docs, testing, and community** | [Browse every open issue](https://github.com/DineshDhanoki/unmess/issues) | Clearer onboarding, stronger synthetic fixtures, and reproducible bug reports |

Start with the [contribution guide](CONTRIBUTING.md), then comment on an issue before investing in
a large change. Some roadmap issues are intentionally blocked until their prerequisites are ready;
their labels are the source of truth. For a smaller entry point, check the
[good first issue queue](https://github.com/DineshDhanoki/unmess/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
or [open a focused proposal](https://github.com/DineshDhanoki/unmess/issues/new/choose). If you have
a question or a story about an answer you could not verify, join the
[welcome discussion](https://github.com/DineshDhanoki/unmess/discussions/20).

Contributions do not have to be code. A minimal reproduction, clearer explanation, accessibility
review, benchmark critique, or new synthetic failure case can move the project forward. You do
**not** need to supply real documents; every shared fixture must be synthetic.

If the mission resonates, **star the repository, try the skill, share the demo, or contribute one
well-scoped improvement.** A trustworthy document stack will be built one inspectable result—and
one honest pull request—at a time.

## Deeper setup

The normal contribution checks are `make lint`, `make format-check`, `make typecheck`, and `make test`. The reproducibility tests need a pinned Noto Sans Devanagari font; run `bash scripts/pull_font.sh` first in a Bash environment. Docker is only needed for infrastructure work: `make up` starts Qdrant and Redis, **not** a working Unmess app. See [CONTRIBUTING.md](CONTRIBUTING.md) for the exact path and [EVAL.md](EVAL.md) for evaluation rules.

Apache License 2.0. See [LICENSE](LICENSE).
