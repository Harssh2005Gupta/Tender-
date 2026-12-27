"""
Unit tests for Phase 4: Multi-Amendment and Tender Version Intelligence.

Covers:
- Sequential amendments (90 -> 120 -> 150 days; v1 SUPERSEDED, v2 EFFECTIVE)
- Effective-clause snapshot comparing v2 against v1's effective requirement
- Repeated changes (90 -> 120 -> 120 -> REPEATED)
- Reverted requirements (90 -> 120 -> 90 -> REVERTED)
- Conflicting amendments (out-of-order date without supersession)
- Missing amendment dates (conflict against dated prior, warning emitted)
- Unresolved/ambiguous amendment does NOT silently overwrite prior effective requirement
- Explicit supersession language cleanly supersedes prior version
- Duplicate upload detection via SHA-256
- Non-destructive SQLite migrations preserving pre-existing records
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import (
    AmendmentImpact,
    AmendmentRef,
    ClauseRef,
    TenderClause,
    TenderVersionRecord,
)
from core.store import (
    ensure_original_version_record,
    find_duplicate_version,
    get_clause_versions,
    get_schema_migrations,
    get_tender,
    get_tender_versions,
    init_db,
    replace_clause_versions,
    save_tender,
    save_tender_version,
)
from core.version_engine import (
    build_effective_clauses_snapshot,
    build_version_history_response,
    compute_sha256,
    evaluate_clause_version_lineage,
    extract_amendment_metadata,
)


def _orig_clauses() -> list[TenderClause]:
    return [
        TenderClause(
            clause_id="Clause 6.2",
            title="Bid Validity",
            text="Bids shall remain valid for 90 days from submission deadline.",
            page_number=4,
            original_text="Bids shall remain valid for 90 days from submission deadline.",
        ),
        TenderClause(
            clause_id="Clause 9.1",
            title="GST Registration",
            text="Bidder must hold a valid GST registration.",
            page_number=6,
            original_text="Bidder must hold a valid GST registration.",
        ),
    ]


def _ver(
    num: int,
    *,
    tender_id: str = "t-1",
    amd_date: str | None = None,
    amd_date_iso: str | None = None,
    sha: str = "",
    supersedes: bool = False,
    prev_id: str | None = None,
) -> TenderVersionRecord:
    return TenderVersionRecord(
        version_id=f"{tender_id}:v{num}",
        tender_id=tender_id,
        version_number=num,
        version_label="Original Tender" if num == 0 else f"Corrigendum {num}",
        doc_role="original" if num == 0 else "amendment",
        filename="tender.pdf" if num == 0 else f"corr_{num}.pdf",
        sha256=sha or f"sha-{num}",
        upload_date=f"2026-05-0{num + 1}T10:00:00+00:00",
        amendment_date=amd_date,
        amendment_date_iso=amd_date_iso,
        previous_version_id=prev_id,
        has_supersession_language=supersedes,
    )


def _imp(
    clause_id: str,
    amd_id: str,
    old_val: str | None,
    new_val: str | None,
    new_req: str,
    *,
    conf: float = 0.92,
    verified: bool = True,
    needs_review: bool = False,
    is_unchanged: bool = False,
    change_id: str = "",
) -> AmendmentImpact:
    return AmendmentImpact(
        change_id=change_id or f"CHG-{amd_id}",
        change_type="MODIFIED",
        change_category="FINANCIAL_CHANGE",
        original_clause_ref=ClauseRef(clause_id=clause_id, page_number=4 if clause_id != "UNMATCHED / NEW" else 0, excerpt=old_val or ""),
        amendment_ref=AmendmentRef(amendment_id=amd_id, page_number=1, excerpt=new_req),
        old_value=old_val,
        new_value=new_val,
        old_requirement=old_val or "",
        new_requirement=new_req,
        delta_summary=f"Changed from '{old_val}' to '{new_val}'." if old_val and new_val else new_req,
        confidence_score=conf,
        evidence_verified=verified,
        needs_human_review=needs_review,
        is_unchanged=is_unchanged,
    )


def test_metadata_extraction():
    meta = extract_amendment_metadata(
        "CORRIGENDUM NO. 2\nDate: 15 June 2026\nIssued in supersession of Corrigendum 1 for Clause 6.2."
    )
    assert meta["amendment_date"] == "15 June 2026"
    assert meta["amendment_date_iso"] == "2026-06-15"
    assert meta["has_supersession_language"] is True
    assert meta["supersedes_label"] == "Corrigendum 1"

    meta_undated = extract_amendment_metadata("CORRIGENDUM\nClause 6.2 revised to 120 days.")
    assert meta_undated["amendment_date"] is None
    assert meta_undated["amendment_date_iso"] is None


def test_sequential_amendments_and_effective_snapshot():
    clauses = _orig_clauses()
    v0 = _ver(0)
    v1 = _ver(1, amd_date="05 May 2026", amd_date_iso="2026-05-05", prev_id=v0.version_id)
    v2 = _ver(2, amd_date="20 May 2026", amd_date_iso="2026-05-20", prev_id=v1.version_id)

    # Corrigendum 1: 90 -> 120 days
    entries_1 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v1,
        impacts=[_imp("Clause 6.2", "AMD-1", "90 days", "120 days", "Validity revised from 90 days to 120 days.")],
        original_clauses=clauses,
        prior_versions=[v0],
        prior_clause_entries=[],
    )
    assert entries_1[0].lineage_status == "EFFECTIVE"
    assert entries_1[0].is_current_effective is True

    # Verify effective clause snapshot reflects 120 days for the next amendment
    hist_1 = build_version_history_response(
        tender_id="t-1",
        filename="tender.pdf",
        original_clauses=clauses,
        versions=[v0, v1],
        clause_entries=entries_1,
    )
    snap = build_effective_clauses_snapshot(clauses, hist_1.consolidated_requirements)
    assert "120 days" in snap[0].text
    assert "90 days" not in snap[0].text

    # Corrigendum 2: 120 -> 150 days (compares against prior effective 120 days!)
    entries_2 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "150 days", "Validity extended from 120 days to 150 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=entries_1,
    )
    c62_hist = [e for e in entries_2 if e.clause_id == "Clause 6.2"]
    assert c62_hist[0].lineage_status == "SUPERSEDED"
    assert c62_hist[0].is_current_effective is False
    assert c62_hist[1].lineage_status == "EFFECTIVE"
    assert c62_hist[1].previous_value == "120 days"
    assert c62_hist[1].new_value == "150 days"

    hist_2 = build_version_history_response(
        tender_id="t-1",
        filename="tender.pdf",
        original_clauses=clauses,
        versions=[v0, v1, v2],
        clause_entries=entries_2,
    )
    assert hist_2.superseded_count == 1
    assert hist_2.total_corrigenda == 2
    by_cid = {r.clause_id: r for r in hist_2.consolidated_requirements}
    assert by_cid["Clause 6.2"].effective_value == "150 days"
    assert by_cid["Clause 6.2"].effective_version_label == "Corrigendum 2"
    assert by_cid["Clause 9.1"].status == "UNCHANGED"


def test_repeated_and_reverted_requirements():
    clauses = _orig_clauses()
    v0 = _ver(0)
    v1 = _ver(1, amd_date="05 May 2026", amd_date_iso="2026-05-05", prev_id=v0.version_id)
    v2 = _ver(2, amd_date="10 May 2026", amd_date_iso="2026-05-10", prev_id=v1.version_id)
    v3 = _ver(3, amd_date="15 May 2026", amd_date_iso="2026-05-15", prev_id=v2.version_id)

    e1 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v1,
        impacts=[_imp("Clause 6.2", "AMD-1", "90 days", "120 days", "Validity 120 days.")],
        original_clauses=clauses,
        prior_versions=[v0],
        prior_clause_entries=[],
    )
    # v2 repeats 120 days
    e2 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "120 days", "Validity remains 120 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=e1,
    )
    assert e2[-1].lineage_status == "REPEATED"

    # v3 reverts back to 90 days
    e3 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v3,
        impacts=[_imp("Clause 6.2", "AMD-3", "120 days", "90 days", "Validity reverted back to 90 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1, v2],
        prior_clause_entries=e2,
    )
    assert e3[-1].lineage_status == "REVERTED"
    assert e3[-1].is_current_effective is True


def test_conflicting_out_of_order_dates_and_missing_dates():
    clauses = _orig_clauses()
    v0 = _ver(0)
    v1 = _ver(1, amd_date="20 May 2026", amd_date_iso="2026-05-20", prev_id=v0.version_id)
    v2_earlier = _ver(2, amd_date="10 May 2026", amd_date_iso="2026-05-10", prev_id=v1.version_id)
    v2_undated = _ver(2, amd_date=None, amd_date_iso=None, prev_id=v1.version_id)
    v2_sup = _ver(2, amd_date="10 May 2026", amd_date_iso="2026-05-10", supersedes=True, prev_id=v1.version_id)

    e1 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v1,
        impacts=[_imp("Clause 6.2", "AMD-1", "90 days", "120 days", "Validity 120 days.")],
        original_clauses=clauses,
        prior_versions=[v0],
        prior_clause_entries=[],
    )

    # Earlier date without supersession MUST flag CONFLICT and NOT overwrite v1
    e_conflict = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2_earlier,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "180 days", "Validity 180 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=e1,
    )
    assert e_conflict[-1].lineage_status == "CONFLICT"
    assert e_conflict[-1].is_current_effective is False
    assert e_conflict[-1].needs_human_review is True
    assert e_conflict[0].is_current_effective is True  # prior v1 NOT silently overwritten!

    # Missing amendment date overriding dated v1 MUST flag CONFLICT + warning
    e_missing = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2_undated,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "180 days", "Validity 180 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=e1,
    )
    assert e_missing[-1].lineage_status == "CONFLICT"
    assert e_missing[-1].needs_human_review is True
    hist = build_version_history_response(
        tender_id="t-1",
        filename="tender.pdf",
        original_clauses=clauses,
        versions=[v0, v1, v2_undated],
        clause_entries=e_missing,
    )
    assert any("missing a detectable amendment date" in w for w in hist.warnings)

    # Explicit supersession language cleanly resolves precedence
    e_sup = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2_sup,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "180 days", "In supersession of Corrigendum 1, validity is 180 days.")],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=e1,
    )
    assert e_sup[-1].lineage_status == "EFFECTIVE"
    assert e_sup[0].lineage_status == "SUPERSEDED"


def test_unresolved_amendment_does_not_overwrite_effective():
    clauses = _orig_clauses()
    v0 = _ver(0)
    v1 = _ver(1, amd_date="05 May 2026", amd_date_iso="2026-05-05", prev_id=v0.version_id)
    v2 = _ver(2, amd_date="12 May 2026", amd_date_iso="2026-05-12", prev_id=v1.version_id)

    e1 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v1,
        impacts=[_imp("Clause 6.2", "AMD-1", "90 days", "120 days", "Validity 120 days.")],
        original_clauses=clauses,
        prior_versions=[v0],
        prior_clause_entries=[],
    )
    # Low-confidence / unverified v2 must stay UNRESOLVED and leave v1 active
    e2 = evaluate_clause_version_lineage(
        tender_id="t-1",
        version_record=v2,
        impacts=[_imp("Clause 6.2", "AMD-2", "120 days", "150 days", "Maybe 150 days TBD.", conf=0.45, verified=False, needs_review=True)],
        original_clauses=clauses,
        prior_versions=[v0, v1],
        prior_clause_entries=e1,
    )
    assert e2[-1].lineage_status == "UNRESOLVED"
    assert e2[-1].is_current_effective is False
    assert e2[0].is_current_effective is True


def test_duplicate_upload_and_non_destructive_sqlite_migration():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "legacy.db"

        # Simulate a legacy pre-Phase-4 SQLite database containing an existing tender
        conn = sqlite3.connect(str(db_path))
        conn.executescript(
            """
            CREATE TABLE tenders (
                tender_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                created_at TEXT NOT NULL,
                clauses_json TEXT NOT NULL
            );
            CREATE TABLE checklists (
                tender_id TEXT PRIMARY KEY,
                updated_at TEXT NOT NULL,
                items_json TEXT NOT NULL
            );
            CREATE TABLE amendment_reports (
                report_id TEXT PRIMARY KEY,
                tender_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                created_at TEXT NOT NULL,
                impacts_json TEXT NOT NULL
            );
            """
        )
        legacy_clauses = [c.model_dump() for c in _orig_clauses()]
        conn.execute(
            "INSERT INTO tenders VALUES (?, ?, ?, ?)",
            ("legacy-1", "old_tender.pdf", "2026-01-01T00:00:00+00:00", json.dumps(legacy_clauses)),
        )
        conn.commit()
        conn.close()

        # Run Phase 4 migration/init — MUST preserve existing tender record!
        init_db(db_path)
        migrations = get_schema_migrations(db_path)
        assert any(m["version"] == 2 for m in migrations)

        legacy = get_tender("legacy-1", db_path=db_path)
        assert legacy is not None and legacy["filename"] == "old_tender.pdf"

        # Auto-create v0 original version record cleanly
        v0 = ensure_original_version_record("legacy-1", legacy["filename"], sha256=compute_sha256(b"orig"), db_path=db_path)
        assert v0.version_number == 0

        # Persist Corrigendum 1 and detect duplicate SHA-256 upload
        dup_sha = compute_sha256(b"identical-corrigendum-pdf-bytes")
        v1 = _ver(1, tender_id="legacy-1", amd_date="05 May 2026", amd_date_iso="2026-05-05", sha=dup_sha, prev_id=v0.version_id)
        save_tender_version(v1, db_path=db_path)

        dup = find_duplicate_version("legacy-1", dup_sha, db_path=db_path)
        assert dup is not None and dup.version_label == "Corrigendum 1"
        assert find_duplicate_version("legacy-1", "different-hash", db_path=db_path) is None

        # Round-trip clause versions
        entries = evaluate_clause_version_lineage(
            tender_id="legacy-1",
            version_record=v1,
            impacts=[_imp("Clause 6.2", "AMD-1", "90 days", "120 days", "Validity 120 days.")],
            original_clauses=legacy["clauses"],
            prior_versions=[v0],
            prior_clause_entries=[],
        )
        replace_clause_versions("legacy-1", entries, db_path=db_path)
        loaded_entries = get_clause_versions("legacy-1", db_path=db_path)
        assert len(loaded_entries) == 1
        assert loaded_entries[0].new_value == "120 days"
        assert len(get_tender_versions("legacy-1", db_path=db_path)) == 2
