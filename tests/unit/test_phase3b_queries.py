from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from eval_phase3b import queries as q
from eval_phase3b.queries import (
    CATEGORY_PHRASE,
    DEFAULT_QUERIES,
    EXCLUDED_CATEGORIES,
    HARD_QUERY_TYPES,
    IN_SCOPE_CATEGORIES,
    build_queries,
    canonical_bytes,
    in_scope_dev_documents,
    load_queries,
    validate_queries,
)

ROOT = Path(__file__).resolve().parents[2]
CRITERIA = ROOT / "docs" / "eval" / "phase3b-criteria.md"


def test_committed_query_file_is_exactly_the_deterministic_generator_output() -> None:
    assert DEFAULT_QUERIES.read_bytes() == canonical_bytes(build_queries())


def test_registered_hash_in_criteria_matches_the_query_file() -> None:
    registered = re.search(r"queries_sha256: ([0-9a-f]{64})", CRITERIA.read_text(encoding="utf-8"))
    assert registered is not None
    assert registered.group(1) == hashlib.sha256(DEFAULT_QUERIES.read_bytes()).hexdigest()


def test_query_set_denominators_are_pinned() -> None:
    queries = load_queries()
    counts = collections.Counter(query.query_type for query in queries)
    assert len(queries) == 378
    assert dict(counts) == {
        "original": 122,
        "code_nosep": 81,
        "vendor_category": 81,
        "hinglish": 54,
        "hindi": 26,
        "table_item": 14,
    }
    assert sum(counts[kind] for kind in HARD_QUERY_TYPES) == 256
    assert {query.category for query in queries} == set(IN_SCOPE_CATEGORIES)
    assert len({query.document_id for query in queries}) == 27


def test_hard_queries_never_contain_the_full_document_code() -> None:
    for query in load_queries():
        if query.query_type == "original":
            continue
        assert query.code.casefold() not in query.text.casefold()


def test_generation_reads_only_dev_ground_truth(monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = json.loads((q.DATASET_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    test_ground_truth = {
        (q.DATASET_ROOT / item["ground_truth"]).resolve()
        for item in manifest["documents"]
        if item["split"] == "test"
    }
    assert test_ground_truth
    opened: list[Path] = []
    original = q._read_json

    def recording(path: Path) -> Any:
        opened.append(path.resolve())
        return original(path)

    monkeypatch.setattr(q, "_read_json", recording)
    build_queries()
    assert opened
    assert not test_ground_truth.intersection(opened)


def test_dev_loader_refuses_replacement_test_payload(tmp_path: Path) -> None:
    payload = json.loads(DEFAULT_QUERIES.read_text(encoding="utf-8"))
    payload["split"] = "phase3b-test-v2"
    replacement = tmp_path / "queries_test_v2.json"
    replacement.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="refuses all TEST"):
        load_queries(replacement)


def test_table_queries_register_the_exact_row_anchor() -> None:
    table_queries = [query for query in load_queries() if query.fact == "item_amount"]
    assert table_queries
    assert all(len(query.evidence_anchors) == 1 for query in table_queries)
    assert all(query.evidence_anchors[0] in query.text for query in table_queries)


def test_excluded_categories_are_not_in_scope_and_have_reasons() -> None:
    assert not set(EXCLUDED_CATEGORIES) & set(IN_SCOPE_CATEGORIES)
    assert all(EXCLUDED_CATEGORIES.values())
    documents = in_scope_dev_documents()
    assert {doc.category for doc in documents} == set(IN_SCOPE_CATEGORIES)


def test_validator_rejects_ambiguous_leaky_and_keyless_queries() -> None:
    documents = in_scope_dev_documents()
    queries = [item for item in load_queries() if item.query_type != "original"]
    base = next(item for item in queries if item.query_type == "vendor_category")

    validate_queries(queries, documents)

    ambiguous = dataclasses.replace(base, query_id="x:1", vendor_index="99")
    with pytest.raises(ValueError, match="ambiguous or unknown"):
        validate_queries([ambiguous], documents)

    leaky = dataclasses.replace(base, query_id="x:2", text=f"{base.text} {base.answer}")
    with pytest.raises(ValueError, match="leaks its answer"):
        validate_queries([leaky], documents)

    keyless = dataclasses.replace(base, query_id="x:3", text="What is the total?")
    with pytest.raises(ValueError, match="missing its document key"):
        validate_queries([keyless], documents)

    with_code = dataclasses.replace(
        base,
        query_id="x:4",
        text=f"{base.text} {base.code}",
        answer_aliases=("zzz-not-in-text",),
    )
    with pytest.raises(ValueError, match="full document code"):
        validate_queries([with_code], documents)

    with pytest.raises(ValueError, match="duplicate query id"):
        validate_queries([base, base], documents)


def test_every_hard_query_type_names_its_category_or_code_variant() -> None:
    for query in load_queries():
        if query.query_type in {"vendor_category", "hinglish", "table_item"}:
            assert CATEGORY_PHRASE[query.category] in query.text
        if query.query_type == "code_nosep":
            assert query.code.replace("-", "") in query.text
