"""
Unit tests for Phase 3: AI-Powered Bid Risk Intelligence Engine & SQLite persistence.

Covers:
- All 7 risk categories (ELIGIBILITY, FINANCIAL, TECHNICAL, DEADLINE, DOCUMENTATION,
  CONTRACTUAL, OPERATIONAL)
- All 4 risk levels (CRITICAL, HIGH, MEDIUM, LOW)
- Prompt example: Minimum experience 2 projects -> 3 projects
- Large financial jump, deadline proximity (shortened imminent vs. extended vs. bid opening)
- Unchanged clause -> LOW risk
- Ambiguous & missing evidence safety (never treats missing evidence as compliance)
- Explainable factor breakdown & overall peak-weighted 0-100 risk score
- Legal/eligibility advisory disclaimer present on every assessment and summary
- SQLite persistence round-trip (save_risk_assessments, get_risk_assessments, category/level
  SQL filtering, foreign key cascade on tender delete, atomic checklist updates)
"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import (
    AffectedChecklistAction,
    AmendmentImpact,
    AmendmentRef,
    ChangeCategory,
    ChangeDirection,
    ChecklistItem,
    ClauseRef,
    TenderClause,
)
from core.risk_engine import assess_change_risk, build_bid_risk_summary, score_to_level
from core.store import (
    _connect,
    apply_impacts_to_checklist,
    get_risk_assessments,
    init_db,
    save_amendment_report,
    save_checklist,
    save_risk_assessments,
    save_tender,
)


def _impact(
    *,
    change_id: str = "CHG-TEST01",
    clause_id: str = "Clause 1.1",
    amd_id: str = "AMD-1",
    category: ChangeCategory = "MODIFIED",
    direction: ChangeDirection = "UNKNOWN",
    param: str | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
    old_num: float | None = None,
    new_num: float | None = None,
    old_date: str | None = None,
    new_date: str | None = None,
    date_kind: str | None = None,
    fy_old: list[str] | None = None,
    fy_new: list[str] | None = None,
    new_req: str = "",
    delta: str = "",
    confidence: float = 0.90,
    evidence_verified: bool = True,
    needs_review: bool = False,
    review_reason: str | None = None,
    is_unchanged: bool = False,
    checklist_ids: list[str] | None = None,
) -> AmendmentImpact:
    legacy_map = {
        "ADDED": "ADDED",
        "DELETED": "DELETED",
        "CLARIFIED": "CLARIFIED",
        "UNCHANGED": "CLARIFIED",
    }
    return AmendmentImpact(
        change_id=change_id,
        change_type=legacy_map.get(category, "MODIFIED"),  # type: ignore[arg-type]
        change_category=category,
        change_direction=direction,
        changed_parameter=param,
        old_value=old_value,
        new_value=new_value,
        old_numerical_value=old_num,
        new_numerical_value=new_num,
        old_date=old_date,
        new_date=new_date,
        date_kind=date_kind,
        financial_years_old=fy_old or [],
        financial_years_new=fy_new or [],
        new_requirement=new_req,
        delta_summary=delta,
        original_clause_ref=ClauseRef(clause_id=clause_id, page_number=1 if clause_id != "UNMATCHED / NEW" else 0, excerpt=old_value or ""),
        amendment_ref=AmendmentRef(amendment_id=amd_id, page_number=1, excerpt=new_req or delta),
        affected_checklist_items=[
            AffectedChecklistAction(item_id=cid, action_required="Review change.")
            for cid in (checklist_ids or [])
        ],
        confidence_score=confidence,
        evidence_verified=evidence_verified,
        needs_human_review=needs_review,
        review_reason=review_reason,
        is_unchanged=is_unchanged,
    )


def test_experience_requirement_example_matches_spec():
    imp = _impact(
        change_id="CHG-EXP01",
        clause_id="Clause 3.2",
        category="ELIGIBILITY_CHANGE",
        direction="INCREASED",
        param="Minimum Experience Requirement",
        old_value="2 projects",
        new_value="3 projects",
        old_num=2.0,
        new_num=3.0,
        new_req="Minimum experience requirement is increased from 2 projects to 3 projects.",
        delta="Changed from '2 projects' to '3 projects'.",
        confidence=0.92,
        evidence_verified=True,
    )
    risk = assess_change_risk(imp)

    assert risk.risk_category == "ELIGIBILITY_RISK"
    assert risk.risk_level == "HIGH"
    assert "increased" in risk.reason.lower()
    assert "ineligible" in risk.potential_impact.lower()
    assert "reassess bidder eligibility" in risk.recommended_action.lower()
    assert risk.needs_human_review is True
    assert "final eligibility" in risk.disclaimer.lower()
    assert risk.factor_breakdown.eligibility_impact_score >= 76.0
    assert "Score " in risk.scoring_explanation


def test_all_seven_risk_categories_classified():
    cases = [
        (_impact(clause_id="C1", category="ELIGIBILITY_CHANGE", direction="INCREASED", param="Minimum Turnover"), "ELIGIBILITY_RISK"),
        (_impact(clause_id="C2", category="FINANCIAL_CHANGE", direction="INCREASED", param="EMD Amount", old_num=5, new_num=8), "FINANCIAL_RISK"),
        (_impact(clause_id="C3", category="TECHNICAL_CHANGE", direction="STRICTER", param="GFM Capability", new_req="GFM is mandatory."), "TECHNICAL_RISK"),
        (_impact(clause_id="C4", category="DEADLINE_CHANGE", direction="SHORTENED", param="Bid Submission Deadline", new_date="28 Dec 2026", date_kind="submission_closing"), "DEADLINE_RISK"),
        (_impact(clause_id="C5", category="MODIFIED", direction="REPLACED", param="Annexure Format", new_req="Revised Annexure C declaration format applies."), "DOCUMENTATION_RISK"),
        (_impact(clause_id="C6", category="MODIFIED", direction="STRICTER", param="Arbitration & Liability", new_req="Indemnity and termination liability revised."), "CONTRACTUAL_RISK"),
        (_impact(clause_id="C7", category="MODIFIED", direction="STRICTER", param="O&M Support SLA", new_req="Site maintenance response time uptime SLA tightened."), "OPERATIONAL_RISK"),
    ]
    for imp, expected_cat in cases:
        res = assess_change_risk(imp)
        assert res.risk_category == expected_cat, f"Expected {expected_cat} for {imp.changed_parameter}, got {res.risk_category}"


def test_all_four_risk_levels_and_thresholds():
    assert score_to_level(90) == "CRITICAL"
    assert score_to_level(75) == "CRITICAL"
    assert score_to_level(74) == "HIGH"
    assert score_to_level(50) == "HIGH"
    assert score_to_level(49) == "MEDIUM"
    assert score_to_level(25) == "MEDIUM"
    assert score_to_level(24) == "LOW"
    assert score_to_level(0) == "LOW"

    ref = datetime(2026, 12, 23, tzinfo=timezone.utc)

    # CRITICAL: Shortened imminent submission deadline
    crit = assess_change_risk(
        _impact(
            category="DEADLINE_CHANGE",
            direction="SHORTENED",
            param="Bid Submission Deadline",
            old_date="15 Jan 2027",
            new_date="26 Dec 2026",
            date_kind="submission_closing",
            new_req="Submission deadline shortened and mandatory cutoff applies.",
        ),
        reference_date=ref,
    )
    assert crit.risk_level == "CRITICAL"
    assert crit.risk_score >= 75
    assert crit.needs_human_review is True

    # HIGH: Financial jump +60% (5 -> 8 crore)
    high = assess_change_risk(
        _impact(
            category="FINANCIAL_CHANGE",
            direction="INCREASED",
            param="EMD Amount",
            old_num=5.0,
            new_num=8.0,
            new_req="EMD must be INR 8 Crore.",
        ),
        reference_date=ref,
    )
    assert high.risk_level in ("HIGH", "CRITICAL")
    assert high.factor_breakdown.financial_impact_score >= 90.0

    # MEDIUM: Informational bid opening date change
    med = assess_change_risk(
        _impact(
            category="DEADLINE_CHANGE",
            direction="EXTENDED",
            param="Bid Opening Date",
            old_date="11 Jan 2027",
            new_date="18 Jan 2027",
            date_kind="bid_opening",
            new_req="Bids will be opened on 18 Jan 2027 (informational).",
        ),
        reference_date=ref,
    )
    assert med.risk_level in ("MEDIUM", "LOW")
    assert med.risk_score <= 46

    # LOW: Unchanged clause
    low = assess_change_risk(
        _impact(category="UNCHANGED", direction="UNCHANGED", is_unchanged=True, param="GST Copy"),
        reference_date=ref,
    )
    assert low.risk_level == "LOW"
    assert low.risk_score <= 10


def test_missing_evidence_and_ambiguity_never_treated_as_compliance():
    imp_unverified = _impact(
        change_id="CHG-MISS",
        clause_id="UNMATCHED / NEW",
        category="ADDED",
        direction="ADDED",
        param="Revised Annexure",
        new_req="Revised annexure format applies; details to be intimated later.",
        confidence=0.45,
        evidence_verified=False,
        needs_review=True,
        review_reason="Ambiguous wording and missing original clause.",
    )
    risk = assess_change_risk(imp_unverified)
    assert risk.needs_human_review is True
    assert risk.factor_breakdown.uncertainty_penalty >= 15.0
    assert "do not assume compliance" in risk.potential_impact.lower()
    assert "missing or unverified evidence" in risk.disclaimer.lower()


def test_fy_window_shift_triggers_eligibility_risk():
    imp = _impact(
        category="ELIGIBILITY_CHANGE",
        direction="SHIFTED",
        param="Minimum Annual Turnover",
        fy_old=["FY 2015-16", "FY 2016-17", "FY 2017-18"],
        fy_new=["FY 2016-17", "FY 2017-18", "FY 2018-19"],
        new_req="Same INR 10 crore; years shifted to FY 16-17, 17-18, 18-19.",
    )
    risk = assess_change_risk(imp)
    assert risk.risk_category == "ELIGIBILITY_RISK"
    assert risk.risk_level in ("HIGH", "CRITICAL")
    assert risk.needs_human_review is True
    assert "FY 2018-19" in risk.reason


def test_overall_bid_risk_summary_peak_weighted_formula():
    impacts = [
        _impact(
            change_id="CHG-CRIT",
            category="DEADLINE_CHANGE",
            direction="SHORTENED",
            param="Submission Deadline",
            old_date="20 Jan 2027",
            new_date="25 Dec 2026",
            date_kind="submission_closing",
            new_req="Mandatory closing date shortened.",
        ),
        _impact(change_id="CHG-LOW1", category="UNCHANGED", direction="UNCHANGED", is_unchanged=True),
        _impact(change_id="CHG-LOW2", category="UNCHANGED", direction="UNCHANGED", is_unchanged=True),
    ]
    summary = build_bid_risk_summary(impacts, reference_date=datetime(2026, 12, 23, tzinfo=timezone.utc))

    assert summary.total_changes == 3
    assert summary.critical_high_count >= 1
    assert summary.pending_human_reviews >= 1
    # Peak weighting prevents 1 CRITICAL item from dropping to LOW when paired with unchanged items
    assert summary.overall_score >= 45
    assert "peak_change_risk" in summary.scoring_explanation
    assert summary.score_formula_breakdown["peak_score"] >= 75.0
    assert summary.recommended_actions
    assert "legal opinion" in summary.disclaimer.lower() or "final legal" in summary.disclaimer.lower()

    empty_summary = build_bid_risk_summary([])
    assert empty_summary.overall_score == 0
    assert empty_summary.overall_level == "LOW"


def test_sqlite_risk_persistence_filtering_and_cascade():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "risk_test.db"
        init_db(db_path)

        clauses = [TenderClause(clause_id="Clause 3.2", title="Experience", text="Minimum 2 projects.", page_number=2)]
        checklist = [
            ChecklistItem(
                item_id="CHK-001",
                title="Experience Proof",
                description="2 projects",
                linked_clause_ids=["Clause 3.2"],
                status="VERIFIED",
            )
        ]
        save_tender("t-1", "tender.pdf", clauses, db_path=db_path)
        save_checklist("t-1", checklist, db_path=db_path)

        impacts = [
            _impact(
                change_id="CHG-E1",
                clause_id="Clause 3.2",
                category="ELIGIBILITY_CHANGE",
                direction="INCREASED",
                param="Minimum Experience Requirement",
                old_value="2 projects",
                new_value="3 projects",
                old_num=2.0,
                new_num=3.0,
                checklist_ids=["CHK-001"],
            ),
            _impact(
                change_id="CHG-F1",
                clause_id="Clause 4.1",
                category="FINANCIAL_CHANGE",
                direction="INCREASED",
                param="EMD Amount",
                old_num=5.0,
                new_num=8.0,
            ),
        ]
        summary = build_bid_risk_summary(impacts)
        save_amendment_report("rep-1", "t-1", "corr.pdf", impacts, db_path=db_path)
        save_risk_assessments("rep-1", "t-1", summary, db_path=db_path)

        # Atomic checklist update verified
        updated_chk = apply_impacts_to_checklist("t-1", impacts, db_path=db_path)
        assert updated_chk[0].status == "NEEDS_REREVIEW"
        assert len(updated_chk[0].audit_trail) == 1

        # Retrieve all + filtered SQL queries
        all_rows = get_risk_assessments("t-1", db_path=db_path)
        assert len(all_rows) == 2

        elig_rows = get_risk_assessments("t-1", risk_category="ELIGIBILITY_RISK", db_path=db_path)
        assert len(elig_rows) == 1
        assert elig_rows[0].change_id == "CHG-E1"

        high_rows = get_risk_assessments("t-1", risk_level="HIGH", db_path=db_path)
        assert all(r.risk_level == "HIGH" for r in high_rows)

        # Foreign-key ON DELETE CASCADE cleans up risk assessments when tender is deleted
        with _connect(db_path) as conn:
            conn.execute("DELETE FROM tenders WHERE tender_id = ?", ("t-1",))
            conn.commit()
        assert get_risk_assessments("t-1", db_path=db_path) == []
