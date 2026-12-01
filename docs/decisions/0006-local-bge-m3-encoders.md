# ADR 0006: Use one offline BGE-M3 backend for dense and sparse vectors

- Status: Accepted for Phase 3b
- Date: 2026-12-01

## Context

Hybrid retrieval needs semantic dense vectors and lexical sparse vectors, but unconditional model
downloads would violate the local-first boundary and separate models could drift in tokenization,
revision, or input representation. Table chunks also contain two useful views: readable Markdown
and canonical structured JSON.

## Decision

Define a backend-neutral chunk encoder that returns both vector types in input order. The first
optional adapter wraps BGE-M3 through FlagEmbedding because that model exposes normalized dense
vectors and lexical token weights from one local model. Runtime loading requires an existing local
model directory, forces Hugging Face and Transformers offline modes, disables remote model code,
and is off by default.

Pin the upstream model revision in environment-backed settings and record provider, model,
revision, dense dimension, sparse dimension, and representation version with every encoded chunk.
The representation contains section/context when present, Markdown, and canonical structured JSON
for table chunks. The encoded record retains the complete source `ChunkRecord`, including page and
bounding-box provenance.

## Consequences

Normal installation, ingestion, and tests do not load a model or make a network request. Operators
must deliberately install the `embeddings` extra and place the pinned model files at the configured
path. Wrong dimensions, malformed sparse weights, empty source content, missing dependencies, and
backend failures stop the batch explicitly rather than emitting partial vectors.

The deterministic test backend validates contracts but says nothing about retrieval quality. Model
quality, latency, and dense/sparse/RRF comparisons remain evaluation work in issue #7.
