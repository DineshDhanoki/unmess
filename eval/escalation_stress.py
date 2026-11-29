"""Offline DEV stress test for post-parse escalation and VLM failure handling."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from unmess.config import Settings
from unmess.parsing.base import ParsedPage
from unmess.parsing.page_features import PageFeatures
from unmess.parsing.router import PageRouter

DEFAULT_OUTPUT = Path("docs/eval/escalation-stress.json")
SOURCE_TEXT = "Synthetic service record with enough readable embedded text for evaluation."
GOOD_TEXT = SOURCE_TEXT
BAD_TEXT = "qxzvbfkpm " * 25


@dataclass(frozen=True)
class ParserResult:
    text: str = ""
    success: bool = True
    error: str = "synthetic parser unavailable"


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    expected_trigger: Literal["none", "failure", "low_quality", "direct_vlm"]
    features: PageFeatures
    pymupdf: ParserResult
    docling: ParserResult
    vlm: ParserResult


class StubParser:
    def __init__(self, name: str, result: ParserResult) -> None:
        self.name = name
        self.result = result
        self.calls = 0

    def parse_page(self, _pdf: Path, page_number: int) -> ParsedPage:
        self.calls += 1
        if not self.result.success:
            return ParsedPage.failed(page_number, self.name, self.result.error)
        return ParsedPage(page_number, self.name, text=self.result.text)


def _features(*, aligned: bool = True, scan: bool = False) -> PageFeatures:
    return PageFeatures(
        embedded_text="" if scan else SOURCE_TEXT,
        embedded_text_density=0.0 if scan else 0.25,
        image_coverage=1.0 if scan else 0.0,
        scan_likelihood=1.0 if scan else 0.0,
        table_likelihood=0.0,
        skew_degrees=0.0,
        garbled_character_ratio=0.0,
        dominant_script="unknown" if scan else "Latin",
        layout_complexity=0.0,
        text_ink_alignment=1.0 if aligned else 0.0,
        rendered_noise_score=0.0,
        uncovered_ink_ratio=0.0,
    )


def scenarios() -> tuple[Scenario, ...]:
    unused = ParserResult(GOOD_TEXT)
    unavailable = ParserResult(success=False)
    return (
        Scenario(
            "acceptable_first_pass",
            "none",
            _features(),
            ParserResult(GOOD_TEXT),
            unused,
            unused,
        ),
        Scenario(
            "first_pass_failure_recovered",
            "failure",
            _features(),
            unavailable,
            unused,
            ParserResult(GOOD_TEXT),
        ),
        Scenario(
            "first_pass_low_quality_recovered",
            "low_quality",
            _features(aligned=False),
            ParserResult(BAD_TEXT),
            unused,
            ParserResult(GOOD_TEXT),
        ),
        Scenario(
            "first_pass_failure_vlm_unavailable",
            "failure",
            _features(),
            unavailable,
            unused,
            unavailable,
        ),
        Scenario(
            "first_pass_low_quality_still_poor",
            "low_quality",
            _features(aligned=False),
            ParserResult(BAD_TEXT),
            unused,
            ParserResult(BAD_TEXT),
        ),
        Scenario(
            "direct_vlm_unavailable",
            "direct_vlm",
            _features(scan=True),
            unused,
            unused,
            unavailable,
        ),
    )


def _outcome(page: ParsedPage) -> str:
    escalated = len(page.attempts) == 2
    if escalated and not page.success:
        return "fallback_unavailable"
    if escalated and page.review_reasons:
        return "escalated_but_review_required"
    if escalated:
        return "recovered"
    if page.parser_name == "vlm" and not page.success:
        return "direct_vlm_unavailable"
    return "accepted_first_pass"


def evaluate(settings: Settings | None = None) -> dict[str, object]:
    active_settings = settings or Settings()
    rows: list[dict[str, object]] = []
    for scenario in scenarios():

        def feature_provider(
            _pdf: Path,
            _page: int,
            selected_features: PageFeatures = scenario.features,
        ) -> PageFeatures:
            return selected_features

        parsers = {
            "pymupdf": StubParser("pymupdf", scenario.pymupdf),
            "docling": StubParser("docling", scenario.docling),
            "vlm": StubParser("vlm", scenario.vlm),
        }
        router = PageRouter(
            active_settings,
            pymupdf_parser=parsers["pymupdf"],
            docling_parser=parsers["docling"],
            vlm_parser=parsers["vlm"],
            feature_provider=feature_provider,
        )
        page = router.parse_page(Path(f"{scenario.scenario_id}.pdf"), 1)
        first = page.attempts[0]
        rows.append(
            {
                "scenario_id": scenario.scenario_id,
                "expected_trigger": scenario.expected_trigger,
                "first_parser": first.parser,
                "first_success": first.succeeded,
                "first_quality_score": first.quality_score,
                "attempts": [attempt.parser for attempt in page.attempts],
                "escalated": len(page.attempts) == 2,
                "final_parser": page.parser_name,
                "final_success": page.success,
                "final_quality_score": page.quality_score,
                "flagged_for_review": bool(page.review_reasons),
                "review_reasons": page.review_reasons,
                "previous_attempt_preserved": page.previous_attempt is not None,
                "outcome": _outcome(page),
                "parser_calls": {name: parser.calls for name, parser in parsers.items()},
            }
        )
    return {
        "fixture_version": 1,
        "split": "dev",
        "offline": True,
        "settings": {"quality_review_threshold": active_settings.quality_review_threshold},
        "summary": {
            "scenarios": len(rows),
            "escalated": sum(bool(row["escalated"]) for row in rows),
            "recovered": sum(row["outcome"] == "recovered" for row in rows),
            "fallback_unavailable": sum(row["outcome"] == "fallback_unavailable" for row in rows),
            "direct_vlm_unavailable": sum(
                row["outcome"] == "direct_vlm_unavailable" for row in rows
            ),
            "flagged_for_review": sum(bool(row["flagged_for_review"]) for row in rows),
        },
        "scenarios": rows,
    }


def markdown(report: dict[str, object]) -> str:
    summary = report["summary"]
    assert isinstance(summary, dict)
    rows = report["scenarios"]
    assert isinstance(rows, list)
    lines = [
        "# Post-parse escalation synthetic DEV stress test",
        "",
        "Run `uv run python -m eval.escalation_stress` from the repository root to "
        "regenerate this report and its JSON companion.",
        "",
        "This offline matrix injects deterministic parser-adapter results into the real "
        "`PageRouter`. It exercises first-pass failure, successful but low-quality output, "
        "local VLM recovery, unavailable VLM behavior, a still-poor fallback, and a direct "
        "VLM control. It makes no model, network, or accuracy-improvement claim.",
        "",
        "## Outcomes",
        "",
        f"- Scenarios: {summary['scenarios']}",
        f"- Escalated after a non-VLM first pass: {summary['escalated']}",
        f"- Recovered without review reasons: {summary['recovered']}",
        f"- Escalations ending in unavailable VLM: {summary['fallback_unavailable']}",
        f"- Direct VLM routes ending unavailable: {summary['direct_vlm_unavailable']}",
        f"- Final pages flagged for review: {summary['flagged_for_review']}",
        "",
        "| Scenario | Trigger | Attempts | Final success | Final quality | Reviewed | Outcome |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for row in rows:
        assert isinstance(row, dict)
        attempts = " → ".join(str(value) for value in row["attempts"])
        lines.append(
            f"| {row['scenario_id']} | {row['expected_trigger']} | {attempts} | "
            f"{row['final_success']} | {float(row['final_quality_score']):.3f} | "
            f"{row['flagged_for_review']} | {row['outcome']} |"
        )
    lines.extend(
        [
            "",
            "A recovery here means only that the deterministic fallback cleared the current "
            "quality/review gates. Accuracy improvement requires reference data and is not "
            "claimed by this stress test. Frozen Phase 2 evaluation artifacts are unchanged.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    report = evaluate()
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    arguments.output.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    summary = report["summary"]
    assert isinstance(summary, dict)
    print(f"wrote scenarios={summary['scenarios']} result_files=2")


if __name__ == "__main__":
    main()
