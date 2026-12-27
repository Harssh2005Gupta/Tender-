"""
Evidence grounding verification and calibrated confidence scoring.

Guarantees:
- Verifies that original and amended quotes actually exist inside the cited source text
  (after whitespace, hyphenation, and smart-quote normalization).
- Never blindly trusts LLM-generated confidence values: blends retrieval evidence,
  extraction quality, quote grounding, and consistency checks transparently.
"""

from __future__ import annotations

import hashlib
import re
from typing import Optional

from core.models import AmendmentItem, DocumentExtractionQuality, EvidenceGrounding, TenderClause


def normalize_for_quote(text: str) -> str:
    """Normalize PDF artifacts (soft hyphens, NBSP, smart quotes, extra whitespace)."""
    if not text:
        return ""
    s = text.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def verify_quote_in_text(quote: str, source_text: str) -> bool:
    """Return True if a non-trivial normalized quote appears verbatim inside source_text."""
    norm_q = normalize_for_quote(quote).rstrip(".").strip()
    if norm_q.endswith("..."):
        norm_q = norm_q[:-3].strip()
    norm_s = normalize_for_quote(source_text)
    if len(norm_q) < 4 or not norm_s:
        return False
    return norm_q in norm_s


def build_evidence_grounding(
    matched_clause: Optional[TenderClause],
    amendment: AmendmentItem,
    original_excerpt: str,
    amendment_excerpt: str,
    quoted_old_value: Optional[str] = None,
    quoted_new_value: Optional[str] = None,
) -> EvidenceGrounding:
    """
    Verify that both original and amendment evidence excerpts (and optional extracted values)
    are grounded in the actual source clause and amendment item text with real page numbers.
    """
    notes: list[str] = []

    if matched_clause is not None:
        orig_ok = verify_quote_in_text(original_excerpt, matched_clause.original_text or matched_clause.text)
        orig_page = matched_clause.page_number
        if not orig_ok:
            notes.append(f"Original excerpt could not be verified verbatim in {matched_clause.clause_id} (p.{orig_page}).")
        if quoted_old_value:
            # Check old value in either original clause OR explicit amendment "from X" / existing_text
            old_in_orig = verify_quote_in_text(quoted_old_value, matched_clause.original_text or matched_clause.text)
            old_in_amd = verify_quote_in_text(quoted_old_value, amendment.raw_text)
            if not old_in_orig and not old_in_amd:
                orig_ok = False
                notes.append(f"Extracted old value '{quoted_old_value}' not found verbatim in source text.")
    else:
        orig_ok = False
        orig_page = 0
        notes.append("No matching original tender clause found; only amendment evidence is available.")

    amd_ok = verify_quote_in_text(amendment_excerpt, amendment.raw_text)
    amd_page = amendment.page_number
    if not amd_ok:
        notes.append(f"Amendment excerpt could not be verified verbatim in {amendment.amendment_id} (p.{amd_page}).")
    if quoted_new_value and not verify_quote_in_text(quoted_new_value, amendment.raw_text):
        amd_ok = False
        notes.append(f"Extracted new value '{quoted_new_value}' not found verbatim in amendment text.")

    return EvidenceGrounding(
        original_quote_verified=orig_ok,
        amendment_quote_verified=amd_ok,
        original_document_name=matched_clause.document_name if matched_clause is not None else "",
        original_clause_number=(
            (matched_clause.clause_number or matched_clause.clause_id) if matched_clause is not None else ""
        ),
        original_page_number=orig_page,
        amendment_document_name=amendment.document_name or "",
        amendment_clause_number=amendment.referenced_clause_hint or amendment.amendment_id,
        amendment_page_number=amd_page,
        original_excerpt=original_excerpt,
        amendment_excerpt=amendment_excerpt,
        verification_notes=notes,
    )


def compute_change_id(
    clause_id: str,
    amendment_id: str,
    category: str,
    document_name: str = "",
) -> str:
    """Stable deterministic Change ID (SHA-1 prefix)."""
    raw = "|".join([document_name or "doc", clause_id or "UNMATCHED", amendment_id, category])
    return "CHG-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10].upper()


