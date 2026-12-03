# Phase 3 ingestion architecture

Phase 3 is additive to the frozen Phase 2 pipeline. Existing parsers and the router still emit
`ParsedPage`; the new layer consumes those records without changing parsing, routing, scoring,
gates, or thresholds.

The chunk schema stores Markdown, optional structured table JSON, section path, source file hash,
page hashes, parser names, page numbers, and normalized bounding boxes. Structure-aware chunking
updates the active heading path, keeps list and caption children with their parent block, overlaps
only whole blocks, and emits each table as an atomic chunk. Cross-page table fragments may be
combined before chunk construction.

Stitching is deliberately conservative. It considers tables on consecutive pages, requires equal
column count, a first fragment near the page end, compatible horizontal geometry, and an explicit
continuity signal. A second fragment below the normal page-start band is eligible only when its
table identity remains consistent despite intervening content. Header similarity, geometry
tolerance, and the page-edge band are the only tunable parameters. Repeated headers are removed;
headerless rows are retained; row indices continue across source pages.

Citation lookup returns the file hash, pages, and normalized boxes carried by a chunk. Rendering
rasterizes only a requested cited page and overlays those boxes. The in-memory dedupe contract
hashes files, pages, and chunks: an unchanged ingest is a no-op, while a changed page invalidates
only chunks citing that page.

Optional contextualization is disabled by default. When enabled, it calls the configured local
Ollama text model and caches the one-line result by chunk content hash. Document content is not
sent to a remote service.

Dense and sparse encoding is also disabled by default. The encoder consumes a versioned text
representation and retains the complete source chunk beside its vectors. Text chunks embed their
section, optional local context, and Markdown. Table chunks additionally embed canonical structured
JSON so neither the readable nor structured form is silently discarded. The BGE-M3 adapter loads
only from a configured local directory with offline modes forced; model/revision, dimensions, and
representation version travel with every result. A local Qdrant adapter handles index persistence
and retrieval.

The Qdrant collection uses named dense and sparse vectors. Points use deterministic document/chunk
UUIDs and retain the complete chunk payload. Document replacement upserts the current view before
deleting stale point IDs. Search filters by an embedding-contract signature, retrieves independent
dense and sparse candidate lists, and fuses their ranks with configurable RRF. Results preserve both
component ranks/scores and reconstruct the original citation provenance. Incompatible collection
schemas fail without destructive recreation. See [`docs/local-retrieval.md`](../local-retrieval.md)
for setup, retry limitations, and the live integration command.

Optional reranking is applied after RRF, outside the Qdrant adapter. It scores only a configurable
candidate prefix using query/chunk text, preserves the fused ordering metadata and citations, and
returns the untouched RRF order with an explicit fallback status if the local model cannot load or
infer. Reranker latency is recorded separately. See
[`docs/local-reranking.md`](../local-reranking.md).

Operator setup and the evidence boundary are documented in
[`docs/local-embeddings.md`](../local-embeddings.md).
