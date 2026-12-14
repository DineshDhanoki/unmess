"""Model-free answer grounding checks (levels 1 and 2). No LLM is involved.

Level 1, context hit: a retrieved chunk of the *correct document* literally contains the
reference answer. If this is false, no reader could answer from the retrieved context.

Level 2, citation check: the top-ranked chunk is in the correct document and its page and
bounding box intersect the reference answer location. This is the citation a user would see.

`wrong_document_value_at_1` counts the dangerous case: the top chunk contains the answer
string but belongs to another document (the same total appears on many fictional documents),
so an answer would look right while citing the wrong source.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from eval.metrics.citation_accuracy import citation_accuracy, intersects
from eval_phase3b.corpus import Ranked
from eval_phase3b.queries import QueryRecord
from unmess.models import Answer, BBox


def _normalized(text: str) -> str:
    return " ".join(text.casefold().replace("|", " ").split())


def alias_in_text(aliases: Sequence[str], text: str) -> bool:
    """Boundary-aware containment so `500` does not match `1500` or `5.00`."""
    haystack = _normalized(text)
    for alias in aliases:
        needle = _normalized(alias)
        if not needle:
            continue
        pattern = rf"(?<![\w.,-]){re.escape(needle)}(?![\w-])(?![.,]\d)"
        if re.search(pattern, haystack):
            return True
    return False


def answer_boxes(query: QueryRecord) -> list[BBox]:
    return [BBox.model_validate(box) for box in query.answer_bboxes]


def has_answer_evidence(item: Ranked, query: QueryRecord) -> bool:
    """Require the answer and, for table questions, the named row in the same chunk."""
    return alias_in_text(query.answer_aliases, item.text) and all(
        alias_in_text((anchor,), item.text) for anchor in query.evidence_anchors
    )


def is_relevant(item: Ranked, query: QueryRecord) -> bool:
    """Answer-bearing chunk in the right document, page, and source region."""
    if item.document_id != query.document_id:
        return False
    if not has_answer_evidence(item, query):
        return False
    if not set(item.page_numbers).intersection(query.answering_pages):
        return False
    boxes = answer_boxes(query)
    return not boxes or any(
        intersects(chunk_box, answer_box) for chunk_box in item.bboxes for answer_box in boxes
    )


def context_hit(query: QueryRecord, ranked: Sequence[Ranked], k: int) -> bool:
    return any(
        item.document_id == query.document_id and has_answer_evidence(item, query)
        for item in ranked[:k]
    )


def wrong_document_value_at_1(query: QueryRecord, ranked: Sequence[Ranked]) -> bool:
    if not ranked:
        return False
    top = ranked[0]
    return top.document_id != query.document_id and alias_in_text(query.answer_aliases, top.text)


def citation_correct_at_1(query: QueryRecord, ranked: Sequence[Ranked]) -> bool:
    if not ranked or ranked[0].document_id != query.document_id:
        return False
    if not has_answer_evidence(ranked[0], query):
        return False
    answer = Answer(
        id=query.fact,
        question=query.text,
        answer=query.answer,
        answer_type="text",
        answer_aliases=list(query.answer_aliases),
        language="hi" if query.language == "hi" else "en",
        answering_pages=list(query.answering_pages),
        answer_bboxes=answer_boxes(query),
    )
    top = ranked[0]
    return citation_accuracy(answer, list(top.page_numbers), list(top.bboxes)) == 1.0
