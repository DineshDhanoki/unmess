# Phase 3b DEV retrieval benchmark

Synthetic DEV data only. This runner opens DEV only. The original TEST split is marked contaminated and is not valid confirmation evidence. These numbers describe a templated synthetic corpus and are **not** evidence about real documents.

- Queries file SHA-256: `08cf7634488267a9b3de683aa97d1a88ece4175d580664439c0190732d510819`
- Criteria file SHA-256: `8438b856252190f96696523e807f0a44755120f88ee793199a6d296b47e6fb91`
- Pool: 27 documents, 171 structure-aware chunks, 147 fixed-size chunks
- Queries: 378 total, 256 hard (everything except `original`)
- Documents with zero chunks: none
- Chunks per document: 3 to 11
- Retrieval unit: source-aligned chunks with an 8-word target; fixed baseline uses the same budget

Excluded categories (not in the pool or the queries):

- `scan`: image-only pages; text layer is absent and its code duplicates other documents
- `fake_text_layer_scan`: image-only pages; its code duplicates the scan category
- `broken_text_layer`: deliberately corrupt text layer; its visible code duplicates `clean`
- `mixed_pages`: pages reuse the `clean` and `scan` codes, so relevance is ambiguous

## Criteria

| Criterion | Status | Evidence |
|---|---|---|
| C1_chunking_not_worse_than_fixed | FAIL | bm25_unmess recall@3=0.19140625, bm25_fixed recall@3=0.1953125 |
| C2_hybrid_beats_bm25 | FAIL | hybrid_rrf recall@3=0.16796875, bm25_unmess recall@3=0.19140625, required margin=0.05 |
| C3_hybrid_not_worse_than_components | FAIL | hybrid_rrf recall@3=0.16796875, dense=0.29296875, sparse=0.1484375, tolerance=0.02 |
| C4_rerank_improves_mrr | PASS | hybrid_rerank mrr@10=0.23637462797619047, hybrid_rrf mrr@10=0.1492792038690476, required margin=0.02 |
| C5_top1_citation_floor | FAIL | best model system by mrr@10 is dense; citation_correct@1=0.171875, floor=0.9 |

## Hard queries (all systems)

| System | R@1 | R@3 | R@10 | MRR@10 | Doc R@1 | Context hit@3 | Citation@1 | Grounded@1 | Wrong-doc value@1 | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.133 | 0.195 | 0.355 | 0.189 | 0.512 | 0.195 | 0.133 | 0.133 | 0.086 | 8.172 | 11.561 |
| bm25_unmess | 0.133 | 0.191 | 0.359 | 0.189 | 0.473 | 0.191 | 0.133 | 0.133 | 0.086 | 11.163 | 16.088 |
| dense | 0.172 | 0.293 | 0.586 | 0.273 | 0.461 | 0.293 | 0.172 | 0.172 | 0.254 | 106.168 | 112.298 |
| sparse | 0.047 | 0.148 | 0.316 | 0.124 | 0.254 | 0.148 | 0.047 | 0.047 | 0.250 | 106.168 | 112.298 |
| hybrid_rrf | 0.070 | 0.168 | 0.363 | 0.149 | 0.410 | 0.168 | 0.070 | 0.070 | 0.266 | 106.168 | 112.298 |
| hybrid_rerank | 0.160 | 0.266 | 0.430 | 0.236 | 0.543 | 0.266 | 0.160 | 0.160 | 0.258 | 603.076 | 675.122 |

95% document-bootstrap intervals (hard queries):

- bm25_fixed: recall@3 [0.155, 0.245], MRR@10 [0.167, 0.216]
- bm25_unmess: recall@3 [0.152, 0.240], MRR@10 [0.167, 0.215]
- dense: recall@3 [0.253, 0.338], MRR@10 [0.247, 0.300]
- sparse: recall@3 [0.115, 0.186], MRR@10 [0.106, 0.147]
- hybrid_rrf: recall@3 [0.135, 0.204], MRR@10 [0.126, 0.173]
- hybrid_rerank: recall@3 [0.224, 0.308], MRR@10 [0.204, 0.266]

## Recall@3 by query type

