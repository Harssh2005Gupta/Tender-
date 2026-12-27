"""
Unit tests for Phase 6: Evidence-Grounded Compliance and Reporting System.

Covers:
- Complete 8-field source references on EvidenceGrounding
- Newly generated checklist items ALWAYS start as PENDING & AI_GENERATED
- All 5 compliance checklist statuses: PENDING, IN_REVIEW, VERIFIED, REJECTED, NEEDS_CLARIFICATION
- Human-reviewer requirement (anonymous verification rejected)
- Audit history tracking both checklist and risk assessment changes with provenance & timestamps
- Non-destructive SQLite migration v4 (audit_events table)
- Real downloadable PDF report generation with PyMuPDF Story (valid %PDF-, extracted text checks)
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pymupdf
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.clause_graph import build_dependency_graph
from core.clause_parser import generate_initial_checklist
from core.models import (
    AmendmentImpact,
    AmendmentItem,
    AmendmentRef,
    ClauseRef,
    TenderClause,
)
from core.report_generator import generate_compliance_pdf_bytes
from core.risk_engine import assess_change_risk, build_bid_risk_summary
from core.store import (
    append_audit_event,
    ensure_original_version_record,
    get_audit_events,
    get_checklist,
    get_schema_migrations,
    init_db,
    save_amendment_report,
    save_checklist,
    save_risk_assessments,
    save_tender,
    update_checklist_item_review,
    update_risk_assessment_review,
)
from core.verifier import build_evidence_grounding
from core.version_engine import build_version_history_response


def test_evidence_grounding_populates_all_eight_source_reference_fields():
    clause = TenderClause(
        clause_id="Clause 6.2",
        clause_number="6.2",
        document_name="rfp_2026.pdf",
        title="Bid Validity",
        text="Bids shall remain valid for 90 days from the last date of submission.",
        page_number=4,
        original_text="Bids shall remain valid for 90 days from the last date of submission.",
    )
    amd = AmendmentItem(
        amendment_id="AMD-1",
        document_name="corrigendum_1.pdf",
        referenced_clause_hint="Clause 6.2",
        raw_text="Clause 6.2: The bid validity period is extended from 90 days to 120 days.",
        page_number=2,
    )
    ev = build_evidence_grounding(
        matched_clause=clause,
        amendment=amd,
        original_excerpt="valid for 90 days",
        amendment_excerpt="extended from 90 days to 120 days",
        quoted_old_value="90 days",
        quoted_new_value="120 days",
    )
    assert ev.original_document_name == "rfp_2026.pdf"
    assert ev.original_page_number == 4
    assert ev.original_clause_number == "6.2"
    assert ev.original_excerpt == "valid for 90 days"
    assert ev.amendment_document_name == "corrigendum_1.pdf"
    assert ev.amendment_page_number == 2
    assert ev.amendment_clause_number == "Clause 6.2"
    assert ev.amendment_excerpt == "extended from 90 days to 120 days"
    assert ev.original_quote_verified is True
    assert ev.amendment_quote_verified is True


def test_new_checklist_items_always_start_pending_and_ai_generated():
    clauses = [
        TenderClause(clause_id="Clause 4.1", title="EMD", text="Furnish EMD of INR 5 Crore.", page_number=2),
        TenderClause(clause_id="Clause 6.2", title="Bid Validity", text="Valid for 90 days.", page_number=4),
    ]
    checklist = generate_initial_checklist(clauses)
    assert len(checklist) == 2
    assert all(item.status == "PENDING" for item in checklist)
    assert all(item.verification_source == "AI_GENERATED" for item in checklist)
    assert all(item.reviewer_name is None for item in checklist)


def test_checklist_transitions_risk_review_and_audit_history():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "phase6.db"
        init_db(db_path)

        migs = get_schema_migrations(db_path)
        assert any(m["version"] == 4 for m in migs)

        clauses = [
            TenderClause(
                clause_id="Clause 3.2",
                clause_number="3.2",
                document_name="tender.pdf",
                title="Experience",
                text="Minimum experience requirement: 2 projects.",
                page_number=3,
                original_text="Minimum experience requirement: 2 projects.",
            )
        ]
        save_tender("t-6", "tender.pdf", clauses, db_path=db_path)
        checklist = generate_initial_checklist(clauses)
        save_checklist("t-6", checklist, db_path=db_path)
        item_id = checklist[0].item_id

        # Anonymous reviewer MUST be rejected
        with pytest.raises(ValueError, match="named human reviewer"):
            update_checklist_item_review(
                tender_id="t-6",
                item_id=item_id,
                new_status="VERIFIED",
                reviewer_name="   ",
                db_path=db_path,
            )

        # Full human lifecycle: PENDING -> IN_REVIEW -> NEEDS_CLARIFICATION -> REJECTED -> VERIFIED
        for next_status, note in [
            ("IN_REVIEW", "Checking project completion certificates."),
            ("NEEDS_CLARIFICATION", "Need clarification on FY cut-off."),
            ("REJECTED", "Certificate missing authorized signature."),
            ("VERIFIED", "Verified signed certificate for 3 completed projects."),
        ]:
            updated = update_checklist_item_review(
                tender_id="t-6",
                item_id=item_id,
                new_status=next_status,  # type: ignore[arg-type]
                reviewer_name="Harsh Gupta",
                reviewer_note=note,
                db_path=db_path,
            )
            assert updated.status == next_status
            assert updated.reviewer_name == "Harsh Gupta"
            assert updated.reviewer_note == note
            assert updated.verification_source == "HUMAN_VERIFIED"
            assert updated.last_reviewed_at is not None

        persisted = get_checklist("t-6", db_path=db_path)
        assert persisted[0].status == "VERIFIED"
        assert len(persisted[0].audit_trail) == 4

        # Risk assessment human review override & audit event
        imp = AmendmentImpact(
            change_id="CHG-EXP",
            change_type="MODIFIED",
            change_category="ELIGIBILITY_CHANGE",
            change_direction="INCREASED",
            changed_parameter="Minimum Experience",
            old_value="2 projects",
            new_value="3 projects",
            old_numerical_value=2.0,
            new_numerical_value=3.0,
            delta_summary="Changed from '2 projects' to '3 projects'.",
            original_clause_ref=ClauseRef(clause_id="Clause 3.2", page_number=3, excerpt="2 projects"),
            amendment_ref=AmendmentRef(amendment_id="AMD-1", page_number=1, excerpt="3 projects"),
            confidence_score=0.92,
            evidence_verified=True,
            needs_human_review=True,
        )
        imp.risk_assessment = assess_change_risk(imp)
        summary = build_bid_risk_summary([imp])
        save_amendment_report("rep-6", "t-6", "corr_1.pdf", [imp], db_path=db_path)
        save_risk_assessments("rep-6", "t-6", summary, db_path=db_path)
        append_audit_event(
            tender_id="t-6",
            entity_type="amendment_report",
            entity_id="rep-6",
            action="REPORT_ANALYZED",
            new_value="1 change",
            actor="AI_PIPELINE",
            verification_source="AI_GENERATED",
            db_path=db_path,
        )

        overridden = update_risk_assessment_review(
            tender_id="t-6",
            change_id="CHG-EXP",
            reviewer_name="Bid Lead",
            risk_level="MEDIUM",
            risk_score=45,
            needs_human_review=False,
            reviewer_note="We hold 4 qualifying completed projects.",
            db_path=db_path,
        )
        assert overridden.risk_level == "MEDIUM"
        assert overridden.risk_score == 45
        assert overridden.needs_human_review is False

        events = get_audit_events("t-6", db_path=db_path)
        assert len(events) >= 6
        assert any(e.entity_type == "checklist_item" and e.verification_source == "HUMAN_VERIFIED" for e in events)
        assert any(e.entity_type == "risk_assessment" and e.actor == "Bid Lead" for e in events)
        assert any(e.entity_type == "amendment_report" and e.verification_source == "AI_GENERATED" for e in events)


def test_pdf_compliance_report_generation_real_content():
    clause = TenderClause(
        clause_id="Clause 3.2",
        clause_number="3.2",
        document_name="gsidc_tender.pdf",
        title="Minimum Experience",
        text="Minimum experience requirement: 2 projects.",
        page_number=3,
        original_text="Minimum experience requirement: 2 projects.",
    )
    amd = AmendmentItem(
        amendment_id="AMD-1",
        document_name="corrigendum_1.pdf",
        referenced_clause_hint="Clause 3.2",
        raw_text="Minimum experience requirement is increased from 2 projects to 3 projects.",
        page_number=1,
    )
    ev = build_evidence_grounding(clause, amd, "2 projects", "2 projects to 3 projects", "2 projects", "3 projects")
    imp = AmendmentImpact(
        change_id="CHG-PDF01",
        change_type="MODIFIED",
        change_category="ELIGIBILITY_CHANGE",
        change_direction="INCREASED",
        changed_parameter="Minimum Experience",
        old_value="2 projects",
        new_value="3 projects",
        old_numerical_value=2.0,
        new_numerical_value=3.0,
        delta_summary="Changed from '2 projects' to '3 projects'.",
        original_clause_ref=ClauseRef(clause_id="Clause 3.2", page_number=3, excerpt=clause.text),
        amendment_ref=AmendmentRef(amendment_id="AMD-1", page_number=1, excerpt=amd.raw_text),
        confidence_score=0.92,
        evidence_verified=True,
        evidence_details=ev,
        needs_human_review=True,
        review_reason="Eligibility change requires human review.",
    )
    imp.risk_assessment = assess_change_risk(imp)
    summary = build_bid_risk_summary([imp])
    checklist = generate_initial_checklist([clause])
    checklist[0].status = "VERIFIED"
    checklist[0].verification_source = "HUMAN_VERIFIED"
    checklist[0].reviewer_name = "Harsh Gupta"
    checklist[0].reviewer_note = "Confirmed 3 completed projects."
    checklist[0].last_reviewed_at = "2026-12-23T10:30:00+00:00"

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "pdf_meta.db"
        init_db(db_path)
        save_tender("t-pdf", "gsidc_tender.pdf", [clause], db_path=db_path)
        v0 = ensure_original_version_record("t-pdf", "gsidc_tender.pdf", db_path=db_path)
        hist = build_version_history_response(
            tender_id="t-pdf",
            filename="gsidc_tender.pdf",
            original_clauses=[clause],
            versions=[v0],
            clause_entries=[],
        )
        evt = append_audit_event(
            tender_id="t-pdf",
            entity_type="checklist_item",
            entity_id=checklist[0].item_id,
            action="STATUS_UPDATED",
            previous_value="PENDING",
            new_value="VERIFIED",
            actor="Harsh Gupta",
            verification_source="HUMAN_VERIFIED",
            note="Confirmed 3 completed projects.",
            db_path=db_path,
        )
        graph = build_dependency_graph([clause], [imp], tender_id="t-pdf")

        pdf_bytes = generate_compliance_pdf_bytes(
            tender_id="t-pdf",
            filename="gsidc_tender.pdf",
            total_clauses=1,
            impacts=[imp],
            checklist=checklist,
            risk_summary=summary,
            version_history=hist,
            dependency_graph=graph,
            audit_events=[evt],
        )

    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1500

    import unicodedata

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        assert doc.page_count >= 1
        extracted = unicodedata.normalize("NFKC", "\n".join(pg.get_text("text") for pg in doc))

    # Confirm all required sections & provenance labels are present in real PDF text
    for expected in (
        "Tender Overview",
        "Executive Summary",
        "Amendment & Version History",
        "Detected Changes",
        "Risk Assessment",
        "Eligibility Impact",
        "Financial Impact",
        "Technical Impact",
        "Compliance Action Checklist",
        "Human Review Requirements",
        "Source Evidence & Page References",
        "Audit History",
        "gsidc_tender.pdf",
        "corrigendum_1.pdf",
        "AI-GENERATED",
        "HUMAN-VERIFIED",
        "Harsh Gupta",
        "Confirmed 3 completed projects.",
    ):
        assert expected in extracted, f"Missing '{expected}' in generated PDF text"
