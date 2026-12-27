"""
Phase 6: Evidence-Grounded Compliance PDF Report Generator.

Uses PyMuPDF's native `Story` + `DocumentWriter` HTML-to-PDF layout engine
(zero extra dependencies) to generate crisp, paginated, downloadable PDF reports
strictly from actual stored analysis data — never fabricating content.

Clearly distinguishes AI-generated interpretations from human-verified decisions.
"""

from __future__ import annotations

import html
import io
from datetime import datetime, timezone
from typing import Optional

import pymupdf

from core.models import (
    AmendmentImpact,
    AuditEventRecord,
    BidRiskSummary,
    ChecklistItem,
    DependencyGraphResponse,
    TenderVersionHistoryResponse,
)


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def _badge_html(text: str, bg: str = "#e2e8f0", fg: str = "#0f172a") -> str:
    return (
        f'<span style="background-color:{bg};color:{fg};padding:1px 5px;'
        f'font-size:7.5pt;font-weight:bold;">{_esc(text)}</span>'
    )


def build_compliance_report_html(
    *,
    tender_id: str,
    filename: str,
    total_clauses: int,
    impacts: list[AmendmentImpact],
    checklist: list[ChecklistItem],
    risk_summary: Optional[BidRiskSummary] = None,
    version_history: Optional[TenderVersionHistoryResponse] = None,
    dependency_graph: Optional[DependencyGraphResponse] = None,
    audit_events: Optional[list[AuditEventRecord]] = None,
    generated_at: Optional[str] = None,
) -> str:
    """Build clean, escaped, paginated HTML covering all required compliance report sections."""
    ts = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    human_verified_items = sum(1 for c in checklist if c.verification_source == "HUMAN_VERIFIED" and c.status == "VERIFIED")
    ai_only_items = sum(1 for c in checklist if c.verification_source != "HUMAN_VERIFIED")
    pending_review_impacts = [i for i in impacts if i.needs_human_review]

    # 1. Tender Overview & Header
    parts: list[str] = [
        """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body { font-family: Helvetica, Arial, sans-serif; font-size: 9pt; color: #1e293b; line-height: 1.38; }
  h1 { font-size: 16pt; color: #0f172a; margin: 0 0 4pt 0; border-bottom: 2px solid #0f766e; padding-bottom: 4pt; }
  h2 { font-size: 11.5pt; color: #0f766e; margin: 14pt 0 5pt 0; border-bottom: 1px solid #cbd5e1; padding-bottom: 2pt; }
  h3 { font-size: 9.5pt; color: #0f172a; margin: 8pt 0 3pt 0; }
  p { margin: 3pt 0; }
  table { width: 100%; border-collapse: collapse; margin: 5pt 0 8pt 0; font-size: 7.8pt; }
  th { background-color: #f1f5f9; color: #0f172a; text-align: left; padding: 4pt 5pt; border: 0.5pt solid #cbd5e1; font-weight: bold; }
  td { padding: 4pt 5pt; border: 0.5pt solid #cbd5e1; vertical-align: top; }
  .box { background-color: #f8fafc; border: 0.6pt solid #cbd5e1; padding: 6pt 8pt; margin: 6pt 0; }
  .warn { background-color: #fffbeb; border: 0.6pt solid #f59e0b; padding: 6pt 8pt; margin: 6pt 0; }
  .muted { color: #64748b; font-size: 7.8pt; }
  .small { font-size: 7.5pt; }
</style>
</head>
<body>
""",
        f"<h1>Tender Amendment Compliance &amp; Risk Report</h1>",
        f'<p class="muted">Generated: {_esc(ts)} | Tender ID: <b>{_esc(tender_id)}</b> | Source: <b>{_esc(filename)}</b></p>',
        '<div class="warn"><b>Provenance &amp; Advisory Notice:</b> This report clearly separates '
        f'{_badge_html("AI-GENERATED ANALYSIS", "#e0f2fe", "#0c4a6e")} from '
        f'{_badge_html("HUMAN-VERIFIED", "#dcfce7", "#14532d")}. '
        "AI outputs are advisory only and never constitute final legal or eligibility determinations. "
        "Missing or unverified evidence is never treated as proof of compliance.</div>",
        # Section 1: Tender Overview
        "<h2>1. Tender Overview</h2>",
        "<table><tr><th>Field</th><th>Value</th></tr>"
        f"<tr><td>Tender ID</td><td>{_esc(tender_id)}</td></tr>"
        f"<tr><td>Primary Document</td><td>{_esc(filename)}</td></tr>"
        f"<tr><td>Clauses Extracted</td><td>{total_clauses}</td></tr>"
        f"<tr><td>Total Document Versions</td><td>{version_history.total_versions if version_history else 1}</td></tr>"
        f"<tr><td>Amendments Analyzed</td><td>{len(impacts)}</td></tr>"
        f"<tr><td>Compliance Checklist Items</td><td>{len(checklist)} ({human_verified_items} Human-Verified, {ai_only_items} AI-Generated / Pending Human Review)</td></tr>"
        "</table>",
    ]

    # Section 2: Executive Summary
    overall_score = risk_summary.overall_score if risk_summary else 0
    overall_level = risk_summary.overall_level if risk_summary else "LOW"
    crit_high = risk_summary.critical_high_count if risk_summary else 0
    parts.append("<h2>2. Executive Summary</h2>")
    parts.append(
        '<div class="box">'
        f"<p><b>Overall Bid Risk Score:</b> {overall_score}/100 ({_esc(overall_level)})</p>"
        f"<p><b>Critical &amp; High-Risk Changes:</b> {crit_high} of {len(impacts)}</p>"
        f"<p><b>Items Flagged for Human Review:</b> {len(pending_review_impacts)}</p>"
        f"<p><b>Cross-Clause Indirect Impacts:</b> {dependency_graph.indirect_impacts_count if dependency_graph else 0}</p>"
        f'<p class="muted">{_esc(risk_summary.scoring_explanation if risk_summary else "No risk summary computed yet.")}</p>'
        "</div>"
    )

    # Section 3: Amendment History
    parts.append("<h2>3. Amendment &amp; Version History</h2>")
    if version_history and version_history.versions:
        parts.append(
            "<table><tr><th>Version</th><th>Filename</th><th>Amendment Date</th>"
            "<th>Uploaded</th><th>Status</th><th>Changes</th></tr>"
        )
        for v in version_history.versions:
            parts.append(
                f"<tr><td><b>{_esc(v.version_label)}</b></td><td>{_esc(v.filename)}</td>"
                f"<td>{_esc(v.amendment_date or 'Missing / Undated')}</td>"
                f"<td>{_esc(v.upload_date[:19].replace('T', ' '))}</td>"
                f"<td>{_esc(v.processing_status)}</td><td>{v.changes_count}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append('<p class="muted">No corrigendum versions recorded yet.</p>')

    # Section 4: Detected Changes
    parts.append("<h2>4. Detected Changes (AI-Generated Analysis)</h2>")
    if impacts:
        parts.append(
            "<table><tr><th>ID</th><th>Category</th><th>Clause</th>"
            "<th>Old → New</th><th>Direction</th><th>Conf.</th><th>Provenance</th></tr>"
        )
        for imp in impacts:
            ov = imp.old_value or imp.old_date or "—"
            nv = imp.new_value or imp.new_date or "—"
            parts.append(
                f"<tr><td>{_esc(imp.change_id or imp.amendment_ref.amendment_id)}</td>"
                f"<td>{_esc(imp.change_category)}</td>"
                f"<td>{_esc(imp.original_clause_ref.clause_id)}</td>"
                f"<td>{_esc(ov)} → <b>{_esc(nv)}</b><br/><span class='small'>{_esc(imp.delta_summary)}</span></td>"
                f"<td>{_esc(imp.change_direction)}</td>"
                f"<td>{int(round(imp.confidence_score * 100))}%</td>"
                f"<td>{_badge_html(imp.verification_source, '#e0f2fe', '#0c4a6e')}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append('<p class="muted">No amendment changes detected.</p>')

    # Section 5: Risk Assessment
    parts.append("<h2>5. Risk Assessment</h2>")
    if risk_summary and risk_summary.assessments:
        parts.append(f"<p><b>Level Distribution:</b> {_esc(risk_summary.distribution_by_level)}</p>")
        parts.append(
            "<table><tr><th>Clause</th><th>Category</th><th>Level / Score</th>"
            "<th>Reason</th><th>Recommended Action</th><th>Review</th></tr>"
        )
        for a in risk_summary.assessments:
            parts.append(
                f"<tr><td>{_esc(a.clause_id)}</td><td>{_esc(a.risk_category)}</td>"
                f"<td><b>{_esc(a.risk_level)} ({a.risk_score})</b></td>"
                f"<td>{_esc(a.reason)}</td><td>{_esc(a.recommended_action)}</td>"
                f"<td>{'REQUIRED' if a.needs_human_review else 'Standard'}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append('<p class="muted">No risk assessments recorded.</p>')

    # Sections 6-8: Domain Impacts
    parts.append("<h2>6. Eligibility Impact</h2>")
    parts.append(f"<p>{_esc(risk_summary.eligibility_impact_summary if risk_summary else 'No eligibility impact recorded.')}</p>")

    parts.append("<h2>7. Financial Impact</h2>")
    parts.append(f"<p>{_esc(risk_summary.financial_impact_summary if risk_summary else 'No financial impact recorded.')}</p>")

    parts.append("<h2>8. Technical Impact</h2>")
    parts.append(f"<p>{_esc(risk_summary.technical_impact_summary if risk_summary else 'No technical impact recorded.')}</p>")

    # Section 9: Compliance Action Checklist
    parts.append("<h2>9. Compliance Action Checklist</h2>")
    if checklist:
        parts.append(
            "<table><tr><th>Item</th><th>Status</th><th>Linked Clause</th>"
            "<th>Source</th><th>Reviewer / Note / Timestamp</th></tr>"
        )
        for item in checklist:
            badge_bg = "#dcfce7" if item.verification_source == "HUMAN_VERIFIED" else "#e0f2fe"
            badge_fg = "#14532d" if item.verification_source == "HUMAN_VERIFIED" else "#0c4a6e"
            rev_info = (
                f"<b>{_esc(item.reviewer_name)}</b> ({_esc((item.last_reviewed_at or '')[:19].replace('T', ' '))})<br/>"
                f"{_esc(item.reviewer_note or '')}"
                if item.reviewer_name
                else '<span class="muted">Pending human verification</span>'
            )
            parts.append(
                f"<tr><td><b>{_esc(item.item_id)}</b>: {_esc(item.title)}</td>"
                f"<td><b>{_esc(item.status)}</b></td>"
                f"<td>{_esc(', '.join(item.linked_clause_ids))}</td>"
                f"<td>{_badge_html(item.verification_source, badge_bg, badge_fg)}</td>"
                f"<td>{rev_info}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append('<p class="muted">No checklist items available.</p>')

    # Section 10: Human Review Requirements
    parts.append("<h2>10. Human Review Requirements</h2>")
    review_rows = [
        f"<tr><td>{_esc(i.change_id or i.amendment_ref.amendment_id)}</td>"
        f"<td>{_esc(i.original_clause_ref.clause_id)}</td>"
        f"<td>{_esc(i.review_reason or 'Requires reviewer confirmation.')}</td></tr>"
        for i in pending_review_impacts
    ]
    if review_rows:
        parts.append("<table><tr><th>Change ID</th><th>Clause</th><th>Reason Flagged</th></tr>" + "".join(review_rows) + "</table>")
    else:
        parts.append('<p class="muted">No open automated review flags; final human sign-off on PENDING checklist items is still required.</p>')

    # Section 11: Source Evidence & Page References
    parts.append("<h2>11. Source Evidence &amp; Page References</h2>")
    if impacts:
        parts.append(
            "<table><tr><th>Original Reference</th><th>Original Excerpt</th>"
            "<th>Amendment Reference</th><th>Amendment Excerpt</th><th>Verified</th></tr>"
        )
        for imp in impacts:
            ev = imp.evidence_details
            orig_doc = ev.original_document_name if ev and ev.original_document_name else filename
            orig_cl = ev.original_clause_number if ev and ev.original_clause_number else imp.original_clause_ref.clause_id
            orig_pg = ev.original_page_number if ev else imp.original_clause_ref.page_number
            amd_doc = ev.amendment_document_name if ev and ev.amendment_document_name else "Corrigendum"
            amd_cl = ev.amendment_clause_number if ev and ev.amendment_clause_number else imp.amendment_ref.amendment_id
            amd_pg = ev.amendment_page_number if ev else imp.amendment_ref.page_number
            orig_ex = ev.original_excerpt if ev and ev.original_excerpt else imp.original_clause_ref.excerpt
            amd_ex = ev.amendment_excerpt if ev and ev.amendment_excerpt else imp.amendment_ref.excerpt
            parts.append(
                f"<tr><td><b>{_esc(orig_doc)}</b><br/>Clause: {_esc(orig_cl)}<br/>Page: {orig_pg}</td>"
                f"<td>{_esc(orig_ex)}</td>"
                f"<td><b>{_esc(amd_doc)}</b><br/>Clause: {_esc(amd_cl)}<br/>Page: {amd_pg}</td>"
                f"<td>{_esc(amd_ex)}</td>"
                f"<td>{'YES' if imp.evidence_verified else 'PARTIAL / NO'}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append('<p class="muted">No source evidence entries recorded.</p>')

    # Section 12: Audit History
    if audit_events:
        parts.append("<h2>12. Audit History</h2>")
        parts.append(
            "<table><tr><th>Timestamp</th><th>Entity</th><th>Action</th>"
            "<th>Previous → New</th><th>Actor</th><th>Source</th><th>Note</th></tr>"
        )
        for e in audit_events[:50]:
            parts.append(
                f"<tr><td>{_esc(e.timestamp[:19].replace('T', ' '))}</td>"
                f"<td>{_esc(e.entity_type)}:{_esc(e.entity_id)}</td>"
                f"<td>{_esc(e.action)}</td>"
                f"<td>{_esc(e.previous_value or '—')} → {_esc(e.new_value or '—')}</td>"
                f"<td>{_esc(e.actor)}</td>"
                f"<td>{_esc(e.verification_source)}</td>"
                f"<td>{_esc(e.note or '')}</td></tr>"
            )
        parts.append("</table>")

    parts.append("</body></html>")
    return "".join(parts)


def generate_compliance_pdf_bytes(
    *,
    tender_id: str,
    filename: str,
    total_clauses: int,
    impacts: list[AmendmentImpact],
    checklist: list[ChecklistItem],
    risk_summary: Optional[BidRiskSummary] = None,
    version_history: Optional[TenderVersionHistoryResponse] = None,
    dependency_graph: Optional[DependencyGraphResponse] = None,
    audit_events: Optional[list[AuditEventRecord]] = None,
) -> bytes:
    """Render the full evidence-grounded compliance report into valid PDF bytes via PyMuPDF Story."""
    html_doc = build_compliance_report_html(
        tender_id=tender_id,
        filename=filename,
        total_clauses=total_clauses,
        impacts=impacts,
        checklist=checklist,
        risk_summary=risk_summary,
        version_history=version_history,
        dependency_graph=dependency_graph,
        audit_events=audit_events,
    )

    story = pymupdf.Story(html=html_doc)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (32, 34, -32, -36)

    more = 1
    page_guard = 0
    while more and page_guard < 100:
        page_guard += 1
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()

    pdf_bytes = buf.getvalue()
    if not pdf_bytes.startswith(b"%PDF-"):
        raise RuntimeError("PDF generation produced invalid output.")
    return pdf_bytes
