"""Phase 3b DEV retrieval benchmark: lexical baselines versus the Qdrant hybrid pipeline.

    uv run python -m eval_phase3b.run_dev            # all systems whose models are available
    uv run python -m eval_phase3b.run_dev --skip-models   # lexical systems only

Systems that cannot run (model files or Qdrant missing) are reported as `unavailable` with a
reason; they are never scored as zero and never silently dropped. The runner opens DEV only;
the original TEST split is contaminated and excluded from confirmation use.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import statistics
import subprocess
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from time import perf_counter
from typing import Any

from qdrant_client import QdrantClient

from eval.metrics.bootstrap import document_bootstrap_ci
from eval_phase3b.corpus import (
    CHUNK_OVERLAP_WORDS,
    CHUNK_TARGET_WORDS,
    Corpus,
    Ranked,
    build_corpus,
)
from eval_phase3b.grounding import (
    citation_correct_at_1,
    context_hit,
    is_relevant,
    wrong_document_value_at_1,
)
from eval_phase3b.queries import (
    DEFAULT_QUERIES,
    EXCLUDED_CATEGORIES,
    HARD_QUERY_TYPES,
    QueryRecord,
    file_sha256,
    in_scope_dev_documents,
    load_queries,
)
from eval_phase3b.systems import (
    ALL_SYSTEMS,
    LEXICAL_SYSTEMS,
    MODEL_SYSTEMS,
    Bm25System,
    ModelSuite,
    build_lexical_systems,
)
from unmess.config import Settings
from unmess.embeddings.encoder import ChunkEncoder, EncodingError, LocalChunkEncoder
from unmess.retrieval.reranker import LocalReranker

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
CRITERIA_DOC = ROOT.parent / "docs" / "eval" / "phase3b-criteria.md"
TOP_K = 10
K_VALUES = (1, 3, 10)
BOOTSTRAP_SEED = 20261010
COLLECTION = "unmess_phase3b_dev"
METRICS = (
    "recall@1",
    "recall@3",
    "recall@10",
    "mrr@10",
    "document_recall@1",
    "context_hit@1",
    "context_hit@3",
    "citation_correct@1",
    "grounded@1",
    "wrong_document_value@1",
    "empty_result",
)

# Thresholds registered in docs/eval/phase3b-criteria.md before any result was produced.
HYBRID_MARGIN_OVER_BM25 = 0.05
HYBRID_TOLERANCE_VS_COMPONENTS = 0.02
RERANK_MRR_MARGIN = 0.02
CITATION_FLOOR = 0.90
RUN_STARTED = perf_counter()


def _grade(query: QueryRecord, ranked: Sequence[Ranked]) -> dict[str, float]:
    top = list(ranked[:TOP_K])
    first_relevant = next((i for i, item in enumerate(top, 1) if is_relevant(item, query)), None)
    first_document = next(
        (i for i, item in enumerate(top, 1) if item.document_id == query.document_id), None
    )
    l1_at_1 = context_hit(query, top, 1)
    l2_at_1 = citation_correct_at_1(query, top)
    return {
        "recall@1": float(first_relevant is not None and first_relevant <= 1),
        "recall@3": float(first_relevant is not None and first_relevant <= 3),
        "recall@10": float(first_relevant is not None),
        "mrr@10": 0.0 if first_relevant is None else 1.0 / first_relevant,
        "document_recall@1": float(first_document == 1),
        "context_hit@1": float(l1_at_1),
        "context_hit@3": float(context_hit(query, top, 3)),
        "citation_correct@1": float(l2_at_1),
        "grounded@1": float(l1_at_1 and l2_at_1),
        "wrong_document_value@1": float(wrong_document_value_at_1(query, top)),
        "empty_result": float(not top),
    }


def _mean(rows: list[dict[str, Any]], metric: str) -> float | None:
    values = [float(row[metric]) for row in rows]
    return statistics.mean(values) if values else None


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"queries": len(rows)}
    for metric in METRICS:
        summary[metric] = _mean(rows, metric)
    return summary


def _grouped(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[key])].append(row)
    return {name: _summarize(items) for name, items in sorted(groups.items())}


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * (len(ordered) - 1) + 0.5))]


def _latency(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {"median": statistics.median(values), "p95": _percentile(values, 0.95)}


def _document_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["document_id"]].append(row)
    return [
        {metric: _mean(items, metric) for metric in ("recall@3", "mrr@10")}
        for items in grouped.values()
    ]


def _system_report(
    rows: list[dict[str, Any]], latencies: list[float], latency_scope: str
) -> dict[str, Any]:
    hard = [row for row in rows if row["query_type"] in HARD_QUERY_TYPES]
    documents = _document_rows(hard)
    return {
        "status": "evaluated",
        "overall": _summarize(rows),
        "hard": _summarize(hard),
        "by_type": _grouped(rows, "query_type"),
        "by_category": _grouped(hard, "category"),
        "by_language": _grouped(hard, "language"),
        "hard_ci": {
            metric: document_bootstrap_ci(documents, metric, seed=BOOTSTRAP_SEED)
            for metric in ("recall@3", "mrr@10")
        },
        "latency_ms": _latency(latencies),
        "latency_scope": latency_scope,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


class ModelSetup:
    """Everything needed to run the model systems, or the reason they cannot run."""

    def __init__(
        self,
        suite: ModelSuite | None,
        reason: str | None,
        description: dict[str, Any],
    ) -> None:
        self.suite = suite
        self.reason = reason
        self.description = description


def _progress(message: str) -> None:
    print(f"[{perf_counter() - RUN_STARTED:.0f}s] {message}", file=sys.stderr, flush=True)


def _qdrant_server_version(client: QdrantClient) -> str:
    try:
        return str(client.info().version)
    except Exception:
        return "in-memory-or-unreported"


def prepare_models(
    corpus: Corpus,
    settings: Settings,
    *,
    client: QdrantClient | None = None,
    encoder: ChunkEncoder | None = None,
    reranker: LocalReranker | None = None,
) -> ModelSetup:
    """Build the Qdrant-backed suite; return the failure reason instead of raising."""
    try:
        active_encoder = encoder or LocalChunkEncoder.from_settings(
            settings.model_copy(update={"embed_enabled": True})
        )
    except EncodingError as exc:
        return ModelSetup(None, f"encoder_unavailable: {exc}", {})
    active_reranker = reranker or LocalReranker.from_settings(
        settings.model_copy(update={"rerank_enabled": True})
    )
    try:
        active_client = client or QdrantClient(
            url=str(settings.qdrant_url), timeout=settings.qdrant_timeout_s
        )
        active_client.get_collections()
    except Exception as exc:
        return ModelSetup(None, f"qdrant_unreachable: {type(exc).__name__}", {})
    suite = ModelSuite.create(
        active_client,
        collection=COLLECTION,
        encoder=active_encoder,
        reranker=active_reranker,
        pool_size=len(corpus.chunks),
        rrf_k=settings.retrieval_rrf_k,
    )
    _progress(f"indexing {len(corpus.chunks)} chunks (encoding on CPU)")
    suite.index(corpus.chunks)
    _progress("indexing done")
    metadata = active_encoder.metadata
    description = {
        "embedding_provider": metadata.provider,
        "embedding_model": metadata.model,
        "embedding_revision": metadata.revision,
        "dense_dimension": metadata.dense_dimension,
        "sparse_dimension": metadata.sparse_dimension,
        "representation_version": metadata.representation_version,
        "rrf_k": settings.retrieval_rrf_k,
        "rerank_model": active_reranker.model if active_reranker.enabled else None,
        "rerank_revision": active_reranker.revision if active_reranker.enabled else None,
        "rerank_candidate_limit": active_reranker.candidate_limit,
        "rerank_backend_loaded": active_reranker.backend is not None,
        "qdrant_collection": COLLECTION,
        "indexed_chunks": suite.indexed_chunks,
        "qdrant_server_version": _qdrant_server_version(active_client),
    }
    return ModelSetup(suite, None, description)


def run_systems(
    queries: Sequence[QueryRecord],
    corpus: Corpus,
    models: ModelSetup,
) -> dict[str, Any]:
    lexical: dict[str, Bm25System] = build_lexical_systems(corpus.chunks, corpus.naive_chunks)
    rows: dict[str, list[dict[str, Any]]] = {name: [] for name in ALL_SYSTEMS}
    latencies: dict[str, list[float]] = {name: [] for name in ALL_SYSTEMS}
    failures: dict[str, int] = {"hybrid_rerank": 0}
    for position, query in enumerate(queries, start=1):
        if position == 1 or position % 10 == 0 or position == len(queries):
            _progress(f"query {position}/{len(queries)}")
        base = {
            "query_id": query.query_id,
            "query_type": query.query_type,
            "category": query.category,
            "language": query.language,
            "document_id": query.document_id,
        }
        for name in LEXICAL_SYSTEMS:
            started = perf_counter()
            ranked = lexical[name].rank(query.text, TOP_K)
            latencies[name].append((perf_counter() - started) * 1000)
            rows[name].append({**base, **_grade(query, ranked)})
        if models.suite is None:
            continue
        found = models.suite.search(query.text)
        shared_ms = found.encode_ms + found.search_ms
        for name in ("dense", "sparse", "hybrid_rrf"):
            rows[name].append({**base, **_grade(query, found.rankings[name])})
            latencies[name].append(shared_ms)
        if "hybrid_rerank" in found.rankings:
            rows["hybrid_rerank"].append({**base, **_grade(query, found.rankings["hybrid_rerank"])})
            latencies["hybrid_rerank"].append(shared_ms + found.rerank_ms)
        else:
            failures["hybrid_rerank"] += 1

    systems: dict[str, Any] = {}
    for name in LEXICAL_SYSTEMS:
        systems[name] = _system_report(rows[name], latencies[name], "independent end-to-end search")
    for name in MODEL_SYSTEMS:
        if models.suite is None:
            systems[name] = _unavailable(models.reason or "models_not_requested")
        elif name == "hybrid_rerank" and failures["hybrid_rerank"]:
            systems[name] = _unavailable(
                f"reranker not applied on {failures['hybrid_rerank']} of {len(queries)} queries "
                f"({models.suite.rerank_statuses})"
            )
        else:
            scope = (
                "shared query encoding plus one hybrid Qdrant search"
                if name != "hybrid_rerank"
                else "shared query encoding and hybrid search plus cross-encoder reranking"
            )
            systems[name] = _system_report(rows[name], latencies[name], scope)
    return systems


def _hard(systems: dict[str, Any], name: str, metric: str) -> float | None:
    system = systems[name]
    if system["status"] != "evaluated":
        return None
    value = system["hard"][metric]
    return None if value is None else float(value)


def _verdict(passed: bool | None, detail: str) -> dict[str, str]:
    status = "NOT_EVALUATED" if passed is None else ("PASS" if passed else "FAIL")
    return {"status": status, "detail": detail}


def evaluate_criteria(systems: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Apply the thresholds registered in docs/eval/phase3b-criteria.md to hard queries."""
    fixed = _hard(systems, "bm25_fixed", "recall@3")
    bm25 = _hard(systems, "bm25_unmess", "recall@3")
    dense = _hard(systems, "dense", "recall@3")
    sparse = _hard(systems, "sparse", "recall@3")
    hybrid = _hard(systems, "hybrid_rrf", "recall@3")
    hybrid_mrr = _hard(systems, "hybrid_rrf", "mrr@10")
    rerank_mrr = _hard(systems, "hybrid_rerank", "mrr@10")
    verdicts: dict[str, dict[str, str]] = {}
    verdicts["C1_chunking_not_worse_than_fixed"] = _verdict(
        None if fixed is None or bm25 is None else bm25 >= fixed,
        f"bm25_unmess recall@3={bm25}, bm25_fixed recall@3={fixed}",
    )
    verdicts["C2_hybrid_beats_bm25"] = _verdict(
        None if hybrid is None or bm25 is None else hybrid >= bm25 + HYBRID_MARGIN_OVER_BM25,
        f"hybrid_rrf recall@3={hybrid}, bm25_unmess recall@3={bm25}, "
        f"required margin={HYBRID_MARGIN_OVER_BM25}",
    )
    components = [value for value in (dense, sparse) if value is not None]
    verdicts["C3_hybrid_not_worse_than_components"] = _verdict(
        None
        if hybrid is None or len(components) < 2
        else hybrid >= max(components) - HYBRID_TOLERANCE_VS_COMPONENTS,
        f"hybrid_rrf recall@3={hybrid}, dense={dense}, sparse={sparse}, "
        f"tolerance={HYBRID_TOLERANCE_VS_COMPONENTS}",
    )
    verdicts["C4_rerank_improves_mrr"] = _verdict(
        None
        if hybrid_mrr is None or rerank_mrr is None
        else rerank_mrr >= hybrid_mrr + RERANK_MRR_MARGIN,
        f"hybrid_rerank mrr@10={rerank_mrr}, hybrid_rrf mrr@10={hybrid_mrr}, "
        f"required margin={RERANK_MRR_MARGIN}",
    )
    scored = {
        name: _hard(systems, name, "mrr@10")
        for name in MODEL_SYSTEMS
        if _hard(systems, name, "mrr@10") is not None
    }
    if scored:
        best = max(scored, key=lambda name: scored[name] or 0.0)
        citation = _hard(systems, best, "citation_correct@1")
        verdicts["C5_top1_citation_floor"] = _verdict(
            None if citation is None else citation >= CITATION_FLOOR,
            f"best model system by mrr@10 is {best}; citation_correct@1={citation}, "
            f"floor={CITATION_FLOOR}",
        )
    else:
        verdicts["C5_top1_citation_floor"] = _verdict(None, "no model system was evaluated")
    return verdicts


