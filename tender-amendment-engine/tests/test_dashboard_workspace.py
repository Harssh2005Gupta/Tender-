"""
Unit tests for Phase 8: Dashboard & Tender Workspace backend APIs/store.

Covers:
- Empty database returns clean zero-value dashboard summary (no hardcoded numbers)
- list_tenders() accurately aggregates clauses, corrigenda, risk score, pending reviews
- get_platform_dashboard_summary() aggregates portfolio totals, risk distribution, and recent activity
- delete_tender() removes workspace and cascades all dependent SQLite records
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.clause_parser import generate_initial_checklist
from core.models import AmendmentImpact, AmendmentRef, ClauseRef, TenderClause
from core.risk_engine import assess_change_risk, build_bid_risk_summary
from core.store import (
    append_audit_event,
    delete_tender,
    ensure_original_version_record,
    get_audit_events,
    get_platform_dashboard_summary,
    get_risk_assessments,
    init_db,
    list_tenders,
    save_amendment_report,
    save_checklist,
    save_risk_assessments,
    save_tender,
)


def test_empty_dashboard_returns_zero_metrics():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "empty.db"
        init_db(db_path)
        summary = get_platform_dashboard_summary(db_path=db_path)
        assert summary["total_tenders"] == 0
        assert summary["amendments_analyzed"] == 0
        assert summary["detected_changes"] == 0
        assert summary["high_risk_changes"] == 0
        assert summary["pending_reviews"] == 0
        assert summary["tenders"] == []
        assert summary["recent_activity"] == []


def test_dashboard_workspace_aggregation_and_cascade_delete():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "ws.db"
        init_db(db_path)

        clauses = [
            TenderClause(clause_id="Clause 3.2", title="Experience", text="Minimum 2 projects required.", page_number=2),
            TenderClause(clause_id="Clause 4.1", title="EMD", text="EMD of INR 5 Crore.", page_number=3),
        ]
        save_tender("ws-1", "goa_rfp.pdf", clauses, db_path=db_path)
        ensure_original_version_record("ws-1", "goa_rfp.pdf", db_path=db_path)
        save_checklist("ws-1", generate_initial_checklist(clauses), db_path=db_path)

        imp = AmendmentImpact(
            change_id="CHG-W1",
            change_type="MODIFIED",
            change_category="ELIGIBILITY_CHANGE",
            change_direction="INCREASED",
            changed_parameter="Minimum Experience",
            old_value="2 projects",
            new_value="3 projects",
            old_numerical_value=2.0,
            new_numerical_value=3.0,
            delta_summary="Changed from '2 projects' to '3 projects'.",
            original_clause_ref=ClauseRef(clause_id="Clause 3.2", page_number=2, excerpt="2 projects"),
            amendment_ref=AmendmentRef(amendment_id="AMD-1", page_number=1, excerpt="3 projects"),
            confidence_score=0.92,
            evidence_verified=True,
            needs_human_review=True,
        )
        imp.risk_assessment = assess_change_risk(imp)
        rs = build_bid_risk_summary([imp])
        save_amendment_report("rep-w1", "ws-1", "corr_1.pdf", [imp], db_path=db_path)
        save_risk_assessments("rep-w1", "ws-1", rs, db_path=db_path)
        append_audit_event(
            tender_id="ws-1",
            entity_type="amendment_report",
            entity_id="rep-w1",
            action="REPORT_ANALYZED",
            new_value="1 change",
            actor="AI_PIPELINE",
            verification_source="AI_GENERATED",
            db_path=db_path,
        )

        listed = list_tenders(db_path=db_path)
        assert len(listed) == 1
        assert listed[0]["tender_id"] == "ws-1"
        assert listed[0]["clause_count"] == 2
        assert listed[0]["high_risk_count"] == 1
        assert listed[0]["pending_reviews_count"] == 2

        summary = get_platform_dashboard_summary(db_path=db_path)
        assert summary["total_tenders"] == 1
        assert summary["amendments_analyzed"] == 1
        assert summary["detected_changes"] == 1
        assert summary["high_risk_changes"] == 1
        assert summary["pending_reviews"] == 2
        assert summary["risk_distribution"]["HIGH"] == 1
        assert len(summary["recent_activity"]) >= 2

        assert delete_tender("ws-1", db_path=db_path) is True
        assert delete_tender("ws-1", db_path=db_path) is False
        assert list_tenders(db_path=db_path) == []
        assert get_risk_assessments("ws-1", db_path=db_path) == []
        assert get_audit_events("ws-1", db_path=db_path) == []
