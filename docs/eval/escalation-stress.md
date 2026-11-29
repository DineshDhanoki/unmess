# Post-parse escalation synthetic DEV stress test

Run `uv run python -m eval.escalation_stress` from the repository root to regenerate this report and its JSON companion.

This offline matrix injects deterministic parser-adapter results into the real `PageRouter`. It exercises first-pass failure, successful but low-quality output, local VLM recovery, unavailable VLM behavior, a still-poor fallback, and a direct VLM control. It makes no model, network, or accuracy-improvement claim.

## Outcomes

- Scenarios: 6
- Escalated after a non-VLM first pass: 4
- Recovered without review reasons: 2
- Escalations ending in unavailable VLM: 1
- Direct VLM routes ending unavailable: 1
- Final pages flagged for review: 3

| Scenario | Trigger | Attempts | Final success | Final quality | Reviewed | Outcome |
|---|---|---|---:|---:|---:|---|
| acceptable_first_pass | none | pymupdf | True | 1.000 | False | accepted_first_pass |
| first_pass_failure_recovered | failure | pymupdf → vlm | True | 1.000 | False | recovered |
| first_pass_low_quality_recovered | low_quality | pymupdf → vlm | True | 1.000 | False | recovered |
| first_pass_failure_vlm_unavailable | failure | pymupdf → vlm | False | 0.000 | True | fallback_unavailable |
| first_pass_low_quality_still_poor | low_quality | pymupdf → vlm | True | 0.667 | True | escalated_but_review_required |
| direct_vlm_unavailable | direct_vlm | vlm | False | 0.000 | True | direct_vlm_unavailable |

A recovery here means only that the deterministic fallback cleared the current quality/review gates. Accuracy improvement requires reference data and is not claimed by this stress test. Frozen Phase 2 evaluation artifacts are unchanged.
