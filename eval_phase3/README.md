# Phase 3 synthetic dataset

This directory is independent of the frozen Phase 2 dataset. Regenerate it with:

```bash
uv run python -m eval_phase3.generate_dataset
```

All content is visibly synthetic and fictional. DEV ground truth may be used during Phase 3
development. The test ground-truth files are sealed until a future `freeze-v2` and its single
test run. Manifest metadata may be inspected without opening test ground truth.

Each split has 12 positive and 17 hard-negative stitch pairs. Variants cover exact and noisy
repeated headers, headerless continuations, optional continued captions, running headers and
footers, figures between true continuations, equal-column unrelated tables with near-identical
headers, geometry mismatches, section changes after figures, and a table ending mid-page before a
different table.

## Deterministic DEV evaluation

Run the structure-aware chunker, conservative stitcher, and the actual PyMuPDF fixed-window
baseline on the DEV split with:

```bash
uv run python -m eval_phase3.run_dev
```

The command reads only DEV ground truth and regenerates `results/phase3a-dev.json` and
`results/phase3a-dev.md`. It converts the synthetic truth into parser-independent `ParsedPage`
records so the report isolates chunking, stitching, and citation behavior. The separate
`stitching-dev` report measures real Docling/router output and retains its parser-induced citation
failures; the deterministic report does not supersede or conceal them.
