# Local Qdrant indexing and hybrid retrieval

Unmess persists each encoded chunk as one Qdrant point with named `dense` and `sparse` vectors. The
payload contains the readable Markdown, structured table representation, hashes, parser names,
section path, pages, normalized bounding boxes, model metadata, and representation hash.

Compose pins Qdrant server 1.20.2 and the Python dependency is constrained to the compatible 1.20
client line. Keep those minor versions aligned when upgrading.

## Start the local service

```bash
docker compose up -d qdrant
```

The configured URL must resolve to localhost or the local Compose network. No document or query is
sent to Qdrant Cloud. Embedding remains separately opt-in as described in
[`local-embeddings.md`](local-embeddings.md).

Default retrieval settings are:

```dotenv
UNMESS_QDRANT_COLLECTION=unmess_chunks
UNMESS_QDRANT_DENSE_VECTOR_NAME=dense
UNMESS_QDRANT_SPARSE_VECTOR_NAME=sparse
UNMESS_RETRIEVAL_CANDIDATE_LIMIT=50
UNMESS_RETRIEVAL_DEFAULT_LIMIT=10
UNMESS_RETRIEVAL_RRF_K=60
```

Collection initialization is safe to repeat. If an existing collection has a different dense name,
sparse name, dimension, or distance, initialization stops with `CollectionSchemaError`; it never
recreates the collection and loses data.

## Re-index and delete behavior

`replace_document(document_id, chunks)` derives each point UUID from the document and chunk IDs,
upserts the full current set, and then deletes IDs no longer present. Repeating the same operation is
idempotent. Explicit chunk and document deletion methods are also available. Search filters by an
embedding-contract signature, so points created with another model revision or representation
version cannot silently enter results.

The upsert and stale deletion are separate Qdrant operations. If the process stops between them,
same-signature stale points can remain until retry. Phase 4 persistent job retries must call the
replacement operation again.

## Ranking behavior

Hybrid search asks Qdrant independently for dense and sparse candidates, then applies:

```text
score(point) = sum(1 / (k + zero_based_rank))
```

Only rank positions contribute to the fused score. Results retain dense/sparse ranks and raw scores
for inspection. `k=60` is a transparent baseline, not a tuned claim.

Optional local cross-encoder reranking is a separate bounded layer so this baseline remains
available on disabled or failed model paths. See [`local-reranking.md`](local-reranking.md).

## Tests

The normal suite exercises the real Qdrant client in its in-memory mode. To run the live integration
against the Compose service:

```bash
docker compose up -d qdrant
UNMESS_TEST_QDRANT_URL=http://localhost:6333 \
  uv run pytest -m integration tests/integration/test_qdrant_live_retrieval.py
```

The live test covers collection creation, insert, re-index, hybrid search, citation round-trip,
targeted deletion, and complete document deletion using fictional data. These tests verify behavior,
not relevance. Retrieval recall, table-answer retrieval, citation correctness rates, and latency
remain issue #7.
