from __future__ import annotations

import re
import uuid
from typing import Optional, Union

from fastapi import Body, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response

from core.clause_graph import build_dependency_graph
from core.clause_parser import (
    generate_initial_checklist,
    parse_amendment_document,
    parse_tender_document,
)
from core.impact_engine import analyze_amendments, load_local_env
from core.models import (
    AmendmentAnalysisResponse,
    AuditEntityType,
    AuditEventRecord,
    BidRiskSummary,
    ChangeRiskAssessment,
    ChecklistItem,
    ChecklistItemReviewRequest,
    ChecklistStateResponse,
    ChecklistUpsertRequest,
    ConsolidatedRequirement,
    DependencyGraphResponse,
    ExecutiveReportResponse,
    RiskAssessmentReviewRequest,
    TenderIngestResponse,
    TenderVersionHistoryResponse,
    TenderVersionRecord,
)
from core.ocr import detect_ocr_capabilities
from core.report_generator import generate_compliance_pdf_bytes
from core.risk_engine import build_bid_risk_summary, rebuild_summary_from_assessments
from core.store import (
    append_audit_event,
    apply_impacts_to_checklist,
    delete_tender,
    ensure_original_version_record,
    find_duplicate_version,
    get_amendment_reports,
    get_audit_events,
    get_checklist,
    get_clause_versions,
    get_dependency_graph,
    get_platform_dashboard_summary,
    get_risk_assessments,
    get_tender,
    get_tender_versions,
    init_db,
    list_tenders,
    replace_clause_versions,
    save_amendment_report,
    save_checklist,
    save_dependency_graph,
    save_risk_assessments,
    save_tender,
    save_tender_version,
    update_checklist_item_review,
    update_risk_assessment_review,
)
from core.version_engine import (
    build_effective_clauses_snapshot,
    build_version_history_response,
    compute_sha256,
    evaluate_clause_version_lineage,
    extract_amendment_metadata,
)

app = FastAPI(
    title="AI Tender Amendment Impact Detection Engine",
    description="Backend API for clause-level tender parsing, 2-stage hybrid amendment matching, and bid checklist impact tracking.",
    version="0.1.0",
)


@app.on_event("startup")
def on_startup() -> None:
    load_local_env()
    init_db()


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "ocr": detect_ocr_capabilities()}


@app.get("/dashboard/summary")
def dashboard_summary() -> dict[str, object]:
    """Return real aggregated portfolio metrics across all stored tenders."""
    return get_platform_dashboard_summary()


@app.get("/tenders")
def get_all_tenders() -> list[dict[str, object]]:
    """List all stored tender workspaces with real status & risk summaries."""
    return list_tenders()


