import json
from pathlib import Path

import pytest

from eval.review_gate_stress import CATEGORIES, accuracy, cases, evaluate, markdown, summarize
from unmess.config import Settings


def test_fixture_categories_have_bad_pages_and_correct_controls() -> None:
    fixtures = cases()
    assert len({case.case_id for case in fixtures}) == len(fixtures) == 36
    assert {case.category for case in fixtures} == set(CATEGORIES)
    for category in CATEGORIES:
        rows = [case for case in fixtures if case.category == category]
        assert len(rows) == 6
        assert sum(case.control for case in rows) == 3
        for case in rows:
            assert (accuracy(case) == 1.0) if case.control else (accuracy(case) < 0.90)
            assert case.parsed.page_number == 1
            assert case.parsed.reported_confidence == 1.0
            assert all(cell.bbox.page == 1 for table in case.parsed.tables for cell in table.cells)
    # Callers can mutate a prediction without modifying its reference or another evaluation run.
    table_case = next(case for case in fixtures if case.reference_tables)
    table_case.parsed.tables[0].cells[0].text = "mutation"
    assert table_case.reference_tables[0].cells[0].text != "mutation"
    assert fixtures != cases()


def test_summary_counts_every_outcome_and_handles_undefined_rates() -> None:
    rows = [
        {"quality_score": 0.2, "accuracy": 0.2, "bad": True, "flagged": True},
        {"quality_score": 0.9, "accuracy": 0.2, "bad": True, "flagged": False},
        {"quality_score": 0.2, "accuracy": 1.0, "bad": False, "flagged": True},
        {"quality_score": 0.9, "accuracy": 1.0, "bad": False, "flagged": False},
    ]
    result = summarize(rows, seed=123)
    assert [
        result[key]
        for key in ("true_positive", "false_positive", "false_negative", "true_negative")
    ] == [1, 1, 1, 1]
    assert result["precision"] == result["recall"] == 0.5
    assert summarize(rows, seed=123) == result
    for interval in result["ci95"].values():
        assert 0 <= interval["lower"] <= 0.5 <= interval["upper"] <= 1
        assert 0 < interval["samples"] <= 2000
    empty_denominator = summarize([rows[-1]], seed=123)
    assert empty_denominator["precision"] is None
    assert empty_denominator["recall"] is None
    assert empty_denominator["ci95"]["precision"]["samples"] == 0


def test_evaluation_runs_offline_without_loading_corpus_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_read(*args: object, **kwargs: object) -> str:
        raise AssertionError("the synthetic gate evaluation must not read corpus files")

    settings = Settings()
    monkeypatch.setattr(Path, "open", no_read)
    report = evaluate(settings)
    assert report["split"] == "dev"
    overall = report["overall"]
    assert (overall["pages"], overall["bad_pages"], overall["good_pages"]) == (36, 18, 18)
    assert (
        overall["true_positive"],
        overall["false_positive"],
        overall["false_negative"],
        overall["true_negative"],
    ) == (6, 0, 12, 18)
    assert overall["precision"] == 1.0
    assert overall["recall"] == pytest.approx(1 / 3)
    assert {
        category: (
            metrics["true_positive"],
            metrics["false_positive"],
            metrics["false_negative"],
            metrics["true_negative"],
        )
        for category, metrics in report["categories"].items()
    } == {
        "ocr_corruption": (3, 0, 0, 3),
        "wrong_table_cells": (0, 0, 3, 3),
        "missed_line_items": (0, 0, 3, 3),
        "bilingual_field_errors": (0, 0, 3, 3),
        "empty_parse": (3, 0, 0, 3),
        "misleading_confidence": (0, 0, 3, 3),
    }
    assert report["failures"] == [
        f"{category}-{size}-fault"
        for size in (3, 5, 8)
        for category in (
            "wrong_table_cells",
            "missed_line_items",
            "bilingual_field_errors",
            "misleading_confidence",
        )
    ]
    rendered = markdown(report)
    assert all(case_id in rendered for case_id in report["failures"])
    assert all(category in rendered for category in CATEGORIES)


def test_checked_in_reports_match_fixture_version() -> None:
    def normalize_floats(value: object) -> object:
        if isinstance(value, float):
            return round(value, 12)
        if isinstance(value, list):
            return [normalize_floats(item) for item in value]
        if isinstance(value, dict):
            return {key: normalize_floats(item) for key, item in value.items()}
        return value

    report = evaluate(Settings())
    repository = Path(__file__).parents[2]
    json_path = repository / "docs/eval/review-gate-stress.json"
    markdown_path = json_path.with_suffix(".md")

    committed = json.loads(json_path.read_text(encoding="utf-8"))
    assert normalize_floats(committed) == normalize_floats(report)
    assert markdown_path.read_text(encoding="utf-8") == markdown(report)
