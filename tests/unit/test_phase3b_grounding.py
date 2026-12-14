from __future__ import annotations

import dataclasses

from eval_phase3b.corpus import Ranked
from eval_phase3b.grounding import (
    alias_in_text,
    citation_correct_at_1,
    context_hit,
    is_relevant,
    wrong_document_value_at_1,
)
from eval_phase3b.queries import QueryRecord
from unmess.models import BBox


def _query() -> QueryRecord:
    return QueryRecord(
        query_id="synthetic-receipt-00:test:total",
        query_type="vendor_category",
        language="en",
        text="What final amount is payable on the receipt from Demo Vendor 00?",
        document_id="synthetic-receipt-00",
        category="receipt",
        vendor_index="00",
        fact="total",
        answer="10,000",
        answer_aliases=("10,000", "INR 10,000"),
        evidence_anchors=(),
        answering_pages=(1,),
        answer_bboxes=({"page": 1, "x0": 0.1, "y0": 0.2, "x1": 0.7, "y1": 0.3},),
        code="FAKE-REC-00",
    )


def _ranked(
    document_id: str,
    text: str,
    *,
    page: int = 1,
    box: tuple[float, float, float, float] = (0.1, 0.1, 0.8, 0.5),
) -> Ranked:
    return Ranked(
        document_id=document_id,
        chunk_id=f"{document_id}:c",
        text=text,
        page_numbers=(page,),
        bboxes=(BBox(page=page, x0=box[0], y0=box[1], x1=box[2], y1=box[3]),),
    )


def test_alias_matching_respects_number_boundaries() -> None:
    assert alias_in_text(["10,000"], "Total INR: 10,000")
    assert alias_in_text(["500"], "| Fake item 4 | 4 | 500 |")
    assert not alias_in_text(["10,000"], "Total INR: 110,000")
    assert not alias_in_text(["500"], "Amount 1500")
    assert not alias_in_text(["500"], "Amount 500.75")
    assert alias_in_text(["2026-02-01"], "Issue date: 2026-02-01")
    assert not alias_in_text([""], "anything")


def test_relevance_requires_document_page_and_box() -> None:
    query = _query()
    assert is_relevant(_ranked("synthetic-receipt-00", "Total INR: 10,000"), query)
    assert not is_relevant(_ranked("synthetic-clean-00", "Total INR: 10,000"), query)
    assert not is_relevant(_ranked("synthetic-receipt-00", "Seller: Demo Vendor 00"), query)
    assert not is_relevant(_ranked("synthetic-receipt-00", "x", page=2), query)
    assert not is_relevant(_ranked("synthetic-receipt-00", "x", box=(0.1, 0.6, 0.8, 0.9)), query)


def test_context_hit_is_scoped_to_the_correct_document() -> None:
    query = _query()
    right = _ranked("synthetic-receipt-00", "Total INR: 10,000")
    other = _ranked("synthetic-clean-00", "Total INR: 10,000")
    assert context_hit(query, [other, right], 2)
    assert not context_hit(query, [other, right], 1)
    assert not context_hit(query, [other], 5)
    assert not context_hit(query, [_ranked("synthetic-receipt-00", "no amount here")], 1)


def test_wrong_document_value_flags_a_confident_but_misattributed_answer() -> None:
    query = _query()
    other = _ranked("synthetic-clean-00", "Total INR: 10,000")
    right = _ranked("synthetic-receipt-00", "Total INR: 10,000")
    assert wrong_document_value_at_1(query, [other, right])
    assert not wrong_document_value_at_1(query, [right, other])
    assert not wrong_document_value_at_1(query, [])
    assert not wrong_document_value_at_1(query, [_ranked("synthetic-clean-00", "no value")])


def test_citation_check_needs_correct_document_page_and_overlapping_box() -> None:
    query = _query()
    good = _ranked("synthetic-receipt-00", "Total INR: 10,000")
    assert citation_correct_at_1(query, [good])
    assert not citation_correct_at_1(query, [])
    assert not citation_correct_at_1(query, [_ranked("synthetic-clean-00", "t")])
    assert not citation_correct_at_1(query, [_ranked("synthetic-receipt-00", "t", page=2)])
    assert not citation_correct_at_1(
        query, [_ranked("synthetic-receipt-00", "t", box=(0.1, 0.6, 0.8, 0.9))]
    )
    assert not citation_correct_at_1(query, [_ranked("synthetic-clean-00", "t"), good])


def test_wrong_table_row_with_plausible_value_is_not_answer_evidence() -> None:
    query = dataclasses.replace(
        _query(),
        fact="item_amount",
        answer="500",
        answer_aliases=("500",),
        evidence_anchors=("Fake item 4",),
    )
    wrong_row = _ranked("synthetic-receipt-00", "Fake item 3 | 3 | 500")
    correct_row = _ranked("synthetic-receipt-00", "Fake item 4 | 4 | 500")
    assert not is_relevant(wrong_row, query)
    assert not citation_correct_at_1(query, [wrong_row])
    assert not context_hit(query, [wrong_row], 1)
    assert is_relevant(correct_row, query)
    assert citation_correct_at_1(query, [correct_row])