def find_regressions(systems: dict[str, Any]) -> list[str]:
    """List every query type where a model system scores below plain BM25 on recall@3."""
    notes: list[str] = []
    baseline = systems["bm25_unmess"]["by_type"]
    for name in MODEL_SYSTEMS:
        system = systems[name]
        if system["status"] != "evaluated":
            continue
        for kind, values in system["by_type"].items():
            reference = baseline.get(kind)
            if reference and values["recall@3"] < reference["recall@3"]:
                notes.append(
                    f"{name} recall@3 {values['recall@3']:.3f} < bm25_unmess "
                    f"{reference['recall@3']:.3f} on `{kind}` ({values['queries']} queries)"
                )
    return notes


def evaluate(
    *,
    queries_path: Path = DEFAULT_QUERIES,
    settings: Settings | None = None,
    use_models: bool = True,
    client: QdrantClient | None = None,
    encoder: ChunkEncoder | None = None,
    reranker: LocalReranker | None = None,
) -> dict[str, Any]:
    active = settings or Settings()
    queries = load_queries(queries_path)
    documents = in_scope_dev_documents()
    corpus = build_corpus(documents)
    if use_models:
        models = prepare_models(corpus, active, client=client, encoder=encoder, reranker=reranker)
    else:
        models = ModelSetup(None, "models_not_requested (--skip-models)", {})
    systems = run_systems(queries, corpus, models)
    documents_without_chunks = [
        doc_id for doc_id in corpus.document_ids if not corpus.chunks_for(doc_id)
    ]
    chunks_per_document = [len(corpus.chunks_for(doc_id)) for doc_id in corpus.document_ids]
    return {
        "split": "dev",
        "queries_sha256": file_sha256(queries_path),
        "criteria_sha256": hashlib.sha256(CRITERIA_DOC.read_bytes()).hexdigest()
        if CRITERIA_DOC.is_file()
        else None,
        "pool": {
            "documents": len(corpus.document_ids),
            "unmess_chunks": len(corpus.chunks),
            "fixed_chunks": len(corpus.naive_chunks),
            "documents_without_chunks": documents_without_chunks,
            "min_chunks_per_document": min(chunks_per_document, default=0),
            "max_chunks_per_document": max(chunks_per_document, default=0),
            "excluded_categories": EXCLUDED_CATEGORIES,
        },
        "queries": {
            "total": len(queries),
            "hard": sum(query.query_type in HARD_QUERY_TYPES for query in queries),
        },
        "config": {
            "top_k": TOP_K,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "retrieval_unit": (
                "source-aligned chunks with an 8-word target; fixed baseline uses the same budget"
            ),
            "fixed_chunk_words": CHUNK_TARGET_WORDS,
            "fixed_chunk_overlap": CHUNK_OVERLAP_WORDS,
            "structure_chunk_target_words": CHUNK_TARGET_WORDS,
            "structure_chunk_overlap_words": CHUNK_OVERLAP_WORDS,
            "runtime": runtime_metadata(),
            "models": models.description,
        },
        "systems": systems,
        "criteria": evaluate_criteria(systems),
        "regressions": find_regressions(systems),
    }


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _memory_bytes() -> int | None:
    try:
        return int(os.sysconf("SC_PHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE"))
    except (OSError, ValueError, KeyError):
        return None


