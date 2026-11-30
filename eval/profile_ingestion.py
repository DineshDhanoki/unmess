"""Reproducible cold/warm ingestion profile for the lazy-parser optimization."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

import pymupdf

from unmess.chunking.structure_aware import chunk_pages
from unmess.config import Settings
from unmess.observability import TimingSpan, TimingTrace
from unmess.parsing.base import ParsedPage
from unmess.parsing.router import PageRouter
from unmess.parsing.vlm_parser import PROMPT_VERSION, VLMParser
from unmess.store.dedupe import DedupeStore, hash_file, hash_page

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = (
    ROOT / "eval/datasets/pdf/synthetic-clean-00.pdf",
    ROOT / "eval/datasets/pdf/synthetic-bilingual-00.pdf",
    ROOT / "eval/datasets/pdf/synthetic-receipt-00.pdf",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ingest(
    router: PageRouter, store: DedupeStore, trace: TimingTrace
) -> tuple[list[ParsedPage], list[str], int]:
    pages: list[ParsedPage] = []
    chunk_hashes: list[str] = []
    storage_hits = 0
    for pdf in FIXTURES:
        with pymupdf.open(pdf) as document:
            page_count = len(document)
        parsed = [router.parse_page(pdf, number) for number in range(1, page_count + 1)]
        pages.extend(parsed)
        page_hashes = {page.page_number: hash_page(page.text.encode()) for page in parsed}
        file_digest = hash_file(pdf)
        chunks = chunk_pages(
            parsed,
            file_hash=file_digest,
            page_hashes=page_hashes,
            trace=trace,
        )
        plan = store.plan(pdf.stem, file_digest, page_hashes, trace=trace)
        storage_hits += int(plan.unchanged)
        store.commit(pdf.stem, file_digest, page_hashes, chunks, plan, trace=trace)
        chunk_hashes.extend(chunk.content_hash for chunk in chunks)
    return pages, sorted(chunk_hashes), storage_hits


def _pass(
    router: PageRouter,
    store: DedupeStore,
    trace: TimingTrace,
    span_start: int,
) -> dict[str, Any]:
    started = perf_counter()
    pages, chunk_hashes, storage_hits = _ingest(router, store, trace)
    wall_time = perf_counter() - started
    spans = trace.spans[span_start:]
    return {
        "wall_time_s": wall_time,
        "peak_memory_bytes": tracemalloc.get_traced_memory()[1],
        "cache_hits": {
            "parser": sum(page.cache_hit for page in pages),
            "storage": storage_hits,
        },
        "outcome": {
            "pages": len(pages),
            "failures": sum(not page.success for page in pages),
            "parsers": [page.parser_name for page in pages],
            "quality_scores": [page.quality_score for page in pages],
            "review_reasons": [page.review_reasons for page in pages],
            "chunk_hashes": chunk_hashes,
        },
        "span_totals_s": _span_totals(spans),
        "spans": [span.as_dict() for span in spans],
    }


def _span_totals(spans: list[TimingSpan]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for span in spans:
        totals[span.name] = totals.get(span.name, 0.0) + span.duration_s
    return totals


def _mode(preload_parsers: bool) -> dict[str, Any]:
    settings = Settings(vision_cache_reads=False)
    trace = TimingTrace()
    store = DedupeStore()
    tracemalloc.start()
    cold_started = perf_counter()
    router = PageRouter(
        settings,
        parser_factories={
            "vlm": lambda: VLMParser(settings, allow_model_calls=False),
        },
        trace=trace,
        preload_parsers=preload_parsers,
    )
    cold = _pass(router, store, trace, 0)
    cold["wall_time_s"] = perf_counter() - cold_started
    cold["peak_memory_bytes"] = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    tracemalloc.start()
    warm = _pass(router, store, trace, len(trace.spans))
    tracemalloc.stop()
    return {
        "initialization": "eager_reference" if preload_parsers else "lazy",
        "initialized_parsers": sorted(router.parsers),
        "cold": cold,
        "warm": warm,
    }


def _markdown(result: dict[str, Any]) -> str:
    eager = result["modes"]["eager_reference"]
    lazy = result["modes"]["lazy"]
    lines = [
        "# Ingestion initialization profile",
        "",
        f"Run `{result['run_date_utc']}` on `{result['environment']['platform']}` with Python "
        f"`{result['environment']['python']}`.",
        "",
        "This compares the former eager adapter construction policy with lazy construction. "
        "It is a single local diagnostic run, not a general speed claim. Optional model calls "
        "and downloads were disabled; therefore model startup spans were not exercised unless a "
        "fixture selected an optional parser.",
        "",
        "| Mode | Pass | Wall s | Peak bytes | Parser hits | Storage hits | Failures | "
        "Parsers initialized |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for mode in (eager, lazy):
        for pass_name in ("cold", "warm"):
            run = mode[pass_name]
            lines.append(
                f"| {mode['initialization']} | {pass_name} | {run['wall_time_s']:.6f} | "
                f"{run['peak_memory_bytes']} | {run['cache_hits']['parser']} | "
                f"{run['cache_hits']['storage']} | {run['outcome']['failures']} | "
                f"{', '.join(mode['initialized_parsers'])} |"
            )
    lines += [
        "",
        f"Quality/failure parity: `{result['parity']['quality_and_failures']}`; chunk parity: "
        f"`{result['parity']['chunks']}`.",
        "",
        "Fixtures:",
        "",
    ]
    lines.extend(f"- `{item['path']}` (`{item['sha256']}`)" for item in result["fixtures"])
    lines += [
        "",
        "Reproduce with `uv run python -m eval.profile_ingestion`. The JSON artifact contains "
        "every structured span and its attributes.",
        "",
        "Brutal limitation: this fixture subset happened to exercise only the selected routes "
        "shown above. It proves unused adapters are not initialized and verifies output parity; "
        "it does not prove a statistically significant latency or memory improvement, nor does "
        "it characterize real Docling/Ollama startup.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/eval")
    args = parser.parse_args()
    eager = _mode(preload_parsers=True)
    lazy = _mode(preload_parsers=False)
    result: dict[str, Any] = {
        "run_date_utc": datetime.now(UTC).isoformat(),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "model_revision": Settings().vision_model,
            "prompt_version": PROMPT_VERSION,
            "model_calls": "disabled",
            "model_downloads": "disabled; local-only policy",
            "runs_per_mode": {"cold": 1, "warm": 1},
        },
        "fixtures": [
            {"path": str(path.relative_to(ROOT)), "sha256": _sha256(path)} for path in FIXTURES
        ],
        "modes": {"eager_reference": eager, "lazy": lazy},
        "parity": {
            "quality_and_failures": eager["cold"]["outcome"] == lazy["cold"]["outcome"],
            "chunks": eager["cold"]["outcome"]["chunk_hashes"]
            == lazy["cold"]["outcome"]["chunk_hashes"],
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "ingestion-profile.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    (args.output_dir / "ingestion-profile.md").write_text(_markdown(result), encoding="utf-8")


if __name__ == "__main__":
    main()
