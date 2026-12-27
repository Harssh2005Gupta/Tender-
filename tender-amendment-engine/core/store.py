from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from core.models import (
    AmendmentImpact,
    AuditEntityType,
    AuditEventRecord,
    AuditTrailEntry,
    BidRiskSummary,
    ChangeRiskAssessment,
    ChecklistItem,
    ChecklistStatus,
    ClauseRef,
    ClauseVersionEntry,
    DependencyGraphResponse,
    RiskLevel,
    TenderClause,
    TenderVersionRecord,
    VerificationSource,
    AmendmentRef,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "tender_engine.db"


def get_db_path() -> Path:
    env_path = os.environ.get("TENDER_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


@contextmanager
def _connect(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tenders (
                tender_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                created_at TEXT NOT NULL,
                clauses_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS checklists (
                tender_id TEXT PRIMARY KEY,
                updated_at TEXT NOT NULL,
                items_json TEXT NOT NULL,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS amendment_reports (
                report_id TEXT PRIMARY KEY,
                tender_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                created_at TEXT NOT NULL,
                impacts_json TEXT NOT NULL,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS risk_assessments (
                assessment_id TEXT PRIMARY KEY,
                report_id TEXT NOT NULL,
                tender_id TEXT NOT NULL,
                change_id TEXT NOT NULL,
                amendment_id TEXT NOT NULL,
                clause_id TEXT NOT NULL,
                risk_category TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                needs_human_review INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                assessment_json TEXT NOT NULL,
                FOREIGN KEY (report_id) REFERENCES amendment_reports(report_id) ON DELETE CASCADE,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_risk_tender ON risk_assessments(tender_id);
            CREATE INDEX IF NOT EXISTS idx_risk_report ON risk_assessments(report_id);
            CREATE INDEX IF NOT EXISTS idx_risk_cat_lvl ON risk_assessments(risk_category, risk_level);

            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL,
                description TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tender_versions (
                version_id TEXT PRIMARY KEY,
                tender_id TEXT NOT NULL,
                report_id TEXT,
                version_number INTEGER NOT NULL,
                version_label TEXT NOT NULL,
                doc_role TEXT NOT NULL,
                filename TEXT NOT NULL,
                sha256 TEXT NOT NULL DEFAULT '',
                upload_date TEXT NOT NULL,
                amendment_date TEXT,
                amendment_date_iso TEXT,
                processing_status TEXT NOT NULL DEFAULT 'PROCESSED',
                previous_version_id TEXT,
                has_supersession_language INTEGER NOT NULL DEFAULT 0,
                supersedes_label TEXT,
                changes_count INTEGER NOT NULL DEFAULT 0,
                warnings_json TEXT NOT NULL DEFAULT '[]',
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE,
                FOREIGN KEY (previous_version_id) REFERENCES tender_versions(version_id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_versions_tender ON tender_versions(tender_id, version_number);
            CREATE INDEX IF NOT EXISTS idx_versions_sha ON tender_versions(tender_id, sha256);

            CREATE TABLE IF NOT EXISTS clause_versions (
                clause_version_id TEXT PRIMARY KEY,
                tender_id TEXT NOT NULL,
                version_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                version_label TEXT NOT NULL,
                clause_id TEXT NOT NULL,
                previous_clause_version_id TEXT,
                change_id TEXT,
                lineage_status TEXT NOT NULL,
                previous_value TEXT,
                new_value TEXT,
                effective_text TEXT NOT NULL DEFAULT '',
                amendment_date TEXT,
                upload_date TEXT NOT NULL,
                is_current_effective INTEGER NOT NULL DEFAULT 0,
                conflict_reason TEXT,
                needs_human_review INTEGER NOT NULL DEFAULT 0,
                delta_summary TEXT NOT NULL DEFAULT '',
                has_supersession_language INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE,
                FOREIGN KEY (version_id) REFERENCES tender_versions(version_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_clause_ver_tender ON clause_versions(tender_id, clause_id, version_number);
            CREATE INDEX IF NOT EXISTS idx_clause_ver_status ON clause_versions(tender_id, lineage_status);

            CREATE TABLE IF NOT EXISTS dependency_graphs (
                tender_id TEXT PRIMARY KEY,
                updated_at TEXT NOT NULL,
                graph_json TEXT NOT NULL,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                tender_id TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                action TEXT NOT NULL,
                previous_value TEXT,
                new_value TEXT,
                actor TEXT NOT NULL,
                verification_source TEXT NOT NULL,
                note TEXT,
                timestamp TEXT NOT NULL,
                FOREIGN KEY (tender_id) REFERENCES tenders(tender_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_audit_tender ON audit_events(tender_id, timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_events(tender_id, entity_type, entity_id);
            """
        )
        # Non-destructive migration record (preserves all existing records)
        now = _utc_now()
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (version, applied_at, description)
            VALUES (1, ?, 'Base schema: tenders, checklists, amendment_reports, risk_assessments')
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (version, applied_at, description)
            VALUES (2, ?, 'Phase 4: tender_versions and clause_versions for multi-amendment lineage')
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (version, applied_at, description)
            VALUES (3, ?, 'Phase 5: dependency_graphs for cross-clause relationship intelligence')
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (version, applied_at, description)
            VALUES (4, ?, 'Phase 6: immutable audit_events for checklist and risk assessment history')
            """,
            (now,),
        )
        conn.commit()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_tender(
    tender_id: str,
    filename: str,
    clauses: list[TenderClause],
    db_path: Optional[Path] = None,
) -> None:
    init_db(db_path)
    payload = json.dumps([c.model_dump() for c in clauses], ensure_ascii=False)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO tenders (tender_id, filename, created_at, clauses_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(tender_id) DO UPDATE SET
                filename = excluded.filename,
                created_at = excluded.created_at,
                clauses_json = excluded.clauses_json
            """,
            (tender_id, filename, _utc_now(), payload),
        )
        conn.commit()


def get_tender(tender_id: str, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT tender_id, filename, created_at, clauses_json FROM tenders WHERE tender_id = ?",
            (tender_id,),
        ).fetchone()
    if row is None:
        return None
    clauses = [TenderClause(**item) for item in json.loads(row["clauses_json"])]
    return {
        "tender_id": row["tender_id"],
        "filename": row["filename"],
        "created_at": row["created_at"],
        "clauses": clauses,
    }


def save_checklist(
    tender_id: str,
    items: list[ChecklistItem],
    db_path: Optional[Path] = None,
) -> None:
    init_db(db_path)
    payload = json.dumps([i.model_dump() for i in items], ensure_ascii=False)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO checklists (tender_id, updated_at, items_json)
            VALUES (?, ?, ?)
            ON CONFLICT(tender_id) DO UPDATE SET
                updated_at = excluded.updated_at,
                items_json = excluded.items_json
            """,
            (tender_id, _utc_now(), payload),
        )
        conn.commit()


def get_checklist(tender_id: str, db_path: Optional[Path] = None) -> list[ChecklistItem]:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT items_json FROM checklists WHERE tender_id = ?",
            (tender_id,),
        ).fetchone()
    if row is None:
        return []
    return [ChecklistItem(**item) for item in json.loads(row["items_json"])]


def save_amendment_report(
    report_id: str,
    tender_id: str,
    filename: str,
    impacts: list[AmendmentImpact],
    db_path: Optional[Path] = None,
) -> None:
    init_db(db_path)
    payload = json.dumps([imp.model_dump() for imp in impacts], ensure_ascii=False)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO amendment_reports (report_id, tender_id, filename, created_at, impacts_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (report_id, tender_id, filename, _utc_now(), payload),
        )
        conn.commit()


def get_amendment_reports(tender_id: str, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT report_id, tender_id, filename, created_at, impacts_json
            FROM amendment_reports
            WHERE tender_id = ?
            ORDER BY created_at DESC
            """,
            (tender_id,),
        ).fetchall()
    return [
        {
            "report_id": r["report_id"],
            "tender_id": r["tender_id"],
            "filename": r["filename"],
            "created_at": r["created_at"],
            "impacts": [AmendmentImpact(**imp) for imp in json.loads(r["impacts_json"])],
        }
        for r in rows
    ]


def save_risk_assessments(
    report_id: str,
    tender_id: str,
    risk_summary: BidRiskSummary,
    db_path: Optional[Path] = None,
) -> None:
    """Persist per-change risk assessments linked to amendment_reports and tenders."""
    init_db(db_path)
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM risk_assessments WHERE report_id = ?", (report_id,))
        for a in risk_summary.assessments:
            aid = f"{report_id}:{a.change_id}"
            conn.execute(
                """
                INSERT INTO risk_assessments (
                    assessment_id, report_id, tender_id, change_id, amendment_id,
                    clause_id, risk_category, risk_level, risk_score, needs_human_review,
                    created_at, assessment_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aid,
                    report_id,
                    tender_id,
                    a.change_id,
                    a.amendment_id,
                    a.clause_id,
                    a.risk_category,
                    a.risk_level,
                    int(a.risk_score),
                    1 if a.needs_human_review else 0,
                    now,
                    json.dumps(a.model_dump(), ensure_ascii=False),
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events (
                    event_id, tender_id, entity_type, entity_id, action,
                    previous_value, new_value, actor, verification_source, note, timestamp
                )
                VALUES (?, ?, 'risk_assessment', ?, 'RISK_ASSESSED', NULL, ?, 'AI_PIPELINE', 'AI_GENERATED', ?, ?)
                """,
                (
                    f"AUD-{uuid.uuid4().hex[:10].upper()}",
                    tender_id,
                    a.change_id,
                    f"{a.risk_level} ({a.risk_score})",
                    a.reason,
                    now,
                ),
            )
        conn.commit()


def get_risk_assessments(
    tender_id: str,
    risk_category: Optional[str] = None,
    risk_level: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> list[ChangeRiskAssessment]:
    """Query persisted risk assessments with optional SQL category/level filtering."""
    init_db(db_path)
    clauses = ["tender_id = ?"]
    params: list[Any] = [tender_id]
    if risk_category:
        clauses.append("risk_category = ?")
        params.append(risk_category)
    if risk_level:
        clauses.append("risk_level = ?")
        params.append(risk_level)

    sql = f"""
        SELECT assessment_json
        FROM risk_assessments
        WHERE {' AND '.join(clauses)}
        ORDER BY risk_score DESC, created_at DESC
    """
    with _connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [ChangeRiskAssessment(**json.loads(r["assessment_json"])) for r in rows]


def save_tender_version(
    record: TenderVersionRecord,
    db_path: Optional[Path] = None,
) -> None:
    """Persist a TenderVersionRecord (Original Tender v0 or Corrigendum vN)."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO tender_versions (
                version_id, tender_id, report_id, version_number, version_label,
                doc_role, filename, sha256, upload_date, amendment_date,
                amendment_date_iso, processing_status, previous_version_id,
                has_supersession_language, supersedes_label, changes_count, warnings_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(version_id) DO UPDATE SET
                report_id = excluded.report_id,
                processing_status = excluded.processing_status,
                changes_count = excluded.changes_count,
                warnings_json = excluded.warnings_json
            """,
            (
                record.version_id,
                record.tender_id,
                record.report_id,
                record.version_number,
                record.version_label,
                record.doc_role,
                record.filename,
                record.sha256,
                record.upload_date,
                record.amendment_date,
                record.amendment_date_iso,
                record.processing_status,
                record.previous_version_id,
                1 if record.has_supersession_language else 0,
                record.supersedes_label,
                record.changes_count,
                json.dumps(record.warnings, ensure_ascii=False),
            ),
        )
        conn.commit()


def get_tender_versions(
    tender_id: str,
    db_path: Optional[Path] = None,
) -> list[TenderVersionRecord]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM tender_versions
            WHERE tender_id = ?
            ORDER BY version_number ASC, upload_date ASC
            """,
            (tender_id,),
        ).fetchall()
    return [
        TenderVersionRecord(
            version_id=r["version_id"],
            tender_id=r["tender_id"],
            report_id=r["report_id"],
            version_number=r["version_number"],
            version_label=r["version_label"],
            doc_role=r["doc_role"],
            filename=r["filename"],
            sha256=r["sha256"],
            upload_date=r["upload_date"],
            amendment_date=r["amendment_date"],
            amendment_date_iso=r["amendment_date_iso"],
            processing_status=r["processing_status"],
            previous_version_id=r["previous_version_id"],
            has_supersession_language=bool(r["has_supersession_language"]),
            supersedes_label=r["supersedes_label"],
            changes_count=r["changes_count"],
            warnings=json.loads(r["warnings_json"] or "[]"),
        )
        for r in rows
    ]


def ensure_original_version_record(
    tender_id: str,
    filename: str,
    sha256: str = "",
    db_path: Optional[Path] = None,
) -> TenderVersionRecord:
    """Guarantee a v0 Original Tender record exists (migrates pre-Phase-4 tenders cleanly)."""
    existing = get_tender_versions(tender_id, db_path=db_path)
    for v in existing:
        if v.doc_role == "original" or v.version_number == 0:
            return v
    orig = TenderVersionRecord(
        version_id=f"{tender_id}:v0",
        tender_id=tender_id,
        version_number=0,
        version_label="Original Tender",
        doc_role="original",
        filename=filename,
        sha256=sha256,
        upload_date=_utc_now(),
        processing_status="PROCESSED",
        previous_version_id=None,
    )
    save_tender_version(orig, db_path=db_path)
    return orig


def find_duplicate_version(
    tender_id: str,
    sha256: str,
    db_path: Optional[Path] = None,
) -> Optional[TenderVersionRecord]:
    """Return existing amendment version record if identical PDF hash was already uploaded."""
    if not sha256:
        return None
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM tender_versions
            WHERE tender_id = ? AND sha256 = ? AND doc_role = 'amendment'
            LIMIT 1
            """,
            (tender_id, sha256),
        ).fetchone()
    if row is None:
        return None
    return TenderVersionRecord(
        version_id=row["version_id"],
        tender_id=row["tender_id"],
        report_id=row["report_id"],
        version_number=row["version_number"],
        version_label=row["version_label"],
        doc_role=row["doc_role"],
        filename=row["filename"],
        sha256=row["sha256"],
        upload_date=row["upload_date"],
        amendment_date=row["amendment_date"],
        amendment_date_iso=row["amendment_date_iso"],
        processing_status=row["processing_status"],
        previous_version_id=row["previous_version_id"],
        has_supersession_language=bool(row["has_supersession_language"]),
        supersedes_label=row["supersedes_label"],
        changes_count=row["changes_count"],
        warnings=json.loads(row["warnings_json"] or "[]"),
    )


def replace_clause_versions(
    tender_id: str,
    entries: list[ClauseVersionEntry],
    db_path: Optional[Path] = None,
) -> None:
    """Atomically store updated clause version lineage entries for a tender."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute("DELETE FROM clause_versions WHERE tender_id = ?", (tender_id,))
        for e in entries:
            conn.execute(
                """
                INSERT INTO clause_versions (
                    clause_version_id, tender_id, version_id, version_number,
                    version_label, clause_id, previous_clause_version_id,
                    change_id, lineage_status, previous_value, new_value,
                    effective_text, amendment_date, upload_date,
                    is_current_effective, conflict_reason, needs_human_review,
                    delta_summary, has_supersession_language
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    e.clause_version_id,
                    e.tender_id,
                    e.version_id,
                    e.version_number,
                    e.version_label,
                    e.clause_id,
                    e.previous_clause_version_id,
                    e.change_id,
                    e.lineage_status,
                    e.previous_value,
                    e.new_value,
                    e.effective_text,
                    e.amendment_date,
                    e.upload_date,
                    1 if e.is_current_effective else 0,
                    e.conflict_reason,
                    1 if e.needs_human_review else 0,
                    e.delta_summary,
                    1 if e.has_supersession_language else 0,
                ),
            )
        conn.commit()


def get_clause_versions(
    tender_id: str,
    db_path: Optional[Path] = None,
) -> list[ClauseVersionEntry]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM clause_versions
            WHERE tender_id = ?
            ORDER BY version_number ASC, upload_date ASC
            """,
            (tender_id,),
        ).fetchall()
    return [
        ClauseVersionEntry(
            clause_version_id=r["clause_version_id"],
            tender_id=r["tender_id"],
            version_id=r["version_id"],
            version_number=r["version_number"],
            version_label=r["version_label"],
            clause_id=r["clause_id"],
            previous_clause_version_id=r["previous_clause_version_id"],
            change_id=r["change_id"],
            lineage_status=r["lineage_status"],
            previous_value=r["previous_value"],
            new_value=r["new_value"],
            effective_text=r["effective_text"],
            amendment_date=r["amendment_date"],
            upload_date=r["upload_date"],
            is_current_effective=bool(r["is_current_effective"]),
            conflict_reason=r["conflict_reason"],
            needs_human_review=bool(r["needs_human_review"]),
            delta_summary=r["delta_summary"],
            has_supersession_language=bool(r["has_supersession_language"]),
        )
        for r in rows
    ]


def get_schema_migrations(db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT version, applied_at, description FROM schema_migrations ORDER BY version").fetchall()
    return [dict(r) for r in rows]


def save_dependency_graph(
    tender_id: str,
    graph: DependencyGraphResponse,
    db_path: Optional[Path] = None,
) -> None:
    init_db(db_path)
    payload = json.dumps(graph.model_dump(), ensure_ascii=False)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO dependency_graphs (tender_id, updated_at, graph_json)
            VALUES (?, ?, ?)
            ON CONFLICT(tender_id) DO UPDATE SET
                updated_at = excluded.updated_at,
                graph_json = excluded.graph_json
            """,
            (tender_id, _utc_now(), payload),
        )
        conn.commit()


def get_dependency_graph(
    tender_id: str,
    db_path: Optional[Path] = None,
) -> Optional[DependencyGraphResponse]:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT graph_json FROM dependency_graphs WHERE tender_id = ?",
            (tender_id,),
        ).fetchone()
    if row is None:
        return None
    return DependencyGraphResponse(**json.loads(row["graph_json"]))


def append_audit_event(
    *,
    tender_id: str,
    entity_type: AuditEntityType,
    entity_id: str,
    action: str,
    previous_value: Optional[str] = None,
    new_value: Optional[str] = None,
    actor: str = "AI_PIPELINE",
    verification_source: VerificationSource = "AI_GENERATED",
    note: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> AuditEventRecord:
    """Append an immutable audit event record (checklist or risk assessment change)."""
    init_db(db_path)
    record = AuditEventRecord(
        event_id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
        tender_id=tender_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        previous_value=previous_value,
        new_value=new_value,
        actor=actor,
        verification_source=verification_source,
        note=note,
        timestamp=_utc_now(),
    )
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, tender_id, entity_type, entity_id, action,
                previous_value, new_value, actor, verification_source, note, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.event_id,
                record.tender_id,
                record.entity_type,
                record.entity_id,
                record.action,
                record.previous_value,
                record.new_value,
                record.actor,
                record.verification_source,
                record.note,
                record.timestamp,
            ),
        )
        conn.commit()
    return record


def get_audit_events(
    tender_id: str,
    entity_type: Optional[AuditEntityType] = None,
    db_path: Optional[Path] = None,
) -> list[AuditEventRecord]:
    init_db(db_path)
    sql = "SELECT * FROM audit_events WHERE tender_id = ?"
    params: list[Any] = [tender_id]
    if entity_type:
        sql += " AND entity_type = ?"
        params.append(entity_type)
    sql += " ORDER BY timestamp DESC"
    with _connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [AuditEventRecord(**dict(r)) for r in rows]


def list_tenders(db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    """Return real summary records for all stored tender workspaces."""
    init_db(db_path)
    with _connect(db_path) as conn:
        tender_rows = conn.execute(
            "SELECT tender_id, filename, created_at, clauses_json FROM tenders ORDER BY created_at DESC"
        ).fetchall()

        results: list[dict[str, Any]] = []
        for tr in tender_rows:
            tid = tr["tender_id"]
            clauses = json.loads(tr["clauses_json"] or "[]")

            ver_rows = conn.execute(
                "SELECT doc_role, processing_status FROM tender_versions WHERE tender_id = ?",
                (tid,),
            ).fetchall()
            versions_count = len(ver_rows)
            corrigenda_count = sum(1 for v in ver_rows if v["doc_role"] == "amendment")

            rep_count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM amendment_reports WHERE tender_id = ?",
                (tid,),
            ).fetchone()
            reports_count = int(rep_count_row["cnt"]) if rep_count_row else 0

            risk_rows = conn.execute(
                "SELECT risk_level, risk_score, needs_human_review FROM risk_assessments WHERE tender_id = ?",
                (tid,),
            ).fetchall()
            changes_count = len(risk_rows)
            high_risk_count = sum(1 for r in risk_rows if r["risk_level"] in ("CRITICAL", "HIGH"))
            pending_risk_reviews = sum(1 for r in risk_rows if r["needs_human_review"])

            if risk_rows:
                scores_desc = sorted((int(r["risk_score"]) for r in risk_rows), reverse=True)
                peak = float(scores_desc[0])
                top3 = scores_desc[:3]
                top3_mean = sum(top3) / len(top3)
                overall_score = int(round(min(100.0, 0.50 * peak + 0.35 * top3_mean + 0.15 * min(100.0, pending_risk_reviews * 18.0))))
                overall_level = (
                    "CRITICAL"
                    if overall_score >= 75
                    else ("HIGH" if overall_score >= 50 else ("MEDIUM" if overall_score >= 25 else "LOW"))
                )
            else:
                overall_score = 0
                overall_level = "LOW"

            chk_row = conn.execute(
                "SELECT items_json FROM checklists WHERE tender_id = ?",
                (tid,),
            ).fetchone()
            chk_items = json.loads(chk_row["items_json"]) if chk_row else []
            pending_chk = sum(1 for i in chk_items if i.get("status") != "VERIFIED" or i.get("needs_human_review"))

            results.append(
                {
                    "tender_id": tid,
                    "filename": tr["filename"],
                    "created_at": tr["created_at"],
                    "clause_count": len(clauses),
                    "versions_count": max(versions_count, 1),
                    "corrigenda_count": corrigenda_count or reports_count,
                    "reports_count": reports_count,
                    "changes_count": changes_count,
                    "high_risk_count": high_risk_count,
                    "pending_reviews_count": pending_chk,
                    "pending_risk_reviews_count": pending_risk_reviews,
                    "overall_risk_score": overall_score,
                    "overall_risk_level": overall_level,
                    "processing_status": "ANALYZED" if reports_count > 0 else "INGESTED",
                }
            )
    return results


def delete_tender(tender_id: str, db_path: Optional[Path] = None) -> bool:
    """Delete a tender workspace and cascade-delete dependent records via foreign keys."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM tenders WHERE tender_id = ?", (tender_id,))
        conn.commit()
        return cur.rowcount > 0


def get_platform_dashboard_summary(db_path: Optional[Path] = None) -> dict[str, Any]:
    """Aggregate real platform-wide metrics across all stored tenders (zero hardcoded values)."""
    init_db(db_path)
    tenders = list_tenders(db_path=db_path)
    with _connect(db_path) as conn:
        risk_dist_rows = conn.execute(
            "SELECT risk_level, COUNT(*) AS cnt FROM risk_assessments GROUP BY risk_level"
        ).fetchall()
        recent_rows = conn.execute(
            """
            SELECT event_id, tender_id, entity_type, entity_id, action,
                   previous_value, new_value, actor, verification_source, note, timestamp
            FROM audit_events
            ORDER BY timestamp DESC
            LIMIT 15
            """
        ).fetchall()

    risk_dist: dict[str, int] = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for r in risk_dist_rows:
        lvl = str(r["risk_level"])
        risk_dist[lvl] = int(r["cnt"])

    return {
        "total_tenders": len(tenders),
        "amendments_analyzed": sum(t["corrigenda_count"] for t in tenders),
        "detected_changes": sum(t["changes_count"] for t in tenders),
        "high_risk_changes": sum(t["high_risk_count"] for t in tenders),
        "pending_reviews": sum(t["pending_reviews_count"] for t in tenders),
        "risk_distribution": risk_dist,
        "recent_activity": [dict(r) for r in recent_rows],
        "tenders": tenders,
    }


def update_checklist_item_review(
    *,
    tender_id: str,
    item_id: str,
    new_status: ChecklistStatus,
    reviewer_name: str,
    reviewer_note: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> ChecklistItem:
    """
    Perform an audited human review transition on a single checklist item.
    Enforces that VERIFIED / REJECTED decisions require a named human reviewer.
    """
    clean_reviewer = (reviewer_name or "").strip()
    if not clean_reviewer:
        raise ValueError("A named human reviewer is required to update checklist verification status.")

    init_db(db_path)
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        row = conn.execute("SELECT items_json FROM checklists WHERE tender_id = ?", (tender_id,)).fetchone()
        if row is None:
            raise KeyError(f"Checklist for tender '{tender_id}' not found.")
        items = [ChecklistItem(**item) for item in json.loads(row["items_json"])]
        target = next((i for i in items if i.item_id == item_id), None)
        if target is None:
            raise KeyError(f"Checklist item '{item_id}' not found.")

        prev_status = target.status
        last_entry = target.audit_trail[-1] if target.audit_trail else None
        target.status = new_status
        target.reviewer_name = clean_reviewer
        target.reviewer_note = (reviewer_note or "").strip() or target.reviewer_note
        target.last_reviewed_at = now
        target.verification_source = "HUMAN_VERIFIED"
        target.needs_human_review = new_status in ("NEEDS_CLARIFICATION", "NEEDS_REREVIEW")

        entry = AuditTrailEntry(
            timestamp=now,
            amendment_id="HUMAN-REVIEW",
            change_type="CLARIFIED",
            previous_status=prev_status,
            new_status=new_status,
            delta_summary=f"Human reviewer '{clean_reviewer}' updated status from {prev_status} to {new_status}.",
            action_required=target.reviewer_note or (last_entry.action_required if last_entry else target.description),
            confidence_score=1.0,
            needs_human_review=target.needs_human_review,
            review_reason=target.reviewer_note if target.needs_human_review else None,
            original_clause_ref=(
                last_entry.original_clause_ref
                if last_entry
                else ClauseRef(
                    clause_id=target.linked_clause_ids[0] if target.linked_clause_ids else "MANUAL",
                    page_number=0,
                    excerpt=target.description[:200],
                )
            ),
            amendment_ref=AmendmentRef(
                amendment_id="HUMAN-REVIEW",
                page_number=last_entry.amendment_ref.page_number if last_entry else 0,
                excerpt=target.reviewer_note or f"Reviewed by {clean_reviewer}.",
            ),
            reviewer_name=clean_reviewer,
            reviewer_note=target.reviewer_note,
            verification_source="HUMAN_VERIFIED",
        )
        target.audit_trail.append(entry)

        conn.execute(
            "UPDATE checklists SET updated_at = ?, items_json = ? WHERE tender_id = ?",
            (now, json.dumps([i.model_dump() for i in items], ensure_ascii=False), tender_id),
        )
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, tender_id, entity_type, entity_id, action,
                previous_value, new_value, actor, verification_source, note, timestamp
            )
            VALUES (?, ?, 'checklist_item', ?, 'STATUS_UPDATED', ?, ?, ?, 'HUMAN_VERIFIED', ?, ?)
            """,
            (
                f"AUD-{uuid.uuid4().hex[:10].upper()}",
                tender_id,
                item_id,
                prev_status,
                new_status,
                clean_reviewer,
                target.reviewer_note,
                now,
            ),
        )
        conn.commit()
    return target


def update_risk_assessment_review(
    *,
    tender_id: str,
    change_id: str,
    reviewer_name: str,
    risk_level: Optional[RiskLevel] = None,
    risk_score: Optional[int] = None,
    needs_human_review: Optional[bool] = None,
    reviewer_note: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> ChangeRiskAssessment:
    """Apply an audited human review override/note to a stored risk assessment."""
    clean_reviewer = (reviewer_name or "").strip()
    if not clean_reviewer:
        raise ValueError("A named human reviewer is required to update risk assessments.")

    init_db(db_path)
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        row = conn.execute(
            """
            SELECT assessment_id, assessment_json
            FROM risk_assessments
            WHERE tender_id = ? AND change_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (tender_id, change_id),
        ).fetchone()
        if row is None:
            raise KeyError(f"Risk assessment '{change_id}' for tender '{tender_id}' not found.")

        assessment = ChangeRiskAssessment(**json.loads(row["assessment_json"]))
        prev_val = f"{assessment.risk_level} ({assessment.risk_score})"
        if risk_level is not None:
            assessment.risk_level = risk_level
        if risk_score is not None:
            assessment.risk_score = risk_score
        if needs_human_review is not None:
            assessment.needs_human_review = needs_human_review
        if reviewer_note:
            assessment.review_reason = f"[Human review by {clean_reviewer}] {reviewer_note.strip()}"
        new_val = f"{assessment.risk_level} ({assessment.risk_score})"

        conn.execute(
            """
            UPDATE risk_assessments
            SET risk_level = ?, risk_score = ?, needs_human_review = ?, assessment_json = ?
            WHERE assessment_id = ?
            """,
            (
                assessment.risk_level,
                int(assessment.risk_score),
                1 if assessment.needs_human_review else 0,
                json.dumps(assessment.model_dump(), ensure_ascii=False),
                row["assessment_id"],
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, tender_id, entity_type, entity_id, action,
                previous_value, new_value, actor, verification_source, note, timestamp
            )
            VALUES (?, ?, 'risk_assessment', ?, 'RISK_REVIEWED', ?, ?, ?, 'HUMAN_VERIFIED', ?, ?)
            """,
            (
                f"AUD-{uuid.uuid4().hex[:10].upper()}",
                tender_id,
                change_id,
                prev_val,
                new_val,
                clean_reviewer,
                (reviewer_note or "").strip() or None,
                now,
            ),
        )
        conn.commit()
    return assessment


def apply_impacts_to_checklist(
    tender_id: str,
    impacts: list[AmendmentImpact],
    db_path: Optional[Path] = None,
) -> list[ChecklistItem]:
    """
    Mutate affected checklist items atomically in SQLite:
    - Any VERIFIED affected item transitions to NEEDS_REREVIEW.
    - All affected items receive an AuditTrailEntry and propagate needs_human_review.
    """
    init_db(db_path)
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        row = conn.execute(
            "SELECT items_json FROM checklists WHERE tender_id = ?",
            (tender_id,),
        ).fetchone()
        items = [ChecklistItem(**item) for item in json.loads(row["items_json"])] if row else []
        items_by_id = {item.item_id: item for item in items}

        for impact in impacts:
            for action in impact.affected_checklist_items:
                item = items_by_id.get(action.item_id)
                if item is None:
                    continue

                prev_status = item.status
                if item.status == "VERIFIED":
                    item.status = "NEEDS_REREVIEW"
                if impact.needs_human_review:
                    item.needs_human_review = True

                entry = AuditTrailEntry(
                    timestamp=now,
                    amendment_id=impact.amendment_ref.amendment_id,
                    change_type=impact.change_type,
                    previous_status=prev_status,
                    new_status=item.status,
                    delta_summary=impact.delta_summary,
                    action_required=action.action_required,
                    confidence_score=impact.confidence_score,
                    needs_human_review=impact.needs_human_review,
                    review_reason=impact.review_reason,
                    original_clause_ref=impact.original_clause_ref,
                    amendment_ref=impact.amendment_ref,
                )
                item.audit_trail.append(entry)

        payload = json.dumps([i.model_dump() for i in items], ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO checklists (tender_id, updated_at, items_json)
            VALUES (?, ?, ?)
            ON CONFLICT(tender_id) DO UPDATE SET
                updated_at = excluded.updated_at,
                items_json = excluded.items_json
            """,
            (tender_id, now, payload),
        )
        conn.commit()
    return items
