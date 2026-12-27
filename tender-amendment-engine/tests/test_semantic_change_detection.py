"""
Unit tests for Phase 2: Advanced Semantic Change Detection.

Covers:
- Numerical changes (INR lakh/crore, duration days, %, direction)
- Semantic changes (modality shift preferred -> mandatory, FY window shift at same amount)
- Deadline changes (submission_closing vs. bid_opening separation)
- Added clauses & missing original clauses
- Deleted clauses & replaced clauses
- Unchanged clauses
- Renamed / moved clauses & subject disambiguation (bid validity vs. bank guarantee)
- Ambiguous matching & tie detection
- Evidence grounding & page-level quote verification
- Calibrated confidence (does not blindly trust LLM confidence)
- Token-level diff segments
- Full end-to-end analyze_amendments() integration when rank_bm25 is available
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import (
    AmendmentItem,
    ChecklistItem,
    DocumentExtractionQuality,
    TenderClause,
)
from core.semantic_diff import (
    analyze_semantic_change,
    compute_diff_segments,
    extract_financial_years,
    parse_number_and_unit,
)
from core.verifier import (
    build_evidence_grounding,
    compute_calibrated_confidence,
    compute_change_id,
    verify_quote_in_text,
)


def _clause(cid: str, text: str, title: str = "", page: int = 1, section: str = "") -> TenderClause:
    return TenderClause(
        clause_id=cid,
        title=title,
        text=text,
        page_number=page,
        document_name="tender.pdf",
        section_heading=section or title,
        original_text=text,
    )


def _amd(aid: str, text: str, hint: str | None = None, page: int = 1, existing: str | None = None, revised: str | None = None) -> AmendmentItem:
    return AmendmentItem(
        amendment_id=aid,
        raw_text=text,
        referenced_clause_hint=hint,
        page_number=page,
        document_name="corrigendum.pdf",
        existing_text=existing,
        revised_text=revised,
    )


def test_numerical_and_currency_normalization():
    num, unit, norm = parse_number_and_unit("INR 5 Crore")
    assert num == 5.0
    assert unit == "INR Crore"
    assert norm == 50_000_000.0

    num2, unit2, norm2 = parse_number_and_unit("Rs. 75 Lakh")
    assert num2 == 75.0
    assert unit2 == "INR Lakh"
    assert norm2 == 7_500_000.0

    orig = _clause("Clause 4.1", "Bidders shall furnish EMD of INR 5 Crore valid for 90 days.", "EMD", page=3)
    amd = _amd("AMD-1", "EMD amount is increased from INR 5 Crore to INR 8 Crore.", hint="Clause 4.1", page=1)
    sem = analyze_semantic_change(orig, amd)

    assert sem.change_category == "FINANCIAL_CHANGE"
    assert sem.change_direction == "INCREASED"
    assert sem.old_numerical_value == 5.0
    assert sem.new_numerical_value == 8.0
    assert sem.unit == "INR Crore"
    assert sem.is_unchanged is False
    assert "INR 5 Crore" in (sem.old_value or "")
    assert "INR 8 Crore" in (sem.new_value or "")


def test_generic_numerical_change_and_decreased_direction():
    orig = _clause("Clause 8.2", "The buffer margin shall be 15 units.", "Buffer Margin", page=5)
    amd = _amd("AMD-2", "The buffer margin is reduced from 15 units to 10 units.", hint="Clause 8.2", page=1)
    sem = analyze_semantic_change(orig, amd)

    assert sem.change_category == "NUMERICAL_CHANGE"
    assert sem.change_direction == "DECREASED"
    assert sem.old_numerical_value == 15.0
    assert sem.new_numerical_value == 10.0


def test_semantic_modality_shift_preferred_to_mandatory():
    orig = _clause(
        "Clause 6.1",
        "Grid-Forming (GFM) inverter capability is preferred but optional for this BESS tender.",
        "Technical Specs",
        page=4,
    )
    amd = _amd(
        "AMD-3",
        "With respect to inverter grid support, Grid-Forming (GFM) capability shall now be MANDATORY instead of optional.",
    )
    sem = analyze_semantic_change(orig, amd)

    assert sem.change_category == "TECHNICAL_CHANGE"
    assert sem.change_direction == "STRICTER"
    assert sem.changed_parameter == "Grid-Forming (GFM) Capability"
    assert "stricter" in sem.impact_explanation.lower()


def test_fy_window_shift_with_same_amount():
    fys = extract_financial_years("during last three financial years (FY 15-16, 16-17 & 17-18)")
    assert fys == ["FY 2015-16", "FY 2016-17", "FY 2017-18"]

    orig = _clause(
        "Clause 2.6.5(4)",
        "Minimum average annual turnover of INR 10 crore from related business during last three financial years (FY 15-16, 16-17 & 17-18).",
        "Turnover",
        page=15,
    )
    amd = _amd(
        "AMD-4",
        "Minimum average annual turnover remains INR 10 crore; the financial years become FY 16-17, 17-18 & 18-19.",
        hint="Clause 2.6.5(4)",
        page=1,
    )
    sem = analyze_semantic_change(orig, amd)

    assert sem.is_unchanged is False
    assert sem.change_category == "ELIGIBILITY_CHANGE"
    assert sem.change_direction == "SHIFTED"
    assert sem.financial_years_old == ["FY 2015-16", "FY 2016-17", "FY 2017-18"]
    assert sem.financial_years_new == ["FY 2016-17", "FY 2017-18", "FY 2018-19"]
    assert "2018-19" in sem.impact_explanation


def test_deadline_change_submission_vs_opening():
    orig_close = _clause("Clause 2.1", "Last date and time for online submission of bids is 10 December 2026, 5:00 PM.", "Submission")
    amd_close = _amd("AMD-5", "The last date and time for online submission of bids is extended from 10 December 2026 to 17 December 2026.", hint="Clause 2.1")
    sem_close = analyze_semantic_change(orig_close, amd_close)
    assert sem_close.change_category == "DEADLINE_CHANGE"
    assert sem_close.date_kind == "submission_closing"
    assert sem_close.change_direction == "EXTENDED"

    orig_open = _clause("Clause 2.1", "Bids will be opened on 11 December 2026, 11:00 AM.", "Opening")
    amd_open = _amd("AMD-6", "Bids will be opened on 18 December 2026, 11:00 AM in place of 11 December 2026, 11:00 AM.", hint="Clause 2.1")
    sem_open = analyze_semantic_change(orig_open, amd_open)
    assert sem_open.change_category == "DEADLINE_CHANGE"
    assert sem_open.date_kind == "bid_opening"
    assert "informational" in sem_open.impact_explanation.lower()


def test_added_deleted_replaced_and_clarified():
    # Added (missing original clause)
    sem_add = analyze_semantic_change(None, _amd("AMD-A", "New clause added: bidders must submit cyber audit certificate."))
    assert sem_add.change_category == "ADDED"
    assert sem_add.legacy_change_type == "ADDED"
    assert sem_add.change_direction == "ADDED"

    # Deleted
    orig_del = _clause("Clause 9.1", "Bidder must submit hard copy notarized affidavit.")
    sem_del = analyze_semantic_change(orig_del, _amd("AMD-D", "Clause 9.1 stands deleted and omitted.", hint="Clause 9.1"))
    assert sem_del.change_category == "DELETED"
    assert sem_del.legacy_change_type == "DELETED"
    assert sem_del.change_direction == "REMOVED"

    # Replaced
    orig_rep = _clause("Clause 10.3", "Arbitration venue shall be Mumbai.")
    sem_rep = analyze_semantic_change(orig_rep, _amd("AMD-R", "Clause 10.3 shall be read as 'Panaji, Goa' instead of 'Mumbai'.", hint="Clause 10.3"))
    assert sem_rep.change_category == "REPLACED"
    assert sem_rep.change_direction == "REPLACED"
    assert sem_rep.old_value == "Mumbai"
    assert sem_rep.new_value == "Panaji, Goa"

    # Clarified
    orig_clr = _clause("Clause 11.1", "Queries may be submitted via portal.")
    sem_clr = analyze_semantic_change(orig_clr, _amd("AMD-C", "It is clarified for avoidance of doubt that email queries will also be acknowledged.", hint="Clause 11.1"))
    assert sem_clr.change_category == "CLARIFIED"
    assert sem_clr.legacy_change_type == "CLARIFIED"


def test_unchanged_clause_detected():
    text = "The bidder shall maintain valid GST registration throughout the contract duration."
    orig = _clause("Clause 12.1", text, "GST Registration", page=6)
    amd = _amd("AMD-U", f"Clause 12.1: {text}", hint="Clause 12.1", page=2)
    sem = analyze_semantic_change(orig, amd)

    assert sem.is_unchanged is True
    assert sem.change_category == "UNCHANGED"
    assert sem.change_direction == "UNCHANGED"


def test_old_value_conflict_flagged():
    orig = _clause("Clause 6.2", "Bids shall remain valid for 90 days from the last date of submission.", "Bid Validity", page=4)
    amd = _amd("AMD-X", "Clause 6.2: Bid validity is extended from 60 days to 120 days.", hint="Clause 6.2", page=1)
    sem = analyze_semantic_change(orig, amd)
    assert sem.old_value_conflict is True


def test_evidence_grounding_and_quote_verification():
    orig = _clause("Clause 6.2", "Bids shall remain valid for 90 days from the last date of submission.", "Bid Validity", page=4)
    amd = _amd("AMD-1", "The bid validity period is extended from 90 days to 120 days.", hint="Clause 6.2", page=2)

    assert verify_quote_in_text("valid for 90 days", orig.text) is True
    assert verify_quote_in_text("valid for 180 days", orig.text) is False

    ev_ok = build_evidence_grounding(orig, amd, "valid for 90 days", "extended from 90 days to 120 days", "90 days", "120 days")
    assert ev_ok.original_quote_verified is True
    assert ev_ok.amendment_quote_verified is True
    assert ev_ok.original_page_number == 4
    assert ev_ok.amendment_page_number == 2

    ev_bad = build_evidence_grounding(orig, amd, "fabricated non-existent quote", "120 days", "999 days", "120 days")
    assert ev_bad.original_quote_verified is False
    assert ev_bad.verification_notes


def test_calibrated_confidence_never_blindly_trusts_llm():
    orig = _clause("Clause 6.2", "Bids shall remain valid for 90 days.", "Bid Validity", page=4)
    amd = _amd("AMD-1", "Bid validity is extended from 90 days to 120 days.", hint="Clause 6.2", page=1)
    ev_verified = build_evidence_grounding(orig, amd, orig.text, amd.raw_text, "90 days", "120 days")
    ev_unverified = build_evidence_grounding(None, amd, "missing", amd.raw_text, None, "120 days")

    good_q = DocumentExtractionQuality(score=98, status="GOOD", total_pages=5, readable_pages=5)
    poor_q = DocumentExtractionQuality(score=40, status="INCOMPLETE", total_pages=5, readable_pages=2)

    score_high, bd_high = compute_calibrated_confidence(
        retrieval_score=0.96,
        match_method="stage1_exact",
        has_matched_clause=True,
        is_tie=False,
        is_ambiguous=False,
        evidence=ev_verified,
        has_structured_delta=True,
        is_unchanged=False,
        tender_quality=good_q,
        amendment_quality=good_q,
        llm_confidence=0.95,
    )
    assert score_high >= 0.85
    assert "retrieval" in bd_high and "evidence_grounding" in bd_high

    # Missing original clause + LLM falsely claiming 0.99 confidence MUST be capped low
    score_unmatched, _ = compute_calibrated_confidence(
        retrieval_score=0.0,
        match_method="none",
        has_matched_clause=False,
        is_tie=False,
        is_ambiguous=False,
        evidence=ev_unverified,
        has_structured_delta=True,
        is_unchanged=False,
        tender_quality=poor_q,
        amendment_quality=poor_q,
        llm_confidence=0.99,
    )
    assert score_unmatched <= 0.62

    # Tie / ambiguous must also clamp even when LLM claims 0.99
    score_tie, _ = compute_calibrated_confidence(
        retrieval_score=0.80,
        match_method="stage2_hybrid",
        has_matched_clause=True,
        is_tie=True,
        is_ambiguous=True,
        evidence=ev_verified,
        has_structured_delta=False,
        is_unchanged=False,
        llm_confidence=0.99,
    )
    assert score_tie <= 0.65


def test_diff_segments_and_change_id():
    orig_segs, amd_segs = compute_diff_segments(
        "EMD valid for 90 days from deadline.",
        "EMD valid for 120 days from deadline.",
    )
    assert any(s.op == "delete" and "90" in s.text for s in orig_segs)
    assert any(s.op == "insert" and "120" in s.text for s in amd_segs)

    cid1 = compute_change_id("Clause 4.1", "AMD-1", "FINANCIAL_CHANGE", "corr.pdf")
    cid2 = compute_change_id("Clause 4.1", "AMD-1", "FINANCIAL_CHANGE", "corr.pdf")
    assert cid1.startswith("CHG-") and cid1 == cid2


def test_matcher_and_impact_engine_e2e_if_bm25_available():
    pytest.importorskip("rank_bm25")
    from core.impact_engine import analyze_amendments
    from core.matcher import HybridClauseMatcher

    clauses = [
        _clause("Clause 6.2", "Bids shall remain valid for 90 days from the last date of bid submission.", "Bid Validity", page=4),
        _clause("Clause 6.4", "The bank guarantee furnished as bid security shall remain valid for 150 days from the last date of bid submission.", "Bid Security Bank Guarantee", page=4),
        _clause("Clause 7.1", "Round Trip Efficiency (RTE) at AC terminals shall be at least 85% and Grid-Forming capability is optional.", "Technical Specifications", page=5),
        _clause("Clause 8.1", "Bidder A must submit ISO 9001 quality certificate.", "Quality Certificate A", page=6),
        _clause("Clause 8.2", "Bidder B must submit ISO 9001 quality certificate.", "Quality Certificate B", page=6),
    ]
    checklist = [
        ChecklistItem(item_id="CHK-1", title="Bid Letter", description="Bid validity 90 days", linked_clause_ids=["Clause 6.2"], status="VERIFIED"),
        ChecklistItem(item_id="CHK-2", title="Bank Guarantee", description="BG validity 150 days", linked_clause_ids=["Clause 6.4"], status="VERIFIED"),
        ChecklistItem(item_id="CHK-3", title="Inverter Specs", description="RTE & GFM", linked_clause_ids=["Clause 7.1"], status="VERIFIED"),
    ]

    matcher = HybridClauseMatcher(clauses, use_dense_model=False)

    # 1. Subject guardrail: bid validity amendment NEVER matches bank guarantee clause 6.4
    res_val = matcher.match(_amd("AMD-1", "The bid validity period is increased from 90 days to 120 days."))
    assert res_val.best_clause is not None and res_val.best_clause.clause_id == "Clause 6.2"

    # 2. Moved / renamed clause number still resolves semantically to Clause 7.1
    res_moved = matcher.match(
        _amd("AMD-2", "In Clause 9.9, Round Trip Efficiency (RTE) at AC terminals is revised from 85% to 87%.", hint="Clause 9.9")
    )
    assert res_moved.best_clause is not None and res_moved.best_clause.clause_id == "Clause 7.1"
    assert res_moved.moved_or_renamed is True
    assert res_moved.match_method == "stage2_moved_renamed"

    # 3. Ambiguous tie across near-identical clauses triggers is_tie
    res_tie = matcher.match(_amd("AMD-3", "ISO 9001 quality certificate submission rule updated."))
    assert res_tie.is_tie is True

    # 4. Missing original clause produces match_method="none"
    res_miss = matcher.match(_amd("AMD-4", "Helicopter landing pad dimensions at offshore depot."))
    assert res_miss.best_clause is None and res_miss.match_method == "none"

    # 5. Full analyze_amendments without external LLM calls
    with patch("core.impact_engine._call_llm_structured", return_value=(None, "heuristic")):
        impacts = analyze_amendments(
            clauses=clauses,
            amendments=[
                _amd("AMD-1", "The bid validity period is increased from 90 days to 120 days."),
                _amd("AMD-4", "New clause: Helicopter landing pad dimensions must follow DGCA norms."),
            ],
            checklist=checklist,
            use_dense_model=False,
        )

    assert len(impacts) == 2
    assert impacts[0].original_clause_ref.clause_id == "Clause 6.2"
    assert impacts[0].change_category == "FINANCIAL_CHANGE"
    assert impacts[0].evidence_verified is True
    assert impacts[0].confidence_breakdown is not None
    assert impacts[0].original_diff_segments and impacts[0].amendment_diff_segments

    assert impacts[1].change_category == "ADDED"
    assert impacts[1].needs_human_review is True
    assert impacts[1].confidence_score <= 0.62
