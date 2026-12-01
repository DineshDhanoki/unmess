# ADR 0007: Persist named vectors in Qdrant and fuse ranked lists explicitly

- Status: Accepted for Phase 3b
- Date: 2026-12-02

## Context

Each chunk now has a dense vector, sparse lexical weights, embedding metadata, and source
provenance. Qdrant accepts only integer or UUID point IDs, while Unmess chunk IDs are readable
strings. Dense cosine scores and sparse lexical scores are also on unrelated scales and must not be
added directly.

The prior Compose server (1.12.5) and locked Python client (1.19.1) were outside Qdrant's supported
compatibility window. This phase aligns the server on 1.20.2 and the client on the 1.20 line.

## Decision

Store dense and sparse vectors under configurable names on one Qdrant point. Derive its UUIDv5
deterministically from the document and chunk IDs, while retaining both original IDs and the full
chunk payload. Validate an existing collection's vector names, dense dimension, and cosine distance;
never delete or recreate an incompatible collection automatically.

Run dense and sparse candidate queries separately and combine their positions with explicit
reciprocal-rank fusion. The candidate depth, result limit, and `k` are environment-backed settings.
Return the individual ranks and raw scores for inspection, but calculate the final score only from
ranks. This avoids comparing incompatible raw score scales and keeps the fusion formula directly
testable instead of hiding its component rankings behind a server-only response.

Store an embedding-contract signature with every point and filter every search by it. Re-indexing a
document upserts its deterministic current IDs before deleting stale IDs, so a failed upsert does not
first erase the previous searchable view. Payload validation reconstructs the complete
`ChunkRecord`, including table JSON, file/page hashes, pages, and bounding boxes.

## Consequences

Re-index and retry are idempotent for a stable `(document_id, chunk_id)`. Model revisions and
representation versions cannot silently mix in one query, and another document with the same chunk
ID cannot collide. Collection mismatch is an operator-visible error rather than data loss.

Qdrant does not provide a transaction spanning upsert and stale-point deletion, so a process crash
between those operations can temporarily leave extra stale points. They are filtered only when their
embedding signature is stale; same-signature stale points require the next document replacement or
explicit deletion. Phase 4 job retry/idempotency must close that operational gap.

The RRF default is an untuned baseline. This decision provides no retrieval-quality claim; issue #7
must compare dense-only, sparse-only, and fused results on preregistered synthetic queries.
