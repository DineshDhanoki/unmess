# ADR 0008: Keep optional reranking outside the vector store

- Status: Accepted
- Date: 2026-12-03

## Context

Qdrant hybrid search consumes encoded vectors and returns citable `SearchHit` records. A
cross-encoder instead needs the original query text paired with candidate text, is materially more
expensive per candidate, and may be unavailable on a local installation.

## Decision

Keep RRF as the vector-store result and apply optional reranking in a separate bounded component.
Load the cross-encoder only from a configured local directory with offline modes forced. Preserve
the original fused score/rank, attach reranker score/rank, measure reranker time separately, and
return an explicit baseline fallback on model-load or inference failure. Score candidates using the
same versioned chunk representation as embedding so structured tables and context remain present.

## Consequences

The store remains usable without heavyweight model dependencies, and callers can distinguish
disabled, applied, and fallback output. Candidate depth is bounded and configurable. The additional
layer must receive the original query text, so a later service must avoid logging it. Deterministic
tests establish behavior but cannot support relevance or latency claims; those require issue #7's
registered evaluation with actual local model weights.
