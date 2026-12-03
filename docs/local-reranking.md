# Optional local reranking

Unmess can apply a local cross-encoder to a bounded prefix of the dense+sparse RRF results. It is
disabled by default. The Qdrant store remains the transparent baseline; reranking is a separate
layer because a cross-encoder needs the original query text as well as each candidate passage.

## Configuration

Install the optional dependency and place a trusted model snapshot in the configured local path:

```bash
uv sync --extra rerank --dev --locked
```

The runtime never downloads model files. The default metadata identifies the multilingual
`BAAI/bge-reranker-v2-m3` snapshot at revision
`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, but an operator must populate the directory before
enabling it.

```dotenv
UNMESS_RERANK_ENABLED=true
UNMESS_RERANK_MODEL=BAAI/bge-reranker-v2-m3
UNMESS_RERANK_MODEL_REVISION=953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e
UNMESS_RERANK_MODEL_PATH=.cache/unmess/rerankers/bge-reranker-v2-m3
UNMESS_RERANK_CANDIDATE_LIMIT=20
UNMESS_RERANK_BATCH_SIZE=8
UNMESS_RERANK_MAX_LENGTH=512
UNMESS_RERANK_DEVICE=cpu
```

`LocalReranker.rerank(query, hits)` returns the ordered hits plus an explicit status, model/revision,
candidate count, reranker-only elapsed time, and a privacy-safe failure code. Each scored hit keeps
its original fused score/rank and complete citation payload alongside its reranker score/rank.
Candidate passages use the same versioned section/context/Markdown/structured-table representation
as local embeddings, so table JSON and contextual text are not silently discarded.

## Failure behavior

- disabled: return the RRF order without loading the optional dependency or model;
- unavailable model/dependency: return the RRF order with `fallback` status;
- inference, cardinality, or non-finite-score failure: return the complete RRF order with `fallback`;
- success: rerank only the configured prefix and append any unscored tail in its original order.

Failure details never include query or document text. A fallback is visible to the caller; it is not
silently presented as successfully reranked output.

## Evidence boundary

Unit tests use a deterministic fake scorer and verify ordering, bounds, citations, offline loading,
timing separation, and every fallback path. They do **not** demonstrate relevance improvement or
real-model latency. Issue #7 owns the registered retrieval evaluation comparing dense, sparse, RRF,
and reranked results on synthetic DEV and sealed slices.
