# Phase 3b retrieval evaluation criteria

This is the v2 protocol, registered before producing v2 results. It replaces the invalid v1
retrieval unit, where each document produced one whole-document chunk. It applies to DEV only.
The original TEST split is contaminated because its ground truth was viewed during development;
it must never be used as confirmation evidence. The replacement procedure is registered in
[`phase3b-test-freeze.md`](phase3b-test-freeze.md).

Registered query set: `eval_phase3b/queries_dev_v2.json`

```text
queries_sha256: 08cf7634488267a9b3de683aa97d1a88ece4175d580664439c0190732d510819
```

Changing the query file, the thresholds below, or the metric definitions after v2 results exist
requires a new version (`queries_dev_v3`, criteria v3) and a note in the report. Nothing may be
tuned on these results and then reported as a confirmed gain.

## What is measured

- **Pool.** 27 DEV documents in six categories whose visible document code is unique to one
  document: `bilingual`, `clean`, `gst_invoice`, `merged_table`, `receipt`, `spanning_table`.
  Pages are parsed by PyMuPDF and chunked by the shipped structure-aware chunker with an
  8-word target and zero overlap. Every document must produce multiple source-aligned chunks,
  including separate table-row candidates where the parser exposes rows as blocks. Four DEV categories
  are excluded from both the pool and the queries because their text or code duplicates
  another document, which makes "the correct document" ambiguous: `scan`,
  `fake_text_layer_scan`, `broken_text_layer`, `mixed_pages`. They belong to the parsing
  evaluation.
- **Queries.** 378 queries: 122 `original` (the existing questions, kept as a control) and
  256 **hard** queries of five types (`code_nosep`, `vendor_category`, `hinglish`, `hindi`,
  `table_item`). Every hard query identifies exactly one document by a generator-checked key
  and never contains the full document code.
- **Systems.** `bm25_fixed` (8-word windows, zero overlap), `bm25_unmess` (structure-aware
  chunks), `dense`, `sparse`, `hybrid_rrf`, `hybrid_rerank`. The model systems use the shipped
  Qdrant store and `LocalReranker` with the pinned BGE-M3 and `bge-reranker-v2-m3` revisions.
- **Relevance.** A retrieved chunk is relevant only if it contains the reference answer, belongs
  to the correct document, cites an answering page, and its bounding box intersects the exact
  answer region. Table-item queries additionally require the named row label and answer value
  in the same chunk. Finding the right document or page alone earns no chunk-recall credit.
- **Metrics.** Recall@1/3/10 and MRR@10 per query, averaged. Document-level 95% bootstrap
  intervals (2,000 resamples, seed 20261010) for hard-query recall@3 and MRR@10.
- **Grounding, no LLM.** Level 1 `context_hit@k`: a top-k chunk of the correct document
  contains the reference answer text. Level 2 `citation_correct@1`: the top chunk is in the
  correct document, contains the required answer evidence, and its page and box match the
  reference answer location. `grounded@1`
  requires both. `wrong_document_value@1` counts a top chunk from another document that
  contains the answer string.

## Criteria (hard queries only)

All failures stay in their denominators. A model system that is unavailable is reported as
unavailable, never as zero and never as a pass.

1. **C1_chunking_not_worse_than_fixed.** PASS only if `bm25_unmess` recall@3 is at least
   `bm25_fixed` recall@3.
2. **C2_hybrid_beats_bm25.** PASS only if `hybrid_rrf` recall@3 is at least `bm25_unmess`
   recall@3 plus 0.05. Otherwise the model stack is not justified on this corpus.
3. **C3_hybrid_not_worse_than_components.** PASS only if `hybrid_rrf` recall@3 is at least
   `max(dense, sparse)` recall@3 minus 0.02.
4. **C4_rerank_improves_mrr.** PASS only if `hybrid_rerank` MRR@10 is at least `hybrid_rrf`
   MRR@10 plus 0.02, with the reranker applied on every query (no fallbacks).
5. **C5_top1_citation_floor.** PASS only if the model system with the highest hard MRR@10 has
   `citation_correct@1` of at least 0.90.

Where a model system loses to plain BM25 on any query type, the report lists the type and the
metric. Latency (median and p95 per query, CPU) is reported but not gated.

## Limits stated in advance

- The corpus is templated and synthetic: one fictional vendor index appears in every category
  and only the code, category word, and table rows differ. Differences between systems here
  may not transfer to real invoices, and no real-document claim may be drawn from this report.
- Pools are small (27 documents). Recall@10 is close to saturated by construction; recall@1,
  MRR@10, and the per-type tables carry the signal.
- The 8-word target is evaluation-specific because the synthetic documents are unusually short;
  it is not a recommended production default. Both lexical baselines receive the same word budget.
- Hindi and Hinglish queries cover only the categories with a natural Hindi phrase
  (`bilingual`, `gst_invoice`, `receipt`).
