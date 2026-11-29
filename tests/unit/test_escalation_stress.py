from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval.escalation_stress import evaluate, markdown
from unmess.config import Settings


def _by_id(report: dict[str, object]) -> dict[str, dict[str, object]]:
    rows = report["scenarios"]
    assert isinstance(rows, list)
    return {str(row["scenario_id"]): row for row in rows}


def _normalize_floats(value: object) -> object:
    if isinstance(value, float):
        return round(value, 12)
    if isinstance(value, list):
        return [_normalize_floats(item) for item in value]
    if isinstance(value, dict):
        return {key: _normalize_floats(item) for key, item in value.items()}
    return value


def test_escalation_matrix_pins_routes_outcomes_and_final_review_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings()

    def no_file_reads(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("offline escalation fixtures must not read document files")

    monkeypatch.setattr(Path, "open", no_file_reads)
    report = evaluate(settings)
    rows = _by_id(report)

    assert report["summary"] == {
        "scenarios": 6,
        "escalated": 4,
        "recovered": 2,
        "fallback_unavailable": 1,
        "direct_vlm_unavailable": 1,
        "flagged_for_review": 3,
    }
    assert {
        scenario_id: (
            row["expected_trigger"],
            row["attempts"],
            row["final_success"],
            row["flagged_for_review"],
            row["outcome"],
        )
        for scenario_id, row in rows.items()
    } == {
        "acceptable_first_pass": ("none", ["pymupdf"], True, False, "accepted_first_pass"),
        "first_pass_failure_recovered": (
            "failure",
            ["pymupdf", "vlm"],
            True,
            False,
            "recovered",
        ),
        "first_pass_low_quality_recovered": (
            "low_quality",
            ["pymupdf", "vlm"],
            True,
            False,
            "recovered",
        ),
        "first_pass_failure_vlm_unavailable": (
            "failure",
            ["pymupdf", "vlm"],
            False,
            True,
            "fallback_unavailable",
        ),
        "first_pass_low_quality_still_poor": (
            "low_quality",
            ["pymupdf", "vlm"],
            True,
            True,
            "escalated_but_review_required",
        ),
        "direct_vlm_unavailable": (
            "direct_vlm",
            ["vlm"],
            False,
            True,
            "direct_vlm_unavailable",
        ),
    }
    recovered_first_score = rows["first_pass_low_quality_recovered"]["first_quality_score"]
    assert isinstance(recovered_first_score, float)
    assert recovered_first_score < 0.70
    assert rows["first_pass_low_quality_recovered"]["final_quality_score"] == 1.0
    still_poor_score = rows["first_pass_low_quality_still_poor"]["final_quality_score"]
    assert isinstance(still_poor_score, float)
    assert still_poor_score < 0.70
    assert rows["first_pass_failure_vlm_unavailable"]["review_reasons"] == [
        "parser_failed",
        "below_quality_threshold",
        "empty_text",
    ]
    for row in rows.values():
        attempts = row["attempts"]
        assert isinstance(attempts, list)
        assert row["previous_attempt_preserved"] is (len(attempts) == 2)


def test_escalation_checked_in_reports_match_fixture_version() -> None:
    report = evaluate(Settings())
    repository = Path(__file__).parents[2]
    json_path = repository / "docs/eval/escalation-stress.json"
    markdown_path = json_path.with_suffix(".md")

    committed = json.loads(json_path.read_text(encoding="utf-8"))
    assert _normalize_floats(committed) == _normalize_floats(report)
    assert markdown_path.read_text(encoding="utf-8") == markdown(report)