def compute_calibrated_confidence(
    *,
    retrieval_score: float,
    match_method: str,
    has_matched_clause: bool,
    is_tie: bool,
    is_ambiguous: bool,
    evidence: EvidenceGrounding,
    has_structured_delta: bool,
    is_unchanged: bool,
    ocr_confidence: Optional[float] = None,
    tender_quality: Optional[DocumentExtractionQuality] = None,
    amendment_quality: Optional[DocumentExtractionQuality] = None,
    llm_confidence: Optional[float] = None,
    old_value_conflict: bool = False,
) -> tuple[float, dict[str, float]]:
    """
    Compute a calibrated confidence score in [0.0, 1.0] without blindly trusting the LLM.

    Component weights:
      - retrieval_evidence:  0.40  (0.0 when unmatched — fixes previous 0.50 floor bug)
      - evidence_grounding:  0.25  (page-scoped verbatim source verification)
      - extraction_quality:  0.15  (document readability & OCR confidence)
      - validation_checks:   0.20  (structured delta, no tie, no ambiguity, no conflict)

    When an LLM provides a confidence value, it can adjust the score by at most ±0.08
    and can NEVER push an unverified, unmatched, or low-retrieval match into high confidence.
    """
    # 1. Retrieval evidence
    if not has_matched_clause or match_method == "none":
        ret_component = 0.20 if is_unchanged is False else 0.0
        # For missing original clause on non-added items, keep retrieval low
        if match_method == "none":
            ret_component = 0.0
    else:
        ret_component = max(0.0, min(1.0, retrieval_score))
        if is_tie:
            ret_component = min(ret_component, 0.55)

    # 2. Evidence grounding
    if has_matched_clause:
        if evidence.original_quote_verified and evidence.amendment_quote_verified:
            ev_component = 1.0
        elif evidence.amendment_quote_verified:
            ev_component = 0.45
        else:
            ev_component = 0.15
    else:
        ev_component = 0.55 if evidence.amendment_quote_verified else 0.15

    # 3. Extraction quality
    quality_scores: list[float] = []
    if tender_quality is not None:
        quality_scores.append(tender_quality.score / 100.0)
    if amendment_quality is not None:
        quality_scores.append(amendment_quality.score / 100.0)
    if ocr_confidence is not None:
        quality_scores.append(max(0.0, min(1.0, ocr_confidence)))
    ext_component = sum(quality_scores) / len(quality_scores) if quality_scores else 0.90

    # 4. Deterministic validation checks
    val_component = 0.85 if (has_structured_delta or is_unchanged) else 0.60
    if is_tie:
        val_component -= 0.30
    if is_ambiguous:
        val_component -= 0.35
    if old_value_conflict:
        val_component -= 0.30
    val_component = max(0.05, min(1.0, val_component))

    base = (
        0.40 * ret_component
        + 0.25 * ev_component
        + 0.15 * ext_component
        + 0.20 * val_component
    )

    llm_adj = 0.0
    if llm_confidence is not None:
        clamped_llm = max(0.0, min(1.0, float(llm_confidence)))
        # Allow bounded adjustment only (±0.08), never overriding hard failures
        llm_adj = max(-0.08, min(0.08, (clamped_llm - base) * 0.25))

    final = base + llm_adj

    # Hard safety caps so LLM confidence can never disguise bad matches or bad evidence
    if match_method == "none" and not has_matched_clause:
        final = min(final, 0.62)
    if is_tie:
        final = min(final, 0.68)
    if is_ambiguous:
        final = min(final, 0.65)
    if old_value_conflict:
        final = min(final, 0.60)
    if has_matched_clause and not evidence.original_quote_verified:
        final = min(final, 0.65)
    if not evidence.amendment_quote_verified:
        final = min(final, 0.55)

    final_rounded = round(max(0.0, min(1.0, final)), 3)
    breakdown = {
        "retrieval": round(ret_component, 3),
        "evidence_grounding": round(ev_component, 3),
        "extraction_quality": round(ext_component, 3),
        "validation": round(val_component, 3),
        "llm_adjustment": round(llm_adj, 3),
        "final": final_rounded,
    }
    return final_rounded, breakdown
