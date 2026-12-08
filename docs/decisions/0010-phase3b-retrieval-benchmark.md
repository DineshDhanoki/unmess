# 0010: Phase 3b retrieval benchmark protocol

## Status

Accepted for the DEV split. The TEST split stays sealed until a `freeze-v2` is approved.

## Context

The original synthetic questions are lexically trivial (BM25 recall@3 is 1.000 on them), so
they cannot show whether dense, sparse, hybrid, or reranked retrieval adds value.

## Decision

- Add a deterministic hard-query set (`eval_phase3b/queries_dev_v1.json`, SHA-256 registered in
  `docs/eval/phase3b-criteria.md` before any result was produced).
- Compare `bm25_fixed`, `bm25_unmess`, `dense`, `sparse`, `hybrid_rrf`, `hybrid_rerank` through
  the shipped Qdrant store and `LocalReranker`, not a re-implementation.
- Grounding uses no LLM: Level 1 context hit and Level 2 citation check against reference
  page and bounding box.
- Four categories whose codes or text duplicate another document are excluded from the pool.
- Thresholds C1-C5 are fixed in advance; unavailable systems are reported as unavailable.

## Consequences

Results are meaningful only for this templated synthetic corpus and must not be presented as
real-document accuracy. Changing queries or thresholds requires a v2 and a report note.