@app.delete("/tenders/{tender_id}")
def remove_tender(tender_id: str) -> dict[str, object]:
    deleted = delete_tender(tender_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")
    return {"deleted": True, "tender_id": tender_id}


@app.post("/tender/ingest", response_model=TenderIngestResponse)
async def ingest_tender(
    file: UploadFile = File(...),
    tender_id: Optional[str] = Query(default=None, description="Optional custom tender ID"),
    enable_ocr: bool = Query(default=True, description="Run OCR fallback on scanned pages if available"),
) -> TenderIngestResponse:
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    filename = file.filename or "tender.pdf"
    try:
        parsed = parse_tender_document(
            pdf_bytes,
            document_name=filename,
            enable_ocr=enable_ocr,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse tender PDF: {exc}") from exc

    clauses = parsed.clauses
    if not clauses:
        warning_hint = parsed.warnings[0].message if parsed.warnings else "No selectable text found."
        raise HTTPException(
            status_code=422,
            detail=f"No text/clauses could be extracted from tender PDF. {warning_hint}",
        )

    tid = tender_id or f"tender-{uuid.uuid4().hex[:8]}"
    checklist = generate_initial_checklist(clauses)

    save_tender(tid, filename, clauses)
    save_checklist(tid, checklist)
    ensure_original_version_record(tid, filename, sha256=compute_sha256(pdf_bytes))

    return TenderIngestResponse(
        tender_id=tid,
        filename=filename,
        clauses_extracted=len(clauses),
        clauses=clauses,
        checklist=checklist,
        extraction_quality=parsed.quality,
        tables=parsed.tables,
        warnings=parsed.warnings,
    )


@app.post("/checklist/{tender_id}", response_model=list[ChecklistItem])
def upsert_checklist(
    tender_id: str,
    payload: Union[list[ChecklistItem], ChecklistUpsertRequest, None] = Body(default=None),
) -> list[ChecklistItem]:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    if payload is None:
        items = get_checklist(tender_id) or generate_initial_checklist(tender["clauses"])
    elif isinstance(payload, ChecklistUpsertRequest):
        items = payload.items
    else:
        items = payload

    save_checklist(tender_id, items)
    return items


@app.post("/amendment/analyze/{tender_id}", response_model=AmendmentAnalysisResponse)
async def analyze_amendment(
    tender_id: str,
    file: UploadFile = File(...),
    use_dense_model: bool = Query(default=True, description="Use sentence-transformers dense retrieval"),
    enable_ocr: bool = Query(default=True, description="Run OCR fallback on scanned pages if available"),
    allow_duplicate: bool = Query(default=False, description="Allow re-uploading an identical corrigendum PDF"),
) -> AmendmentAnalysisResponse:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded amendment PDF file is empty.")

    filename = file.filename or "amendment.pdf"
    file_hash = compute_sha256(pdf_bytes)

    # Phase 4: Duplicate corrigendum upload check
    if not allow_duplicate:
        dup = find_duplicate_version(tender_id, file_hash)
        if dup is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Duplicate amendment detected: this exact PDF matches "
                    f"{dup.version_label} ({dup.filename}, uploaded {dup.upload_date[:10]})."
                ),
            )

    try:
        parsed_amd = parse_amendment_document(
            pdf_bytes,
            document_name=filename,
            enable_ocr=enable_ocr,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse amendment PDF: {exc}") from exc

    amendments = parsed_amd.amendments
    if not amendments:
        warning_hint = parsed_amd.warnings[0].message if parsed_amd.warnings else "No selectable text found."
        raise HTTPException(
            status_code=422,
            detail=f"No amendment items could be extracted from PDF. {warning_hint}",
        )

    # Phase 4: Compare against previous *effective* requirement snapshot (not stale original)
    ensure_original_version_record(tender_id, tender["filename"])
    prior_versions = get_tender_versions(tender_id)
    prior_entries = get_clause_versions(tender_id)
    prior_history = build_version_history_response(
        tender_id=tender_id,
        filename=tender["filename"],
        original_clauses=tender["clauses"],
        versions=prior_versions,
        clause_entries=prior_entries,
    )
    effective_clauses = build_effective_clauses_snapshot(
        tender["clauses"],
        prior_history.consolidated_requirements,
    )

    checklist = get_checklist(tender_id)
    impacts = analyze_amendments(
        clauses=effective_clauses,
        amendments=amendments,
        checklist=checklist,
        use_dense_model=use_dense_model,
        amendment_quality=parsed_amd.quality,
    )

    updated_checklist = apply_impacts_to_checklist(tender_id, impacts)
    report_id = f"rep-{uuid.uuid4().hex[:8]}"
    risk_summary = build_bid_risk_summary(impacts)
    save_amendment_report(report_id, tender_id, filename, impacts)
    save_risk_assessments(report_id, tender_id, risk_summary)
    append_audit_event(
        tender_id=tender_id,
        entity_type="amendment_report",
        entity_id=report_id,
        action="REPORT_ANALYZED",
        new_value=f"{len(impacts)} change(s), risk {risk_summary.overall_score}/100 ({risk_summary.overall_level})",
        actor="AI_PIPELINE",
        verification_source="AI_GENERATED",
        note=f"Analyzed {filename}",
    )

    # Register version record and evaluate cumulative clause lineage
    next_ver_num = max((v.version_number for v in prior_versions), default=0) + 1
    prev_ver_id = prior_versions[-1].version_id if prior_versions else None
    raw_amd_text = "\n".join(a.raw_text for a in amendments)
    amd_meta = extract_amendment_metadata(raw_amd_text)

    from datetime import datetime, timezone

    version_warnings = [w.message for w in parsed_amd.warnings if w.severity != "info"]
    version_record = TenderVersionRecord(
        version_id=f"{tender_id}:v{next_ver_num}",
        tender_id=tender_id,
        report_id=report_id,
        version_number=next_ver_num,
        version_label=f"Corrigendum {next_ver_num}",
        doc_role="amendment",
        filename=filename,
        sha256=file_hash,
        upload_date=datetime.now(timezone.utc).isoformat(),
        amendment_date=amd_meta["amendment_date"],  # type: ignore[arg-type]
        amendment_date_iso=amd_meta["amendment_date_iso"],  # type: ignore[arg-type]
        processing_status="INCOMPLETE" if parsed_amd.quality.unreadable_pages else "PROCESSED",
        previous_version_id=prev_ver_id,
        has_supersession_language=bool(amd_meta["has_supersession_language"]),
        supersedes_label=amd_meta["supersedes_label"],  # type: ignore[arg-type]
        changes_count=len(impacts),
        warnings=version_warnings,
    )
    save_tender_version(version_record)

    all_entries = evaluate_clause_version_lineage(
        tender_id=tender_id,
        version_record=version_record,
        impacts=impacts,
        original_clauses=tender["clauses"],
        prior_versions=prior_versions,
        prior_clause_entries=prior_entries,
    )
    replace_clause_versions(tender_id, all_entries)

    version_history = build_version_history_response(
        tender_id=tender_id,
        filename=tender["filename"],
        original_clauses=tender["clauses"],
        versions=prior_versions + [version_record],
        clause_entries=all_entries,
    )

    # Phase 5: Build & persist NetworkX cross-clause dependency graph across all cumulative impacts
    all_reports = get_amendment_reports(tender_id)
    all_impacts = [imp for rep in all_reports for imp in rep["impacts"]]
    dep_graph = build_dependency_graph(
        clauses=tender["clauses"],
        impacts=all_impacts,
        tender_id=tender_id,
    )
    save_dependency_graph(tender_id, dep_graph)

    return AmendmentAnalysisResponse(
        report_id=report_id,
        tender_id=tender_id,
        filename=filename,
        amendments_parsed=len(amendments),
        impacts=impacts,
        updated_checklist=updated_checklist,
        extraction_quality=parsed_amd.quality,
        tables=parsed_amd.tables,
        warnings=parsed_amd.warnings,
        risk_summary=risk_summary,
        version_record=version_record,
        version_history=version_history,
        dependency_graph=dep_graph,
    )


@app.get("/checklist/{tender_id}", response_model=ChecklistStateResponse)
def get_checklist_state(tender_id: str) -> ChecklistStateResponse:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    checklist = get_checklist(tender_id)
    reports = get_amendment_reports(tender_id)

    return ChecklistStateResponse(
        tender_id=tender_id,
        filename=tender["filename"],
        clauses=tender["clauses"],
        checklist=checklist,
        amendment_reports=reports,
    )


@app.get("/report/{tender_id}", response_model=ExecutiveReportResponse)
def get_executive_report(tender_id: str) -> ExecutiveReportResponse:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    checklist = get_checklist(tender_id)
    reports = get_amendment_reports(tender_id)

    all_impacts = [imp for rep in reports for imp in rep["impacts"]]
    status_counts: dict[str, int] = {"VERIFIED": 0, "PENDING": 0, "NEEDS_REREVIEW": 0}
    for item in checklist:
        status_counts[item.status] = status_counts.get(item.status, 0) + 1

    providers = sorted({imp.llm_provider_used for imp in all_impacts if imp.llm_provider_used})
    human_review_flags = sum(1 for imp in all_impacts if imp.needs_human_review)

    linked_audit_trail = []
    for item in checklist:
        if not item.audit_trail:
            continue
        linked_audit_trail.append(
            {
                "item_id": item.item_id,
                "title": item.title,
                "current_status": item.status,
                "needs_human_review": item.needs_human_review,
                "linked_clause_ids": item.linked_clause_ids,
                "audit_entries": [entry.model_dump() for entry in item.audit_trail],
            }
        )

    persisted_assessments = get_risk_assessments(tender_id)
    risk_summary = (
        rebuild_summary_from_assessments(persisted_assessments)
        if persisted_assessments
        else build_bid_risk_summary(all_impacts)
    )

    audit_events = get_audit_events(tender_id)
    version_history = get_tender_version_history(tender_id)
    ai_cnt = sum(1 for item in checklist if item.verification_source != "HUMAN_VERIFIED")
    human_cnt = sum(1 for item in checklist if item.verification_source == "HUMAN_VERIFIED")

    return ExecutiveReportResponse(
        tender_id=tender_id,
        filename=tender["filename"],
        total_clauses=len(tender["clauses"]),
        total_checklist_items=len(checklist),
        amendments_analyzed=len(all_impacts),
        items_needing_rereview=status_counts.get("NEEDS_REREVIEW", 0),
        human_review_flags=human_review_flags,
        checklist_status_breakdown=status_counts,
        llm_providers_used=providers,
        impacts=all_impacts,
        linked_audit_trail=linked_audit_trail,
        risk_summary=risk_summary,
        audit_events=audit_events,
        version_history=version_history,
        ai_generated_count=ai_cnt,
        human_verified_count=human_cnt,
    )


@app.patch("/checklist/{tender_id}/items/{item_id}", response_model=ChecklistItem)
def review_checklist_item(
    tender_id: str,
    item_id: str,
    payload: ChecklistItemReviewRequest,
) -> ChecklistItem:
    try:
        return update_checklist_item_review(
            tender_id=tender_id,
            item_id=item_id,
            new_status=payload.status,
            reviewer_name=payload.reviewer_name,
            reviewer_note=payload.reviewer_note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/risk/{tender_id}/assessments/{change_id}", response_model=ChangeRiskAssessment)
def review_risk_assessment(
    tender_id: str,
    change_id: str,
    payload: RiskAssessmentReviewRequest,
) -> ChangeRiskAssessment:
    try:
        return update_risk_assessment_review(
            tender_id=tender_id,
            change_id=change_id,
            reviewer_name=payload.reviewer_name,
            risk_level=payload.risk_level,
            risk_score=payload.risk_score,
            needs_human_review=payload.needs_human_review,
            reviewer_note=payload.reviewer_note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/audit/{tender_id}", response_model=list[AuditEventRecord])
def list_audit_events(
    tender_id: str,
    entity_type: Optional[AuditEntityType] = Query(default=None),
) -> list[AuditEventRecord]:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")
    return get_audit_events(tender_id, entity_type=entity_type)


@app.get("/report/{tender_id}/pdf")
def download_compliance_report_pdf(tender_id: str) -> Response:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    checklist = get_checklist(tender_id)
    reports = get_amendment_reports(tender_id)
    all_impacts = [imp for rep in reports for imp in rep["impacts"]]
    persisted = get_risk_assessments(tender_id)
    risk_summary = (
        rebuild_summary_from_assessments(persisted)
        if persisted
        else build_bid_risk_summary(all_impacts)
    )
    version_history = get_tender_version_history(tender_id)
    dep_graph = get_dependency_graph(tender_id)
    audit_events = get_audit_events(tender_id)

    try:
        pdf_bytes = generate_compliance_pdf_bytes(
            tender_id=tender_id,
            filename=tender["filename"],
            total_clauses=len(tender["clauses"]),
            impacts=all_impacts,
            checklist=checklist,
            risk_summary=risk_summary,
            version_history=version_history,
            dependency_graph=dep_graph,
            audit_events=audit_events,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to generate PDF report: {exc}") from exc

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", tender_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="compliance_report_{safe_name}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/report/{tender_id}/status")
def get_report_generation_status(tender_id: str) -> dict[str, object]:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")
    reports = get_amendment_reports(tender_id)
    checklist = get_checklist(tender_id)
    return {
        "tender_id": tender_id,
        "ready": True,
        "format": "application/pdf",
        "amendment_reports": len(reports),
        "checklist_items": len(checklist),
        "audit_events": len(get_audit_events(tender_id)),
    }


@app.get("/eval/latest")
def get_latest_evaluation() -> dict[str, object]:
    """Serve the latest CLI-generated evaluation report (never fabricates metrics)."""
    import json
    from pathlib import Path

    report_path = Path(__file__).resolve().parent / "eval" / "reports" / "latest_eval.json"
    if not report_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="No evaluation report found yet. Run: python -m eval.run_eval",
        )
    try:
        return json.loads(report_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read evaluation report: {exc}") from exc


@app.get("/risk/{tender_id}", response_model=BidRiskSummary)
def get_bid_risk(
    tender_id: str,
    category: Optional[str] = Query(default=None, description="Filter by RiskCategory"),
    level: Optional[str] = Query(default=None, description="Filter by RiskLevel"),
) -> BidRiskSummary:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    reports = get_amendment_reports(tender_id)
    all_impacts = [imp for rep in reports for imp in rep["impacts"]]
    all_persisted = get_risk_assessments(tender_id)
    summary = (
        rebuild_summary_from_assessments(all_persisted)
        if all_persisted
        else build_bid_risk_summary(all_impacts)
    )

    if category or level:
        summary.assessments = get_risk_assessments(tender_id, risk_category=category, risk_level=level)

    return summary


@app.get("/tenders/{tender_id}/versions", response_model=TenderVersionHistoryResponse)
def get_tender_version_history(tender_id: str) -> TenderVersionHistoryResponse:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    ensure_original_version_record(tender_id, tender["filename"])
    versions = get_tender_versions(tender_id)
    entries = get_clause_versions(tender_id)
    return build_version_history_response(
        tender_id=tender_id,
        filename=tender["filename"],
        original_clauses=tender["clauses"],
        versions=versions,
        clause_entries=entries,
    )


@app.get("/tenders/{tender_id}/effective", response_model=list[ConsolidatedRequirement])
def get_effective_requirements(
    tender_id: str,
    status: Optional[str] = Query(default=None, description="Filter by lineage status"),
) -> list[ConsolidatedRequirement]:
    history = get_tender_version_history(tender_id)
    items = history.consolidated_requirements
    if status:
        items = [r for r in items if r.status == status.upper()]
    return items


@app.get("/tenders/{tender_id}/graph", response_model=DependencyGraphResponse)
def get_tender_dependency_graph(
    tender_id: str,
    rebuild: bool = Query(default=False, description="Force recomputation of the dependency graph"),
) -> DependencyGraphResponse:
    tender = get_tender(tender_id)
    if tender is None:
        raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found.")

    if not rebuild:
        cached = get_dependency_graph(tender_id)
        if cached is not None:
            return cached

    reports = get_amendment_reports(tender_id)
    all_impacts = [imp for rep in reports for imp in rep["impacts"]]
    graph = build_dependency_graph(clauses=tender["clauses"], impacts=all_impacts, tender_id=tender_id)
    save_dependency_graph(tender_id, graph)
    return graph
