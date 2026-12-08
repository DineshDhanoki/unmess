# Phase 3b DEV retrieval benchmark

Synthetic DEV data only. The TEST split was not read. These numbers describe a templated synthetic corpus and are **not** evidence about real documents.

- Queries file SHA-256: `b5ccecae0c41f234e69afd63d01bec66e72cf2d8b4e33e74d406e1bb597551b3`
- Criteria file SHA-256: `fa56d51b389a7191c596afe0ce38bc74103c324cb7143c950275d2784b77f2d4`
- Pool: 27 documents, 27 structure-aware chunks, 92 fixed-size chunks
- Queries: 378 total, 256 hard (everything except `original`)
- Documents with zero chunks: none

Excluded categories (not in the pool or the queries):

- `scan`: image-only pages; text layer is absent and its code duplicates other documents
- `fake_text_layer_scan`: image-only pages; its code duplicates the scan category
- `broken_text_layer`: deliberately corrupt text layer; its visible code duplicates `clean`
- `mixed_pages`: pages reuse the `clean` and `scan` codes, so relevance is ambiguous

## Criteria

| Criterion | Status | Evidence |
|---|---|---|
| C1_chunking_not_worse_than_fixed | PASS | bm25_unmess recall@3=0.6640625, bm25_fixed recall@3=0.47265625 |
| C2_hybrid_beats_bm25 | PASS | hybrid_rrf recall@3=0.9921875, bm25_unmess recall@3=0.6640625, required margin=0.05 |
| C3_hybrid_not_worse_than_components | PASS | hybrid_rrf recall@3=0.9921875, dense=1.0, sparse=0.69140625, tolerance=0.02 |
| C4_rerank_improves_mrr | PASS | hybrid_rerank mrr@10=0.9736328125, hybrid_rrf mrr@10=0.8880208333333334, required margin=0.02 |
| C5_top1_citation_floor | PASS | best model system by mrr@10 is hybrid_rerank; citation_correct@1=0.953125, floor=0.9 |

## Hard queries (all systems)

| System | R@1 | R@3 | R@10 | MRR@10 | Doc R@1 | Context hit@3 | Citation@1 | Grounded@1 | Wrong-doc value@1 | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.457 | 0.473 | 0.504 | 0.468 | 0.605 | 0.352 | 0.457 | 0.336 | 0.051 | 11.579 | 19.883 |
| bm25_unmess | 0.625 | 0.664 | 0.723 | 0.649 | 0.625 | 0.664 | 0.625 | 0.625 | 0.082 | 1.898 | 3.092 |
| dense | 0.926 | 1.000 | 1.000 | 0.962 | 0.926 | 1.000 | 0.926 | 0.926 | 0.066 | 363.241 | 464.783 |
| sparse | 0.434 | 0.691 | 0.965 | 0.597 | 0.434 | 0.691 | 0.434 | 0.434 | 0.324 | 363.241 | 464.783 |
| hybrid_rrf | 0.793 | 0.992 | 1.000 | 0.888 | 0.793 | 0.992 | 0.793 | 0.793 | 0.156 | 363.241 | 464.783 |
| hybrid_rerank | 0.953 | 0.996 | 1.000 | 0.974 | 0.953 | 0.996 | 0.953 | 0.953 | 0.047 | 8196.562 | 10421.818 |

95% document-bootstrap intervals (hard queries):

- bm25_fixed: recall@3 [0.417, 0.530], MRR@10 [0.410, 0.532]
- bm25_unmess: recall@3 [0.641, 0.689], MRR@10 [0.629, 0.673]
- dense: recall@3 [1.000, 1.000], MRR@10 [0.939, 0.981]
- sparse: recall@3 [0.565, 0.790], MRR@10 [0.504, 0.675]
- hybrid_rrf: recall@3 [0.983, 1.000], MRR@10 [0.841, 0.928]
- hybrid_rerank: recall@3 [0.989, 1.000], MRR@10 [0.959, 0.991]

## Recall@3 by query type

| System | original | code_nosep | vendor_category | hinglish | hindi | table_item |
|---|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.787 (n=122) | 0.000 (n=81) | 0.827 (n=81) | 0.741 (n=54) | 0.538 (n=26) | 0.000 (n=14) |
| bm25_unmess | 1.000 (n=122) | 0.037 (n=81) | 1.000 (n=81) | 1.000 (n=54) | 0.692 (n=26) | 1.000 (n=14) |
| dense | 0.967 (n=122) | 1.000 (n=81) | 1.000 (n=81) | 1.000 (n=54) | 1.000 (n=26) | 1.000 (n=14) |
| sparse | 0.910 (n=122) | 0.630 (n=81) | 0.741 (n=81) | 0.778 (n=54) | 0.615 (n=26) | 0.571 (n=14) |
| hybrid_rrf | 1.000 (n=122) | 1.000 (n=81) | 1.000 (n=81) | 1.000 (n=54) | 0.923 (n=26) | 1.000 (n=14) |
| hybrid_rerank | 1.000 (n=122) | 1.000 (n=81) | 1.000 (n=81) | 1.000 (n=54) | 0.962 (n=26) | 1.000 (n=14) |

## Recall@3 by category (hard queries)

| System | bilingual | clean | gst_invoice | merged_table | receipt | spanning_table |
|---|---:|---:|---:|---:|---:|---:|
| bm25_fixed | 0.700 | 0.625 | 0.364 | 0.333 | 0.500 | 0.333 |
| bm25_unmess | 0.700 | 0.625 | 0.545 | 0.667 | 0.700 | 0.733 |
| dense | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sparse | 0.940 | 0.594 | 0.727 | 0.311 | 0.650 | 0.867 |
| hybrid_rrf | 1.000 | 1.000 | 0.955 | 1.000 | 1.000 | 1.000 |
| hybrid_rerank | 1.000 | 1.000 | 1.000 | 1.000 | 0.975 | 1.000 |

## Regressions versus plain BM25

- dense recall@3 0.967 < bm25_unmess 1.000 on `original` (122 queries)
- sparse recall@3 0.615 < bm25_unmess 0.692 on `hindi` (26 queries)
- sparse recall@3 0.778 < bm25_unmess 1.000 on `hinglish` (54 queries)
- sparse recall@3 0.910 < bm25_unmess 1.000 on `original` (122 queries)
- sparse recall@3 0.571 < bm25_unmess 1.000 on `table_item` (14 queries)
- sparse recall@3 0.741 < bm25_unmess 1.000 on `vendor_category` (81 queries)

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
- indexed_chunks: `27`

## Reading these numbers

- Hard queries are generated from the same facts as the original questions but omit the document code or change its spelling, so they separate systems the original questions cannot.
- Dense, sparse, and hybrid share one Qdrant call per query; their latency is that shared encode plus search time. Rerank latency adds the cross-encoder time.
- The corpus is templated (one fictional vendor index appears in every category), so differences between systems may not transfer to real invoices.

