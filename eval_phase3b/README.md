# Phase 3b retrieval benchmark (DEV)

Registered criteria: `docs/eval/phase3b-criteria.md`. Decision: `docs/decisions/0010-*.md`.

- Regenerate queries: `uv run python -m eval_phase3b.queries` (must reproduce the registered hash).
- Lexical only: `uv run python -m eval_phase3b.run_dev --skip-models`.
- Full run (needs local BGE-M3, bge-reranker-v2-m3, and Qdrant via `make up`): `make eval-retrieval`.

Output: `eval_phase3b/results/phase3b-dev.json` and `.md`. The runner opens DEV only. The original
TEST split is contaminated and retired; see `docs/eval/phase3b-test-freeze.md`.
