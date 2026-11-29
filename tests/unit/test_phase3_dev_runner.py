from __future__ import annotations

import json
from pathlib import Path

from eval_phase3.run_dev import evaluate, markdown


def _normalize_floats(value: object) -> object:
    if isinstance(value, float):
        return round(value, 12)
    if isinstance(value, list):
        return [_normalize_floats(item) for item in value]
    if isinstance(value, dict):
        return {key: _normalize_floats(item) for key, item in value.items()}
    return value


def test_phase3_dev_runner_pins_aggregated_metrics_and_denominators() -> None:
    report = evaluate()
    overall = report["overall"]

    assert report["split"] == "dev"
    assert (overall["documents"], overall["positive_pairs"], overall["negative_pairs"]) == (
        29,
        12,
        17,
    )
    assert overall["chunk_integrity"] == {
        "split_reference_tables": 0,
        "reference_tables": 46,
        "table_split_rate": 0.0,
        "dual_format_table_chunks": 46,
        "emitted_table_chunks": 46,
    }
    assert overall["naive_fixed_chunking"] == {
        "split_reference_tables": 12,
        "reference_tables": 46,
        "table_split_rate": 12 / 46,
        "structured_table_cell_f1": 0.0,
    }
    assert overall["citations"] == {"correct": 46, "chunks": 46, "accuracy": 1.0}
    assert _normalize_floats(overall["reconstruction"]) == {
        "documents": 12,
        "before_cell_f1": 0.75,
        "after_cell_f1": 1.0,
        "absolute_improvement": 0.25,
    }
    assert overall["false_merges"] == {"count": 0, "hard_negatives": 17, "rate": 0.0}
    assert all(report["criteria"].values())


def test_phase3_dev_runner_reports_every_category_and_keeps_test_sealed() -> None:
    report = evaluate()
    categories = report["categories"]

    assert set(categories) == {
        "continuation_across_figure",
        "continuation_after_figure",
        "continuation_repeated_header",
        "continuation_without_header",
        "geometry_mismatch",
        "midpage_then_different",
        "misleading_repeated_header",
        "unrelated_same_columns",
    }
    assert sum(result["documents"] for result in categories.values()) == 29
    assert (
        sum(result["chunk_integrity"]["reference_tables"] for result in categories.values()) == 46
    )
    assert (
        sum(
            result["naive_fixed_chunking"]["split_reference_tables"]
            for result in categories.values()
        )
        == 12
    )
    assert all(result["false_merges"]["count"] == 0 for result in categories.values())
    assert all(
        int(document["document_id"].rsplit("-", 1)[-1]) < 100 for document in report["documents"]
    )


def test_phase3_dev_checked_in_report_matches_runner() -> None:
    report = evaluate()
    repository = Path(__file__).parents[2]
    json_path = repository / "eval_phase3/results/phase3a-dev.json"
    markdown_path = json_path.with_suffix(".md")

    committed = json.loads(json_path.read_text(encoding="utf-8"))
    assert _normalize_floats(committed) == _normalize_floats(report)
    assert markdown_path.read_text(encoding="utf-8") == markdown(report)