| System | original | code_nosep | vendor_category | hinglish | hindi | table_item |
|---|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.238 (n=122) | 0.000 (n=81) | 0.457 (n=81) | 0.204 (n=54) | 0.077 (n=26) | 0.000 (n=14) |
| bm25_unmess | 0.238 (n=122) | 0.000 (n=81) | 0.444 (n=81) | 0.204 (n=54) | 0.077 (n=26) | 0.000 (n=14) |
| dense | 0.131 (n=122) | 0.160 (n=81) | 0.481 (n=81) | 0.259 (n=54) | 0.231 (n=26) | 0.214 (n=14) |
| sparse | 0.025 (n=122) | 0.000 (n=81) | 0.198 (n=81) | 0.241 (n=54) | 0.231 (n=26) | 0.214 (n=14) |
| hybrid_rrf | 0.025 (n=122) | 0.037 (n=81) | 0.210 (n=81) | 0.241 (n=54) | 0.269 (n=26) | 0.214 (n=14) |
| hybrid_rerank | 0.180 (n=122) | 0.025 (n=81) | 0.494 (n=81) | 0.241 (n=54) | 0.269 (n=26) | 0.429 (n=14) |

## Recall@3 by category (hard queries)

| System | bilingual | clean | gst_invoice | merged_table | receipt | spanning_table |
|---|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.320 | 0.375 | 0.114 | 0.156 | 0.100 | 0.133 |
| bm25_unmess | 0.320 | 0.375 | 0.114 | 0.133 | 0.100 | 0.133 |
| dense | 0.280 | 0.219 | 0.227 | 0.378 | 0.275 | 0.356 |
| sparse | 0.180 | 0.125 | 0.114 | 0.156 | 0.150 | 0.156 |
| hybrid_rrf | 0.120 | 0.156 | 0.136 | 0.178 | 0.225 | 0.200 |
| hybrid_rerank | 0.200 | 0.188 | 0.250 | 0.289 | 0.300 | 0.356 |

## Regressions versus plain BM25

- dense recall@3 0.131 < bm25_unmess 0.238 on `original` (122 queries)
- sparse recall@3 0.025 < bm25_unmess 0.238 on `original` (122 queries)
- sparse recall@3 0.198 < bm25_unmess 0.444 on `vendor_category` (81 queries)
- hybrid_rrf recall@3 0.025 < bm25_unmess 0.238 on `original` (122 queries)
- hybrid_rrf recall@3 0.210 < bm25_unmess 0.444 on `vendor_category` (81 queries)
- hybrid_rerank recall@3 0.180 < bm25_unmess 0.238 on `original` (122 queries)

## Model configuration

- embedding_provider: `FlagEmbedding`
- embedding_model: `BAAI/bge-m3`
- embedding_revision: `5617a9f61b028005a4858fdac845db406aefb181`
- dense_dimension: `1024`
- sparse_dimension: `250002`
- representation_version: `chunk-markdown-table-json-v1`
- rrf_k: `60`
- rerank_model: `BAAI/bge-reranker-v2-m3`
- rerank_revision: `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`
- rerank_candidate_limit: `20`
- rerank_backend_loaded: `True`
- qdrant_collection: `unmess_phase3b_dev`
- indexed_chunks: `171`
- qdrant_server_version: `1.20.2`

## Runtime metadata

- os: `macOS-27.0.1-arm64-arm-64bit`
- machine: `arm64`
- cpu: `arm`
- logical_cpu_count: `10`
- ram_bytes: `17179869184`
- python: `3.12.13`
- qdrant_client: `1.20.0`
- uv_lock_sha256: `37a04b91a8285b017dbd9656f2f7478b80f03b14b8459578b78b407222402b32`
- git_revision: `ee6c1251970ea056ec323074f067bfb0d2aa7b69`

## Reading these numbers

- Hard queries are generated from the same facts as the original questions but omit the document code or change its spelling, so they separate systems the original questions cannot.
- Dense, sparse, and hybrid share one Qdrant call per query; their latency is that shared encode plus search time. Rerank latency adds the cross-encoder time.
- Every system has a `latency_scope` field in JSON; dense-only and sparse-only are rank views from the shared hybrid call, not independently timed requests.
- The corpus is templated (one fictional vendor index appears in every category), so differences between systems may not transfer to real invoices.

