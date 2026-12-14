# 0010: Phase 3b retrieval benchmark protocol

## Status

Amended for the v2 DEV split. The original TEST split is contaminated and retired.

## Context

The original synthetic questions are lexically trivial (BM25 recall@3 is 1.000 on them), so
they cannot show whether dense, sparse, hybrid, or reranked retrieval adds value.

## Decision

- Add a deterministic hard-query set (`eval_phase3b/queries_dev_v2.json`, SHA-256 registered in
  `docs/eval/phase3b-criteria.md` before any result was produced).
- Use an evaluation-specific eight-word target with zero overlap for both the structure-aware
  and fixed-window baselines. This forces multiple candidate chunks per short synthetic document
  and makes the baseline retrieval units comparable.
- Compare `bm25_fixed`, `bm25_unmess`, `dense`, `sparse`, `hybrid_rrf`, `hybrid_rerank` through
  the shipped Qdrant store and `LocalReranker`, not a re-implementation.
- Grounding uses no LLM: Level 1 context hit and Level 2 citation check against answer text,
  table-row anchor when applicable, reference page, and exact bounding box.
- Four categories whose codes or text duplicate another document are excluded from the pool.
- Thresholds C1-C5 are fixed in advance; unavailable systems are reported as unavailable.

## Consequences

Results are meaningful only for this templated synthetic corpus and must not be presented as
real-document accuracy. Changing v2 queries or thresholds requires a v3 and a report note.
