# Optional local dense and sparse embeddings

Unmess can turn each `ChunkRecord` into a normalized dense vector and sparse lexical weights with
BGE-M3. This feature is off by default. Ordinary parsing, chunking, tests, and the synthetic demo do
not install, download, or load the model.

## One-time operator setup

Install the optional backend:

```bash
uv sync --extra embeddings --locked
```

Download the pinned public model during an explicit setup step (this is the only step below that
needs internet access):

```bash
uv run hf download BAAI/bge-m3 \
  --revision 5617a9f61b028005a4858fdac845db406aefb181 \
  --local-dir .cache/unmess/embeddings/bge-m3
```

Then opt in:

```bash
export UNMESS_EMBED_ENABLED=true
export UNMESS_EMBED_MODEL_PATH=.cache/unmess/embeddings/bge-m3
```

At runtime the adapter requires that directory to exist, sets `HF_HUB_OFFLINE=1` and
`TRANSFORMERS_OFFLINE=1`, and disables remote model code. A missing directory or optional package is
an explicit error; it never triggers a background download.

## Representation and metadata

Both vector types use the same versioned representation. It contains section path and optional
local context when present, followed by Markdown. Table chunks also include the canonical structured
table JSON. Every `EncodedChunk` retains its complete source chunk and records provider, model ID,
pinned revision, dense and sparse dimensions, representation version, and a representation hash.

The configured defaults are BGE-M3 revision
`5617a9f61b028005a4858fdac845db406aefb181`, 1,024 dense dimensions, and a 250,002-token sparse
space. Changing model artifacts requires changing the corresponding revision and dimensions; output
validation fails closed on a mismatch.

## Current evidence boundary

Unit tests use a deterministic fake backend to verify representation coverage, output shape,
metadata, provenance, offline construction, and failure behavior. They do not measure retrieval
quality or model latency. Dense-only, sparse-only, hybrid RRF, and optional reranking comparisons
belong in the registered Phase 3b retrieval evaluation before any quality claim is made.
