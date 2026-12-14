"""Deterministic hard-query set for the Phase 3b retrieval benchmark (DEV split only).

The original ground-truth questions all contain the document code, so exact keyword matching
solves them. This module derives harder queries from the *same* DEV facts, pages, and answer
boxes. Each query must still identify exactly one document; `validate_queries` enforces that.
The runner opens only DEV data. The original TEST split is considered contaminated and is not
valid confirmation evidence; see ``docs/eval/phase3b-test-freeze.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATASET_ROOT = ROOT.parent / "eval" / "datasets"
DEFAULT_QUERIES = ROOT / "queries_dev_v2.json"
GENERATOR_VERSION = "2.0.0"
SPLIT = "dev"

# Categories whose visible code and text are unique to one document. The remaining DEV
# categories reuse another category's text or code (for example `broken_text_layer-00` shows
# `FAKE-CLE-00`, the same code as `clean-00`), so "the correct document" is ambiguous and
# they are excluded from this benchmark. They belong to the parsing evaluation.
IN_SCOPE_CATEGORIES: tuple[str, ...] = (
    "bilingual",
    "clean",
    "gst_invoice",
    "merged_table",
    "receipt",
    "spanning_table",
)
EXCLUDED_CATEGORIES: dict[str, str] = {
    "scan": "image-only pages; text layer is absent and its code duplicates other documents",
    "fake_text_layer_scan": "image-only pages; its code duplicates the scan category",
    "broken_text_layer": "deliberately corrupt text layer; its visible code duplicates `clean`",
    "mixed_pages": "pages reuse the `clean` and `scan` codes, so relevance is ambiguous",
}

QUERY_TYPES: tuple[str, ...] = (
    "original",
    "code_nosep",
    "vendor_category",
    "hinglish",
    "hindi",
    "table_item",
)
HARD_QUERY_TYPES: tuple[str, ...] = tuple(kind for kind in QUERY_TYPES if kind != "original")

CATEGORY_PHRASE = {
    "bilingual": "bilingual record",
    "clean": "clean record",
    "gst_invoice": "GST invoice",
    "merged_table": "merged-table record",
    "receipt": "receipt",
    "spanning_table": "spanning-table record",
}
HINDI_CATEGORY = {
    "bilingual": "द्विभाषी दस्तावेज़",
    "gst_invoice": "जीएसटी चालान",
    "receipt": "रसीद",
}
TABLE_CATEGORIES = ("gst_invoice", "merged_table", "spanning_table")

_DOC_ID = re.compile(r"^synthetic-(?P<category>[a-z_]+)-(?P<index>\d+)$")
_VENDOR = re.compile(r"(\d+)$")
_ITEM = re.compile(r"Fake item (\d+)")


@dataclass(frozen=True)
class QueryRecord:
    query_id: str
    query_type: str
    language: str
    text: str
    document_id: str
    category: str
    vendor_index: str
    fact: str
    answer: str
    answer_aliases: tuple[str, ...]
    evidence_anchors: tuple[str, ...]
    answering_pages: tuple[int, ...]
    answer_bboxes: tuple[dict[str, float | int], ...]
    code: str

    def to_json(self) -> dict[str, Any]:
        return {
            "query_id": self.query_id,
            "query_type": self.query_type,
            "language": self.language,
            "text": self.text,
            "document_id": self.document_id,
            "category": self.category,
            "vendor_index": self.vendor_index,
            "fact": self.fact,
            "answer": self.answer,
            "answer_aliases": list(self.answer_aliases),
            "evidence_anchors": list(self.evidence_anchors),
            "answering_pages": list(self.answering_pages),
            "answer_bboxes": [dict(box) for box in self.answer_bboxes],
            "code": self.code,
        }

    @classmethod
    def from_json(cls, value: dict[str, Any]) -> QueryRecord:
        return cls(
            query_id=str(value["query_id"]),
            query_type=str(value["query_type"]),
            language=str(value["language"]),
            text=str(value["text"]),
            document_id=str(value["document_id"]),
            category=str(value["category"]),
            vendor_index=str(value["vendor_index"]),
            fact=str(value["fact"]),
            answer=str(value["answer"]),
            answer_aliases=tuple(str(item) for item in value["answer_aliases"]),
            evidence_anchors=tuple(str(item) for item in value.get("evidence_anchors", [])),
            answering_pages=tuple(int(item) for item in value["answering_pages"]),
            answer_bboxes=tuple(dict(box) for box in value["answer_bboxes"]),
            code=str(value["code"]),
        )


@dataclass(frozen=True)
class DevDocument:
    document_id: str
    category: str
    vendor_index: str
    code: str
    pdf: Path
    facts: dict[str, dict[str, Any]]


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def in_scope_dev_documents(dataset_root: Path = DATASET_ROOT) -> list[DevDocument]:
    """Load only DEV documents of in-scope categories; TEST ground truth is never opened."""
    manifest = _read_json(dataset_root / "MANIFEST.json")
    documents: list[DevDocument] = []
    for item in manifest["documents"]:
        if item["split"] != SPLIT:
            continue
        match = _DOC_ID.match(str(item["document_id"]))
        if match is None or match["category"] not in IN_SCOPE_CATEGORIES:
            continue
        truth = _read_json(dataset_root / str(item["ground_truth"]))
        if truth["split"] != SPLIT:
            raise ValueError("manifest and ground truth disagree about the split")
        facts = {str(question["id"]): question for question in truth["questions"]}
        vendor = _VENDOR.search(str(facts["seller"]["answer"]))
        if vendor is None:
            raise ValueError("seller answer has no vendor index")
        documents.append(
            DevDocument(
                document_id=str(item["document_id"]),
                category=match["category"],
                vendor_index=vendor.group(1),
                code=str(facts["code"]["answer"]),
                pdf=dataset_root / str(item["pdf"]),
                facts=facts,
            )
        )
    return sorted(documents, key=lambda doc: doc.document_id)


def _record(
    doc: DevDocument,
    kind: str,
    fact: str,
    text: str,
    language: str,
    *,
    answer_fact: str | None = None,
) -> QueryRecord:
    source = doc.facts[answer_fact or fact]
    item = _ITEM.search(str(source["question"])) if (answer_fact or fact) == "item_amount" else None
    return QueryRecord(
        query_id=f"{doc.document_id}:{kind}:{fact}",
        query_type=kind,
        language=language,
        text=text,
        document_id=doc.document_id,
        category=doc.category,
        vendor_index=doc.vendor_index,
        fact=fact,
        answer=str(source["answer"]),
        answer_aliases=tuple(str(alias) for alias in source["answer_aliases"]),
        evidence_anchors=() if item is None else (f"Fake item {item.group(1)}",),
        answering_pages=tuple(int(page) for page in source["answering_pages"]),
        answer_bboxes=tuple(dict(box) for box in source["answer_bboxes"]),
        code=doc.code,
    )


def _queries_for(doc: DevDocument) -> list[QueryRecord]:
    idx, cat = doc.vendor_index, CATEGORY_PHRASE[doc.category]
    nosep = doc.code.replace("-", "")
    queries = [
        _record(doc, "original", fact, str(question["question"]), str(question["language"]))
        for fact, question in sorted(doc.facts.items())
    ]
    queries += [
        _record(doc, "code_nosep", "seller", f"Which company issued {nosep}?", "en"),
        _record(doc, "code_nosep", "date", f"On which day was {nosep} issued?", "en"),
        _record(doc, "code_nosep", "total", f"What final amount is payable on {nosep}?", "en"),
        _record(
            doc,
            "vendor_category",
            "code",
            f"What is the document code of the {cat} from Demo Vendor {idx}?",
            "en",
        ),
        _record(
            doc,
            "vendor_category",
            "date",
            f"On which day was the {cat} from Demo Vendor {idx} issued?",
            "en",
        ),
        _record(
            doc,
            "vendor_category",
            "total",
            f"What final amount is payable on the {cat} from Demo Vendor {idx}?",
            "en",
        ),
        _record(
            doc,
            "hinglish",
            "total",
            f"Demo Vendor {idx} ke {cat} ka kul amount kitna hai?",
            "hinglish",
        ),
        _record(
            doc,
            "hinglish",
            "date",
            f"Demo Vendor {idx} ke {cat} ki issue date kya hai?",
            "hinglish",
        ),
    ]
    if doc.category in HINDI_CATEGORY:
        cat_hi = HINDI_CATEGORY[doc.category]
        queries += [
            _record(doc, "hindi", "total", f"वेंडर नंबर {idx} वाले {cat_hi} की कुल राशि क्या है?", "hi"),
            _record(
                doc,
                "hindi",
                "date",
                f"वेंडर नंबर {idx} वाले {cat_hi} की जारी करने की तारीख क्या है?",
                "hi",
            ),
        ]
    if doc.category in TABLE_CATEGORIES and "item_amount" in doc.facts:
        item = _ITEM.search(str(doc.facts["item_amount"]["question"]))
        if item is None:
            raise ValueError("item question does not name a line item")
        queries.append(
            _record(
                doc,
                "table_item",
                "item_amount",
                f"In the {cat} from Demo Vendor {idx}, what is the amount for "
                f"Fake item {item.group(1)}?",
                "en",
            )
        )
    return queries


def build_queries(dataset_root: Path = DATASET_ROOT) -> list[QueryRecord]:
    documents = in_scope_dev_documents(dataset_root)
    queries = [query for doc in documents for query in _queries_for(doc)]
    validate_queries(queries, documents)
    return sorted(queries, key=lambda query: query.query_id)


def _contains_token(text: str, token: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(token)}(?![\w])", text, re.IGNORECASE) is not None


def validate_queries(queries: list[QueryRecord], documents: list[DevDocument]) -> None:
    """Fail if a hard query is ambiguous, leaks its answer, or misses its document key."""
    by_key: dict[tuple[str, str], list[str]] = {}
    for doc in documents:
        by_key.setdefault((doc.category, doc.vendor_index), []).append(doc.document_id)
    seen: set[str] = set()
    for query in queries:
        if query.query_id in seen:
            raise ValueError(f"duplicate query id: {query.query_id}")
        seen.add(query.query_id)
        if query.query_type not in QUERY_TYPES:
            raise ValueError(f"unknown query type: {query.query_id}")
        if not query.answer_aliases or not query.answering_pages:
            raise ValueError(f"query has no answer evidence: {query.query_id}")
        if query.fact == "item_amount" and not query.evidence_anchors:
            raise ValueError(f"table query has no row anchor: {query.query_id}")
        if any(_contains_token(query.text, alias) for alias in query.answer_aliases):
            raise ValueError(f"query leaks its answer: {query.query_id}")
        if query.query_type == "original":
            continue
        matches = by_key.get((query.category, query.vendor_index), [])
        if matches != [query.document_id]:
            raise ValueError(f"query key is ambiguous or unknown: {query.query_id}")
        if query.query_type == "code_nosep":
            required = [query.code.replace("-", "")]
        else:
            phrase = (
                HINDI_CATEGORY[query.category]
                if query.query_type == "hindi"
                else CATEGORY_PHRASE[query.category]
            )
            required = [query.vendor_index, phrase]
        if not all(_contains_token(query.text, item) for item in required):
            raise ValueError(f"query is missing its document key: {query.query_id}")
        if _contains_token(query.text, query.code):
            raise ValueError(f"hard query contains the full document code: {query.query_id}")


def canonical_bytes(queries: list[QueryRecord]) -> bytes:
    payload = {
        "dataset": "unmess-phase3b-retrieval-queries",
        "generator_version": GENERATOR_VERSION,
        "split": SPLIT,
        "in_scope_categories": list(IN_SCOPE_CATEGORIES),
        "excluded_categories": EXCLUDED_CATEGORIES,
        "queries": [query.to_json() for query in queries],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return text.encode("utf-8")


def write_queries(path: Path = DEFAULT_QUERIES, dataset_root: Path = DATASET_ROOT) -> str:
    data = canonical_bytes(build_queries(dataset_root))
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path = DEFAULT_QUERIES) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_queries(path: Path = DEFAULT_QUERIES) -> list[QueryRecord]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["split"] != SPLIT:
        raise ValueError("the DEV runner refuses all TEST query sets")
    if payload.get("generator_version") != GENERATOR_VERSION:
        raise ValueError(f"expected query generator version {GENERATOR_VERSION}")
    return [QueryRecord.from_json(item) for item in payload["queries"]]


if __name__ == "__main__":
    print(write_queries())
