"""
Unit tests for Phase 5: Cross-Clause Dependency Intelligence (NetworkX Graph).

Covers:
- Entity, requirement, and condition extraction
- All 6 relationship types: REFERENCES, DEPENDS_ON, SUPPORTS, CONTRADICTS, QUALIFIES,
  REQUIRES_DOCUMENTATION_FOR
- Anti-hallucination guarantee: unrelated clauses sharing generic tender words create NO edges
- Direct vs. indirect impact propagation (including hop distance & human-review flags)
- Unchanged amendments do NOT propagate spurious indirect impacts
- SQLite persistence round-trip & schema migration v3
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.clause_graph import (
    build_dependency_graph,
    extract_clause_entities,
    extract_clause_relationships,
)
from core.models import AmendmentImpact, AmendmentRef, ClauseRef, TenderClause
from core.store import (
    get_dependency_graph,
    get_schema_migrations,
    init_db,
    save_dependency_graph,
    save_tender,
)


def _c(
    cid: str,
    title: str,
    text: str,
    page: int = 1,
    parent: str | None = None,
) -> TenderClause:
    return TenderClause(
        clause_id=cid,
        title=title,
        text=text,
        page_number=page,
        parent_clause_id=parent,
        original_text=text,
    )


def _imp(clause_id: str, amd_id: str, delta: str, unchanged: bool = False) -> AmendmentImpact:
    return AmendmentImpact(
        change_id=f"CHG-{amd_id}",
        change_type="MODIFIED",
        change_category="DEADLINE_CHANGE",
        original_clause_ref=ClauseRef(clause_id=clause_id, page_number=2, excerpt=delta),
        amendment_ref=AmendmentRef(amendment_id=amd_id, page_number=1, excerpt=delta),
        delta_summary=delta,
        confidence_score=0.92,
        evidence_verified=True,
        needs_human_review=False,
        is_unchanged=unchanged,
    )


def test_entity_requirement_and_condition_extraction():
    clause = _c(
        "Clause 4.1",
        "Earnest Money Deposit (EMD)",
        "Bidders shall furnish an EMD of INR 5 Crore via bank guarantee valid for 90 days beyond the bid submission deadline, provided that MSME bidders are exempted.",
        page=3,
    )
    ent = extract_clause_entities(clause)
    assert "emd" in ent.entities
    assert "bank_guarantee" in ent.entities
    assert "bid_submission_deadline" in ent.entities
    assert "msme_exemption" in ent.entities
    assert ent.requirements
    assert ent.conditions
    assert "INR 5 Crore" in ent.amounts
    assert "90 days" in ent.durations


def test_all_six_relationship_types_detected():
    clauses = [
        _c("Clause 7.4", "Bid Submission Deadline", "Completed bids must be uploaded on or before 20 May 2026.", page=2),
        _c("Clause 4.2", "Bid Security", "General rules governing bid security.", page=3),
        _c(
            "Clause 4.2(a)",
            "EMD Bank Guarantee",
            "Bidders shall submit an EMD bank guarantee valid for 90 days beyond the bid submission deadline as per Clause 7.4.",
            page=3,
            parent="Clause 4.2",
        ),
        _c(
            "Clause 3.1",
            "Financial Turnover",
            "Bidder must have minimum average annual turnover of INR 100 Crore.",
            page=4,
        ),
        _c(
            "Annexure B",
            "Turnover Certificate",
            "CA-certified audited financial statements proving minimum average annual turnover must be attached.",
            page=8,
        ),
        _c(
            "Clause 3.5",
            "MSME Relaxation",
            "Provided that MSME bidders are exempted from minimum average annual turnover requirement subject to registration proof.",
            page=5,
        ),
        _c(
            "Clause 6.2",
            "Bid Validity",
            "Bids shall remain valid for 90 days from submission deadline.",
            page=6,
        ),
        _c(
            "Clause 12.2",
            "Commercial Offer Validity",
            "Bid validity shall remain open for 120 days from submission deadline.",
            page=7,
        ),
    ]

    edges = extract_clause_relationships(clauses)
    rel_types = {e.relationship_type for e in edges}

    assert "REFERENCES" in rel_types
    assert "DEPENDS_ON" in rel_types
    assert "SUPPORTS" in rel_types
    assert "REQUIRES_DOCUMENTATION_FOR" in rel_types
    assert "QUALIFIES" in rel_types
    assert "CONTRADICTS" in rel_types

    # Contradictions must always require human review
    contra = [e for e in edges if e.relationship_type == "CONTRADICTS"]
    assert all(e.needs_human_review is True for e in contra)
    assert all(e.evidence_excerpt for e in edges)


def test_no_false_edges_from_generic_word_overlap():
    unrelated = [
        _c("Clause 1.1", "Office Address", "The bidder shall note that all correspondence for this tender shall be addressed to the Jaipur office.", page=1),
        _c("Clause 9.9", "Parking Policy", "The bidder shall ensure all tender vehicles follow site parking rules as required.", page=9),
    ]
    edges = extract_clause_relationships(unrelated)
    assert edges == []


def test_direct_and_indirect_impact_propagation():
    clauses = [
        _c("Clause 7.4", "Bid Submission Deadline", "Bids must be uploaded on or before 20 May 2026.", page=2),
        _c("Clause 4.1", "EMD Bank Guarantee", "EMD bank guarantee shall remain valid for 90 days beyond the bid submission deadline.", page=3),
        _c("Clause 9.1", "GST Registration", "Bidder shall enclose a copy of valid GST registration certificate.", page=6),
    ]
    graph = build_dependency_graph(
        clauses=clauses,
        impacts=[_imp("Clause 7.4", "AMD-1", "Deadline extended from 20 May 2026 to 15 June 2026.")],
        tender_id="t-graph",
    )

    assert graph.graph_engine.startswith("networkx")
    assert graph.direct_impacts_count == 1
    assert graph.indirect_impacts_count == 1

    by_node = {n.clause_id: n for n in graph.nodes}
    assert by_node["Clause 7.4"].impact_type == "DIRECT"
    assert by_node["Clause 4.1"].impact_type == "INDIRECT"
    assert by_node["Clause 4.1"].hop_distance == 1
    assert by_node["Clause 9.1"].impact_type == "NONE"  # unrelated GST NOT impacted!

    # Unchanged amendment must NOT propagate indirect impacts
    graph_unchanged = build_dependency_graph(
        clauses=clauses,
        impacts=[_imp("Clause 7.4", "AMD-U", "No change.", unchanged=True)],
        tender_id="t-graph",
    )
    assert graph_unchanged.direct_impacts_count == 0
    assert graph_unchanged.indirect_impacts_count == 0


def test_graph_sqlite_persistence_and_migration_v3():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "graph.db"
        init_db(db_path)

        migs = get_schema_migrations(db_path)
        assert any(m["version"] == 3 for m in migs)

        clauses = [
            _c("Clause 7.4", "Bid Submission Deadline", "Bids due 20 May 2026.", page=2),
            _c("Clause 4.1", "EMD BG", "Valid for 90 days beyond the bid submission deadline.", page=3),
        ]
        save_tender("tg-1", "tender.pdf", clauses, db_path=db_path)
        graph = build_dependency_graph(clauses, impacts=[_imp("Clause 7.4", "AMD-1", "Extended")], tender_id="tg-1")
        save_dependency_graph("tg-1", graph, db_path=db_path)

        loaded = get_dependency_graph("tg-1", db_path=db_path)
        assert loaded is not None
        assert loaded.total_nodes == 2
        assert loaded.indirect_impacts_count == 1