def _git_revision() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT.parent,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else "unavailable"


def runtime_metadata() -> dict[str, Any]:
    lock = ROOT.parent / "uv.lock"
    return {
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu": platform.processor() or platform.machine(),
        "logical_cpu_count": os.cpu_count(),
        "ram_bytes": _memory_bytes(),
        "python": platform.python_version(),
        "qdrant_client": importlib.metadata.version("qdrant-client"),
        "uv_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
        "git_revision": _git_revision(),
    }


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 3b DEV retrieval benchmark",
        "",
        "Synthetic DEV data only. This runner opens DEV only. The original TEST split is marked "
        "contaminated and is not valid confirmation evidence. These numbers describe a templated "
        "synthetic corpus and are **not** evidence about real documents.",
        "",
        f"- Queries file SHA-256: `{report['queries_sha256']}`",
        f"- Criteria file SHA-256: `{report['criteria_sha256']}`",
        f"- Pool: {report['pool']['documents']} documents, {report['pool']['unmess_chunks']} "
        f"structure-aware chunks, {report['pool']['fixed_chunks']} fixed-size chunks",
        f"- Queries: {report['queries']['total']} total, {report['queries']['hard']} hard "
        "(everything except `original`)",
        f"- Documents with zero chunks: {report['pool']['documents_without_chunks'] or 'none'}",
        f"- Chunks per document: {report['pool']['min_chunks_per_document']} to "
        f"{report['pool']['max_chunks_per_document']}",
        f"- Retrieval unit: {report['config']['retrieval_unit']}",
        "",
        "Excluded categories (not in the pool or the queries):",
        "",
    ]
    lines += [
        f"- `{name}`: {reason}" for name, reason in report["pool"]["excluded_categories"].items()
    ]
    lines += ["", "## Criteria", "", "| Criterion | Status | Evidence |", "|---|---|---|"]
    for name, verdict in report["criteria"].items():
        lines.append(f"| {name} | {verdict['status']} | {verdict['detail']} |")
    lines += ["", "## Hard queries (all systems)", ""]
    lines += [
        "| System | R@1 | R@3 | R@10 | MRR@10 | Doc R@1 | Context hit@3 | Citation@1 | "
        "Grounded@1 | Wrong-doc value@1 | Median ms | p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ALL_SYSTEMS:
        system = report["systems"][name]
        if system["status"] != "evaluated":
            lines.append(f"| {name} | unavailable: {system['reason']} |" + " |" * 11)
            continue
        hard = system["hard"]
        latency = system["latency_ms"] or {"median": None, "p95": None}
        lines.append(
            f"| {name} | {_fmt(hard['recall@1'])} | {_fmt(hard['recall@3'])} | "
            f"{_fmt(hard['recall@10'])} | {_fmt(hard['mrr@10'])} | "
            f"{_fmt(hard['document_recall@1'])} | {_fmt(hard['context_hit@3'])} | "
            f"{_fmt(hard['citation_correct@1'])} | {_fmt(hard['grounded@1'])} | "
            f"{_fmt(hard['wrong_document_value@1'])} | {_fmt(latency['median'])} | "
            f"{_fmt(latency['p95'])} |"
        )
    lines += ["", "95% document-bootstrap intervals (hard queries):", ""]
    for name in ALL_SYSTEMS:
        system = report["systems"][name]
        if system["status"] != "evaluated":
            continue
        recall = system["hard_ci"]["recall@3"]
        mrr = system["hard_ci"]["mrr@10"]
        lines.append(
            f"- {name}: recall@3 [{_fmt(recall['lower'])}, {_fmt(recall['upper'])}], "
            f"MRR@10 [{_fmt(mrr['lower'])}, {_fmt(mrr['upper'])}]"
        )
    lines += ["", "## Recall@3 by query type", ""]
    types = ["original", *HARD_QUERY_TYPES]
    lines += ["| System | " + " | ".join(types) + " |", "|---|" + "---:|" * len(types)]
    for name in ALL_SYSTEMS:
        system = report["systems"][name]
        if system["status"] != "evaluated":
            continue
        cells = [
            _fmt(system["by_type"].get(kind, {}).get("recall@3"))
            + f" (n={system['by_type'].get(kind, {}).get('queries', 0)})"
            for kind in types
        ]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", "## Recall@3 by category (hard queries)", ""]
    categories = sorted(report["systems"]["bm25_unmess"]["by_category"])
    lines += ["| System | " + " | ".join(categories) + " |", "|---|" + "---:|" * len(categories)]
    for name in ALL_SYSTEMS:
        system = report["systems"][name]
        if system["status"] != "evaluated":
            continue
        lines.append(
            f"| {name} | "
            + " | ".join(_fmt(system["by_category"][cat]["recall@3"]) for cat in categories)
            + " |"
        )
    lines += ["", "## Regressions versus plain BM25", ""]
    lines += [f"- {note}" for note in report["regressions"]] or ["- none observed"]
    models = report["config"]["models"]
    lines += ["", "## Model configuration", ""]
    lines += [f"- {key}: `{value}`" for key, value in models.items()] or [
        "- model systems were not run"
    ]
    lines += ["", "## Runtime metadata", ""]
    lines += [f"- {key}: `{value}`" for key, value in report["config"]["runtime"].items()]
    lines += [
        "",
        "## Reading these numbers",
        "",
        "- Hard queries are generated from the same facts as the original questions but omit "
        "the document code or change its spelling, so they separate systems the original "
        "questions cannot.",
        "- Dense, sparse, and hybrid share one Qdrant call per query; their latency is that "
        "shared encode plus search time. Rerank latency adds the cross-encoder time.",
        "- Every system has a `latency_scope` field in JSON; dense-only and sparse-only are "
        "rank views from the shared hybrid call, not independently timed requests.",
        "- The corpus is templated (one fictional vendor index appears in every category), "
        "so differences between systems may not transfer to real invoices.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES)
    parser.add_argument("--output-dir", type=Path, default=RESULTS)
    parser.add_argument("--skip-models", action="store_true")
    args = parser.parse_args()
    report = evaluate(queries_path=args.queries, use_models=not args.skip_models)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "phase3b-dev.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.output_dir / "phase3b-dev.md").write_text(markdown(report) + "\n", encoding="utf-8")
    print(markdown(report))


if __name__ == "__main__":
    main()
