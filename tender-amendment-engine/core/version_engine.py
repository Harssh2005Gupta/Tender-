"""
Phase 4: Multi-Amendment and Tender Version Intelligence Engine.

Tracks Original Tender (v0) + sequential Corrigenda (v1, v2, v3, ...) and builds:
- Effective-clause snapshots so each new amendment compares against the *previous
  effective requirement* (not blindly against the original tender).
- Cumulative lineage classification per clause:
  EFFECTIVE | SUPERSEDED | REPEATED | REVERTED | CONFLICT | UNRESOLVED | UNCHANGED
- Consolidated latest-effective requirements view preserving full history.

Conservative precedence rule:
NEVER blindly assume the most recently uploaded PDF overrides every previous
requirement. Weighs explicit supersession language, parsed amendment dates,
missing-date warnings, out-of-order uploads, clause references, and human-review status.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Optional

from core.models import (
    AmendmentImpact,
    ClauseVersionEntry,
    ConsolidatedRequirement,
    LineageStatus,
    TenderClause,
    TenderVersionHistoryResponse,
    TenderVersionRecord,
)
from core.semantic_diff import parse_date_obj

# Matches header date lines like "Date: 04 May 2026" or "Dated 15/06/2026"
_AMENDMENT_DATE_LINE_RE = re.compile(
    r"\b(?:date|dated|issued\s+on)\s*[:\-]?\s*"
    r"(\d{1,2}[\s/\-.]*(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|\d{1,2})"
    r"[\s/\-.]*\d{4})\b",
    re.IGNORECASE,
)

# Matches explicit supersession language
_SUPERSESSION_RE = re.compile(
    r"\b(?:in\s+supersession\s+of|supersedes?|superseding|replaces\s+earlier|overrides?)"
    r"(?:\s+(?:the\s+)?(?:corrigendum|amendment|addendum)\s*(?:no\.?\s*)?([IVXLCDM]+|\d+))?",
    re.IGNORECASE,
)

# Matches explicit revert / restore language
_REVERT_RE = re.compile(
    r"\b(?:reinstated?|restored?|reverted?\s+back|status\s+quo\s+ante|stands?\s+as\s+per\s+original)\b",
    re.IGNORECASE,
)


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data or b"").hexdigest()


def extract_amendment_metadata(text: str) -> dict[str, object]:
    """
    Extract amendment date, normalized ISO date, and explicit supersession metadata
    from the raw text of a corrigendum PDF.
    """
    head = (text or "")[:2000]
    amendment_date: Optional[str] = None
    amendment_date_iso: Optional[str] = None

    m_date = _AMENDMENT_DATE_LINE_RE.search(head)
    if m_date:
        raw_date = m_date.group(1).strip()
        amendment_date = raw_date
        dt = parse_date_obj(raw_date)
        if dt is not None:
            amendment_date_iso = dt.strftime("%Y-%m-%d")

    m_sup = _SUPERSESSION_RE.search(text or "")
    has_supersession = bool(m_sup)
    supersedes_label = None
    if m_sup and m_sup.group(1):
        supersedes_label = f"Corrigendum {m_sup.group(1)}"

    return {
        "amendment_date": amendment_date,
        "amendment_date_iso": amendment_date_iso,
        "has_supersession_language": has_supersession,
        "supersedes_label": supersedes_label,
    }


def _norm_val(val: Optional[str]) -> str:
    if not val:
        return ""
    s = re.sub(r"\s+", " ", val.strip().lower()).rstrip(".")
    s = s.replace("rs.", "inr").replace("₹", "inr").replace("cr.", "crore").replace("cr", "crore")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _parse_iso(iso: Optional[str]) -> Optional[datetime]:
    if not iso:
        return None
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d")
    except ValueError:
        return None


def build_effective_clauses_snapshot(
    original_clauses: list[TenderClause],
    consolidated: list[ConsolidatedRequirement],
) -> list[TenderClause]:
    """
    Build a TenderClause list reflecting the *current effective requirement* for every
    clause, so the next corrigendum compares against prior effective values rather than
    stale original values.
    """
    eff_map = {req.clause_id: req for req in consolidated}
    snapshot: list[TenderClause] = []
    for clause in original_clauses:
        req = eff_map.get(clause.clause_id)
        if req and req.status in ("EFFECTIVE", "REVERTED", "REPEATED") and req.effective_text:
            updated = clause.model_copy(
                update={
                    "text": req.effective_text,
                    "original_text": clause.original_text or clause.text,
                }
            )
            snapshot.append(updated)
        else:
            snapshot.append(clause)
    return snapshot


def evaluate_clause_version_lineage(
    *,
    tender_id: str,
    version_record: TenderVersionRecord,
    impacts: list[AmendmentImpact],
    original_clauses: list[TenderClause],
    prior_versions: list[TenderVersionRecord],
    prior_clause_entries: list[ClauseVersionEntry],
) -> list[ClauseVersionEntry]:
    """
    Evaluate how each impact from `version_record` relates to the prior effective state:
      - REPEATED: same effective value as prior active version.
      - REVERTED: restores original tender value (or explicit revert phrasing).
      - CONFLICT: out-of-order amendment date, missing date overriding a dated change,
                  or contradictory value without explicit supersession when prior change
                  remains unresolved.
      - UNRESOLVED: ambiguous / unverified / low-confidence change (does NOT silently
                    override a verified earlier effective requirement).
      - EFFECTIVE: cleanly supersedes prior requirement (prior entry marked SUPERSEDED).

    Returns ALL updated `ClauseVersionEntry` objects (both updated prior statuses and new entries).
    """
    orig_by_id = {c.clause_id: c for c in original_clauses}
    versions_by_id = {v.version_id: v for v in prior_versions}

    # Index prior entries per clause in chronological/version order
    history_by_clause: dict[str, list[ClauseVersionEntry]] = {}
    for entry in prior_clause_entries:
        history_by_clause.setdefault(entry.clause_id, []).append(entry)
    for entries in history_by_clause.values():
        entries.sort(key=lambda e: (e.version_number, e.upload_date))

    updated_prior: list[ClauseVersionEntry] = [e.model_copy(deep=True) for e in prior_clause_entries]
    updated_prior_by_id = {e.clause_version_id: e for e in updated_prior}
    new_entries: list[ClauseVersionEntry] = []

    new_dt = _parse_iso(version_record.amendment_date_iso)

    for idx, imp in enumerate(impacts, start=1):
        clause_id = imp.original_clause_ref.clause_id
        orig_clause = orig_by_id.get(clause_id)
        prior_list = history_by_clause.get(clause_id, [])
        last_entry = prior_list[-1] if prior_list else None
        last_effective = next((e for e in reversed(prior_list) if e.is_current_effective), last_entry)

        cv_id = f"{version_record.version_id}:{imp.change_id or f'CHG-{idx}'}"
        new_val = imp.new_value or imp.new_date
        prev_val = (last_effective.new_value if last_effective else None) or imp.old_value or imp.old_date

        # Determine effective text candidate
        effective_text = imp.new_requirement or imp.delta_summary
        if orig_clause is not None and imp.old_value and new_val and imp.old_value in orig_clause.text:
            effective_text = (last_effective.effective_text if last_effective else orig_clause.text)
            if imp.old_value in effective_text:
                effective_text = effective_text.replace(imp.old_value, new_val, 1)

        has_sup = bool(
            version_record.has_supersession_language
            or _SUPERSESSION_RE.search(imp.new_requirement or "")
        )
        explicit_revert = bool(_REVERT_RE.search(imp.new_requirement or ""))

        status: LineageStatus = "EFFECTIVE"
        conflict_reason: Optional[str] = None
        is_current = True
        needs_review = bool(imp.needs_human_review)

        # Case 1: Unchanged clause
        if imp.is_unchanged:
            status = "UNCHANGED"
            is_current = False

        # Case 2: Unresolved / ambiguous / unverified / missing clause
        elif (
            clause_id == "UNMATCHED / NEW"
            or imp.confidence_score < 0.72
            or not imp.evidence_verified
        ):
            status = "UNRESOLVED"
            is_current = False
            needs_review = True
            conflict_reason = (
                imp.review_reason
                or "Amendment is ambiguous, unverified, or missing a clear clause match; does not automatically override prior effective requirement."
            )

        # Case 3: Compare against prior amendment on the same clause
        elif last_effective is not None:
            prev_ver = versions_by_id.get(last_effective.version_id)
            prev_dt = _parse_iso(prev_ver.amendment_date_iso) if prev_ver else None

            # Check repeated value
            if (
                new_val
                and last_effective.new_value
                and _norm_val(new_val) == _norm_val(last_effective.new_value)
                and not explicit_revert
            ):
                status = "REPEATED"
                is_current = True
                # Keep prior active reference superseded/repeated cleanly
                conflict_reason = f"Repeats the same value ('{new_val}') already set in {last_effective.version_label}."

            # Check revert back to original tender value
            elif orig_clause is not None and (
                explicit_revert
                or (
                    new_val
                    and last_effective.previous_value
                    and _norm_val(new_val) == _norm_val(last_effective.previous_value)
                    and len(prior_list) >= 1
                    and _norm_val(new_val) != _norm_val(last_effective.new_value)
                )
            ):
                # Revert still needs date/supersession conflict check if out of order
                if new_dt and prev_dt and new_dt < prev_dt and not has_sup:
                    status = "CONFLICT"
                    is_current = False
                    needs_review = True
                    conflict_reason = (
                        f"Reversion in {version_record.version_label} ({version_record.amendment_date}) "
                        f"is dated earlier than {last_effective.version_label} ({prev_ver.amendment_date if prev_ver else 'unknown'}) "
                        f"without explicit supersession."
                    )
                else:
                    status = "REVERTED"
                    is_current = True
                    prior_ref = updated_prior_by_id.get(last_effective.clause_version_id)
                    if prior_ref is not None:
                        prior_ref.lineage_status = "SUPERSEDED"
                        prior_ref.is_current_effective = False

            # Check chronological / missing-date conflict (NEVER blindly trust upload order!)
            elif new_dt and prev_dt and new_dt < prev_dt and not has_sup:
                status = "CONFLICT"
                is_current = False
                needs_review = True
                conflict_reason = (
                    f"Date conflict: {version_record.version_label} is dated {version_record.amendment_date}, "
                    f"which is earlier than {last_effective.version_label} ({prev_ver.amendment_date if prev_ver else 'unknown'}). "
                    f"Human review required before overriding."
                )

            elif new_dt is None and prev_dt is not None and not has_sup:
                status = "CONFLICT"
                is_current = False
                needs_review = True
                conflict_reason = (
                    f"Missing amendment date on {version_record.version_label} while {last_effective.version_label} "
                    f"is dated ({prev_ver.amendment_date if prev_ver else ''}). Cannot automatically assume precedence."
                )

            elif last_effective.lineage_status in ("UNRESOLVED", "CONFLICT") and not has_sup:
                status = "CONFLICT"
                is_current = False
                needs_review = True
                conflict_reason = (
                    f"Prior change on {clause_id} in {last_effective.version_label} is still "
                    f"{last_effective.lineage_status.lower()}; confirm which wording governs."
                )

            else:
                # Clean supersession: either newer date, both undated with later sequence, or explicit supersession
                status = "EFFECTIVE"
                is_current = True
                prior_ref = updated_prior_by_id.get(last_effective.clause_version_id)
                if prior_ref is not None:
                    prior_ref.lineage_status = "SUPERSEDED"
                    prior_ref.is_current_effective = False
                if new_dt is None and prev_dt is None and not has_sup:
                    needs_review = True
                    conflict_reason = (
                        f"Both {last_effective.version_label} and {version_record.version_label} lack amendment dates; "
                        f"ordered by upload sequence — verify dates manually."
                    )

        # Case 4: First amendment touching this clause
        else:
            if version_record.amendment_date is None:
                needs_review = True
                conflict_reason = (
                    f"Amendment date not detected on {version_record.version_label}; confirm effective date."
                )

        new_entries.append(
            ClauseVersionEntry(
                clause_version_id=cv_id,
                tender_id=tender_id,
                version_id=version_record.version_id,
                version_number=version_record.version_number,
                version_label=version_record.version_label,
                clause_id=clause_id,
                previous_clause_version_id=last_effective.clause_version_id if last_effective else None,
                change_id=imp.change_id,
                lineage_status=status,
                previous_value=prev_val,
                new_value=new_val,
                effective_text=effective_text,
                amendment_date=version_record.amendment_date,
                upload_date=version_record.upload_date,
                is_current_effective=is_current,
                conflict_reason=conflict_reason,
                needs_human_review=needs_review,
                delta_summary=imp.delta_summary,
                has_supersession_language=has_sup,
            )
        )

    return updated_prior + new_entries


def build_version_history_response(
    *,
    tender_id: str,
    filename: str,
    original_clauses: list[TenderClause],
    versions: list[TenderVersionRecord],
    clause_entries: list[ClauseVersionEntry],
) -> TenderVersionHistoryResponse:
    """Assemble full chronological timeline and consolidated latest-effective requirement view."""
    ordered_versions = sorted(versions, key=lambda v: (v.version_number, v.upload_date))
    entries_by_clause: dict[str, list[ClauseVersionEntry]] = {}
    for entry in clause_entries:
        entries_by_clause.setdefault(entry.clause_id, []).append(entry)
    for entries in entries_by_clause.values():
        entries.sort(key=lambda e: (e.version_number, e.upload_date))

    # Populate per-version change counts
    counts_by_ver: dict[str, int] = {}
    for e in clause_entries:
        counts_by_ver[e.version_id] = counts_by_ver.get(e.version_id, 0) + 1
    for v in ordered_versions:
        if v.doc_role == "amendment":
            v.changes_count = counts_by_ver.get(v.version_id, 0)

    consolidated: list[ConsolidatedRequirement] = []
    seen_ids: set[str] = set()

    for clause in original_clauses:
        seen_ids.add(clause.clause_id)
        hist = entries_by_clause.get(clause.clause_id, [])
        if not hist:
            consolidated.append(
                ConsolidatedRequirement(
                    clause_id=clause.clause_id,
                    title=clause.title,
                    section_heading=clause.section_heading,
                    original_page=clause.page_number,
                    original_text=clause.original_text or clause.text,
                    effective_text=clause.text,
                    effective_version_label="Original Tender",
                    effective_version_number=0,
                    status="UNCHANGED",
                    change_count=0,
                    needs_human_review=False,
                    history=[],
                )
            )
            continue

        # Latest active effective entry governs text/value; conflicts/unresolved surface prominently!
        active = next((e for e in reversed(hist) if e.is_current_effective), None)
        latest = hist[-1]
        has_conflict = any(e.lineage_status == "CONFLICT" for e in hist)
        has_unresolved = latest.lineage_status == "UNRESOLVED"

        if has_conflict and latest.lineage_status == "CONFLICT":
            display_status: LineageStatus = "CONFLICT"
        elif has_unresolved:
            display_status = "UNRESOLVED"
        elif active is not None:
            display_status = active.lineage_status
        else:
            display_status = latest.lineage_status

        consolidated.append(
            ConsolidatedRequirement(
                clause_id=clause.clause_id,
                title=clause.title,
                section_heading=clause.section_heading,
                original_page=clause.page_number,
                original_text=clause.original_text or clause.text,
                effective_text=active.effective_text if active else clause.text,
                effective_value=active.new_value if active else None,
                previous_value=active.previous_value if active else None,
                effective_version_label=active.version_label if active else "Original Tender",
                effective_version_number=active.version_number if active else 0,
                status=display_status,
                change_count=len([e for e in hist if e.lineage_status != "UNCHANGED"]),
                needs_human_review=any(e.needs_human_review for e in hist if e.is_current_effective or e.lineage_status in ("CONFLICT", "UNRESOLVED")),
                conflict_reason=latest.conflict_reason if latest.lineage_status in ("CONFLICT", "UNRESOLVED") else (active.conflict_reason if active else None),
                history=hist,
            )
        )

    # Also include newly added / unmatched clauses not in original tender
    for cid, hist in entries_by_clause.items():
        if cid in seen_ids:
            continue
        latest = hist[-1]
        consolidated.append(
            ConsolidatedRequirement(
                clause_id=cid,
                title="Added / Unmatched Amendment",
                section_heading="Added by Corrigendum",
                original_page=0,
                original_text="Not present in Original Tender.",
                effective_text=latest.effective_text,
                effective_value=latest.new_value,
                previous_value=None,
                effective_version_label=latest.version_label,
                effective_version_number=latest.version_number,
                status=latest.lineage_status,
                change_count=len(hist),
                needs_human_review=latest.needs_human_review,
                conflict_reason=latest.conflict_reason,
                history=hist,
            )
        )

    warnings: list[str] = []
    for v in ordered_versions:
        if v.doc_role == "amendment" and not v.amendment_date:
            warnings.append(f"{v.version_label} ({v.filename}) is missing a detectable amendment date — verify chronology manually.")
        warnings.extend(v.warnings)

    return TenderVersionHistoryResponse(
        tender_id=tender_id,
        filename=filename,
        total_versions=len(ordered_versions),
        total_corrigenda=sum(1 for v in ordered_versions if v.doc_role == "amendment"),
        conflicts_count=sum(1 for e in clause_entries if e.lineage_status == "CONFLICT"),
        unresolved_count=sum(1 for e in clause_entries if e.lineage_status == "UNRESOLVED"),
        reverted_count=sum(1 for e in clause_entries if e.lineage_status == "REVERTED"),
        repeated_count=sum(1 for e in clause_entries if e.lineage_status == "REPEATED"),
        superseded_count=sum(1 for e in clause_entries if e.lineage_status == "SUPERSEDED"),
        versions=ordered_versions,
        consolidated_requirements=consolidated,
        warnings=list(dict.fromkeys(warnings)),
    )
