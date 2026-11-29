# Phase 3a deterministic DEV evaluation

Run `uv run python -m eval_phase3.run_dev` from the repository root to regenerate this report and its JSON companion.

This DEV-only evaluation converts synthetic ground truth into parser-independent `ParsedPage` records, then runs the real structure-aware chunker and table stitcher. It also runs the real PyMuPDF fixed-window baseline against the same PDFs. It measures chunking and provenance behavior, not parser accuracy or real-document performance.

## Overall results

| Metric | Unmess | Naive fixed chunks |
|---|---:|---:|
| Table split rate | 0/46 (0.000) | 12/46 (0.261) |
| Structured spanning-table cell F1 | 1.000 | 0.000 |
| Citation accuracy | 46/46 (1.000) | not applicable |
| False-merge rate | 0/17 (0.000) | not applicable |

Pre-stitch cell F1 was 0.750; stitching improved it by 0.250 across 12 positive documents.

## Preregistered criteria

- PASS — chunk integrity
- PASS — citation accuracy
- PASS — spanning table reconstruction
- PASS — false merges

## Category breakdown

| Category | Docs | Table splits | Naive splits | Citations | Before F1 | After F1 | False merges |
|---|---:|---:|---:|---:|---:|---:|---:|
| continuation_across_figure | 2 | 0/2 | 2/2 | 2/2 (1.000) | 0.750 | 1.000 | 0/0 |
| continuation_after_figure | 2 | 0/4 | 0/4 | 4/4 (1.000) | 0.000 | 0.000 | 0/2 |
| continuation_repeated_header | 6 | 0/6 | 6/6 | 6/6 (1.000) | 0.750 | 1.000 | 0/0 |
| continuation_without_header | 4 | 0/4 | 4/4 | 4/4 (1.000) | 0.750 | 1.000 | 0/0 |
| geometry_mismatch | 4 | 0/8 | 0/8 | 8/8 (1.000) | 0.000 | 0.000 | 0/4 |
| midpage_then_different | 3 | 0/6 | 0/6 | 6/6 (1.000) | 0.000 | 0.000 | 0/3 |
| misleading_repeated_header | 4 | 0/8 | 0/8 | 8/8 (1.000) | 0.000 | 0.000 | 0/4 |
| unrelated_same_columns | 4 | 0/8 | 0/8 | 8/8 (1.000) | 0.000 | 0.000 | 0/4 |

All 29 DEV documents, including every failure, remain in the applicable denominators. No Phase 3 test ground truth was opened. Real-document validation remains pending.
