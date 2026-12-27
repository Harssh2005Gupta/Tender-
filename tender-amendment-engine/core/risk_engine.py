"""
AI-Powered Bid Risk Intelligence Engine (Phase 3).

Translates semantic amendment impacts into explainable, auditable bid risk assessments:
- 7 risk categories: ELIGIBILITY_RISK, FINANCIAL_RISK, TECHNICAL_RISK, DEADLINE_RISK,
  DOCUMENTATION_RISK, CONTRACTUAL_RISK, OPERATIONAL_RISK.
- 4 risk levels: CRITICAL (75-100), HIGH (50-74), MEDIUM (25-49), LOW (0-24).
- Explainable multi-factor scoring (requirement type, change severity, mandatory vs. optional,
  financial impact, eligibility impact, deadline proximity, confidence/evidence uncertainty).

Safety principles:
- NEVER makes final legal or eligibility determinations.
- NEVER treats missing or unverified evidence as proof of compliance.
- ALWAYS flags ambiguous, conflicting, or unverified amendments for human review.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from core.models import (
    AmendmentImpact,
    BidRiskSummary,
    ChangeRiskAssessment,
    RiskCategory,
    RiskFactorBreakdown,
    RiskLevel,
)
from core.semantic_diff import parse_date_obj

ADVISORY_DISCLAIMER = (
    "Advisory risk assessment only. Does not constitute a legal opinion or final "
    "eligibility determination. Missing or unverified evidence is never treated as "
    "proof of compliance."
)

# Base impact weight per risk category (0-100 scale before multipliers)
_CATEGORY_BASE_WEIGHT: dict[RiskCategory, float] = {
    "ELIGIBILITY_RISK": 66.0,
    "FINANCIAL_RISK": 62.0,
    "DEADLINE_RISK": 58.0,
    "TECHNICAL_RISK": 56.0,
    "CONTRACTUAL_RISK": 50.0,
    "OPERATIONAL_RISK": 44.0,
    "DOCUMENTATION_RISK": 36.0,
}

# Direction/severity score (0-100 scale)
_DIRECTION_SEVERITY: dict[str, float] = {
    "STRICTER": 88.0,
    "INCREASED": 78.0,
    "SHORTENED": 85.0,
    "ADDED": 70.0,
    "SHIFTED": 68.0,
    "REPLACED": 60.0,
    "REMOVED": 42.0,
    "EXTENDED": 45.0,
    "DECREASED": 36.0,
    "RELAXED": 28.0,
    "CLARIFIED": 24.0,
    "UNKNOWN": 55.0,
    "UNCHANGED": 4.0,
}

_ALL_CATEGORIES: tuple[RiskCategory, ...] = (
    "ELIGIBILITY_RISK",
    "FINANCIAL_RISK",
    "TECHNICAL_RISK",
    "DEADLINE_RISK",
    "DOCUMENTATION_RISK",
    "CONTRACTUAL_RISK",
    "OPERATIONAL_RISK",
)

_ALL_LEVELS: tuple[RiskLevel, ...] = ("CRITICAL", "HIGH", "MEDIUM", "LOW")


def score_to_level(score: int) -> RiskLevel:
    if score >= 75:
        return "CRITICAL"
    if score >= 50:
        return "HIGH"
    if score >= 25:
        return "MEDIUM"
    return "LOW"


def classify_risk_category(impact: AmendmentImpact) -> RiskCategory:
    """Map semantic change category + obligation keywords to one of the 7 bid risk categories."""
    cat = impact.change_category
    blob = " ".join(
        [
            impact.changed_parameter or "",
            impact.original_clause_ref.clause_id or "",
            impact.new_requirement or "",
            impact.delta_summary or "",
        ]
    ).lower()

    # Keyword overrides for categories not captured directly by ChangeCategory
    if any(
        k in blob
        for k in (
            "arbitration",
            "indemnity",
            "penalty",
            "termination",
            "force majeure",
            "jurisdiction",
            "dispute",
            "liability",
            "governing law",
            "contractual",
            "warranty",
            "defect liability",
            "liquidated damages",
        )
    ):
        if cat not in ("DEADLINE_CHANGE", "FINANCIAL_CHANGE"):
            return "CONTRACTUAL_RISK"

    if any(
        k in blob
        for k in (
            "annexure",
            "format",
            "declaration",
            "affidavit",
            "certificate",
            "notarized",
            "self-declaration",
            "board resolution",
            "power of attorney",
            "document",
            "form ",
            "gst registration",
        )
    ):
        if not any(k in blob for k in ("turnover", "net worth", "experience", "similar work", "projects")):
            return "DOCUMENTATION_RISK"

    if any(
        k in blob
        for k in (
            "delivery",
            "commissioning",
            "mobilization",
            "site",
            "logistics",
            "maintenance",
            "o&m",
            "operation",
            "manpower",
            "staffing",
            "sla",
            "uptime",
            "response time",
            "support",
        )
    ):
        if cat not in ("TECHNICAL_CHANGE", "DEADLINE_CHANGE"):
            return "OPERATIONAL_RISK"

    # Direct semantic category mapping
    if cat == "DEADLINE_CHANGE":
        return "DEADLINE_RISK"
    if cat == "ELIGIBILITY_CHANGE":
        return "ELIGIBILITY_RISK"
    if cat == "FINANCIAL_CHANGE":
        return "FINANCIAL_RISK"
    if cat == "TECHNICAL_CHANGE":
        return "TECHNICAL_RISK"

    # Fallback domain inspection for MODIFIED/ADDED/DELETED/REPLACED/NUMERICAL_CHANGE
    if any(k in blob for k in ("experience", "project", "similar work", "turnover", "net worth", "eligib", "qualif")):
        return "ELIGIBILITY_RISK"
    if any(k in blob for k in ("emd", "earnest money", "pbg", "bank guarantee", "bid validity", "fee", "price", "inr", "crore", "lakh", "payment", "cost")):
        return "FINANCIAL_RISK"
    if any(k in blob for k in ("deadline", "submission date", "closing date", "bid opening", "schedule", "timeline")):
        return "DEADLINE_RISK"
    if any(k in blob for k in ("rte", "efficiency", "gfm", "grid-forming", "iec", "iso", "technical", "spec", "battery", "inverter", "cybersecurity")):
        return "TECHNICAL_RISK"
    if any(k in blob for k in ("agreement", "contract", "clause", "obligation", "terms")):
        return "CONTRACTUAL_RISK"

    return "DOCUMENTATION_RISK"


def _compute_mandatory_score(impact: AmendmentImpact) -> tuple[float, Optional[str]]:
    blob = f"{impact.new_requirement} {impact.delta_summary}".lower()
    if any(k in blob for k in ("mandatory", "compulsory", "shall be disqualified", "rejected automatically", "must submit", "strictly")):
        return 90.0, "Mandatory compliance obligation detected."
    if any(k in blob for k in ("shall ", "must ", "minimum ", "required")):
        return 68.0, "Binding tender obligation ('shall'/'must'/'minimum')."
    if any(k in blob for k in ("optional", "preferred", "may ", "desirable", "for information", "informational")):
        return 25.0, "Optional, preferred, or informational wording."
    return 45.0, None


def _compute_financial_impact_score(impact: AmendmentImpact, risk_cat: RiskCategory) -> tuple[float, Optional[str]]:
    blob = f"{impact.new_requirement} {impact.changed_parameter or ''}".lower()
    is_financial_ctx = risk_cat == "FINANCIAL_RISK" or any(
        k in blob for k in ("emd", "pbg", "bank guarantee", "turnover", "net worth", "fee", "liquidated damages", "bid validity", "inr", "crore", "lakh")
    )
    if not is_financial_ctx:
        return 10.0, None

    old_n = impact.old_numerical_value
    new_n = impact.new_numerical_value
    if old_n is not None and new_n is not None and old_n > 0:
        pct = ((new_n - old_n) / old_n) * 100.0
        if pct >= 50:
            return 95.0, f"Material financial increase (+{pct:.0f}%)."
        if pct >= 20:
            return 78.0, f"Significant financial increase (+{pct:.0f}%)."
        if pct > 0:
            return 58.0, f"Moderate financial increase (+{pct:.0f}%)."
        if pct < 0:
            return 28.0, f"Financial requirement reduced ({pct:.0f}%)."

    if impact.change_direction == "ADDED":
        return 70.0, "New financial obligation added."
    if impact.change_direction == "STRICTER":
        return 80.0, "Financial terms tightened."
    if impact.change_category == "UNCHANGED":
        return 0.0, None
    return 52.0, "Financial obligation affected; quantify exact cost exposure."


def _compute_eligibility_impact_score(impact: AmendmentImpact, risk_cat: RiskCategory) -> tuple[float, Optional[str]]:
    if risk_cat != "ELIGIBILITY_RISK" and impact.change_category != "ELIGIBILITY_CHANGE":
        return 8.0, None

    if impact.change_category == "UNCHANGED":
        return 0.0, None

    old_n = impact.old_numerical_value
    new_n = impact.new_numerical_value
    fy_shifted = bool(
        impact.financial_years_old
        and impact.financial_years_new
        and impact.financial_years_old != impact.financial_years_new
    )
    if fy_shifted:
        return 74.0, "Financial-year eligibility window shifted; new audited statements required."

    if old_n is not None and new_n is not None and new_n > old_n:
        ratio = new_n / max(old_n, 1e-6)
        if ratio >= 1.5:
            return 88.0, f"Eligibility threshold tightened significantly ({old_n:g} → {new_n:g})."
        return 76.0, f"Eligibility threshold increased ({old_n:g} → {new_n:g})."

    if impact.change_direction in ("STRICTER", "INCREASED", "ADDED"):
        return 78.0, "Eligibility qualification became stricter."
    if impact.change_direction in ("RELAXED", "DECREASED", "REMOVED"):
        return 25.0, "Eligibility qualification appears relaxed; verify supporting proof."
    return 58.0, "Eligibility requirement modified; reassess bidder qualification."


def _compute_deadline_proximity_score(
    impact: AmendmentImpact,
    risk_cat: RiskCategory,
    reference_date: datetime,
) -> tuple[float, Optional[str]]:
    if risk_cat != "DEADLINE_RISK" and impact.change_category != "DEADLINE_CHANGE":
        return 5.0, None

    if impact.date_kind == "bid_opening":
        return 22.0, "Bid opening schedule changed (informational; lower risk than closing deadline)."

    direction = impact.change_direction
    base = 78.0 if direction == "SHORTENED" else (48.0 if direction == "EXTENDED" else 55.0)
    note: Optional[str] = None

    if impact.new_date:
        dt = parse_date_obj(impact.new_date)
        if dt is not None:
            ref_naive = reference_date.replace(tzinfo=None)
            days_left = (dt - ref_naive).days
            if days_left <= 0:
                base = max(base, 96.0)
                note = f"Target date ({impact.new_date}) is past or due today ({days_left} days)."
            elif days_left <= 7:
                base = max(base, 92.0)
                note = f"Deadline is imminent ({days_left} days remaining)."
            elif days_left <= 14:
                base = max(base, 80.0)
                note = f"Tight deadline window ({days_left} days remaining)."
            elif days_left <= 30:
                base = max(base, 62.0)
                note = f"Moderate deadline buffer ({days_left} days remaining)."
            else:
                note = f"Submission window has {days_left} days remaining."

    if direction == "SHORTENED":
        note = f"Deadline shortened! {note or ''}".strip()
    elif direction == "EXTENDED" and not note:
        note = "Deadline extended; update calendar and verify cascading validity dates."

    return base, note


def _build_reason_impact_action(
    impact: AmendmentImpact,
    risk_cat: RiskCategory,
    level: RiskLevel,
) -> tuple[str, str, str]:
    param = impact.changed_parameter or impact.original_clause_ref.clause_id or "Requirement"
    old_v = impact.old_value or impact.old_date
    new_v = impact.new_value or impact.new_date

    if impact.is_unchanged:
        return (
            f"No material change detected for {param}.",
            "Existing bid preparation appears unaffected, subject to standard verification.",
            "No action required; retain current compliance status.",
        )

    if old_v and new_v:
        verb = impact.change_direction.lower() if impact.change_direction not in ("UNKNOWN", "UNCHANGED") else "changed"
        reason = f"{param} {verb} ({old_v} → {new_v})."
    elif impact.financial_years_old and impact.financial_years_new and impact.financial_years_old != impact.financial_years_new:
        reason = f"Financial year window shifted from {', '.join(impact.financial_years_old)} to {', '.join(impact.financial_years_new)}."
    else:
        reason = impact.delta_summary or f"{param} was modified by the corrigendum."

    if risk_cat == "ELIGIBILITY_RISK":
        potential = (
            "Some bidders may become ineligible or require updated qualification evidence."
            if impact.change_direction in ("INCREASED", "STRICTER", "SHIFTED", "ADDED")
            else "Eligibility criteria changed; qualification status must be reconfirmed."
        )
        action = "Reassess bidder eligibility and verify supporting certificates / audited statements."
    elif risk_cat == "FINANCIAL_RISK":
        potential = "May increase bid security, cash-flow blockage, guarantee charges, or commercial pricing exposure."
        action = "Recalculate financial exposure, confirm bank guarantee / EMD amendments, and update pricing approvals."
    elif risk_cat == "TECHNICAL_RISK":
        potential = "Risk of technical disqualification or added cost if OEM specs / test certificates do not meet revised standards."
        action = "Verify OEM datasheets, test certifications, and technical compliance matrix against the amended clause."
    elif risk_cat == "DEADLINE_RISK":
        potential = (
            "High risk of late submission or automatic portal rejection if schedule is missed."
            if impact.date_kind != "bid_opening"
            else "Opening timeline shifted; downstream evaluation and validity timelines may move."
        )
        action = (
            "Update bid calendar immediately, align internal sign-off deadlines, and confirm portal cutoff."
            if impact.date_kind != "bid_opening"
            else "Record revised opening date and check whether bid validity aligns."
        )
    elif risk_cat == "DOCUMENTATION_RISK":
        potential = "Missing, outdated, or wrong-format declarations/annexures can trigger administrative rejection."
        action = "Obtain the latest annexure/format, replace outdated signed drafts, and re-verify required attachments."
    elif risk_cat == "CONTRACTUAL_RISK":
        potential = "Alters legal risk allocation, liabilities, penalties, or dispute terms during execution."
        action = "Escalate to legal/contracts team for clause review before bid submission."
    else:
        potential = "Affects project execution timeline, staffing, logistics, or post-award operational obligations."
        action = "Review delivery/O&M plan and update operational schedules and vendor commitments."

    if not impact.evidence_verified:
        potential += " Evidence is incomplete or unverified — do not assume compliance."
    if level in ("CRITICAL", "HIGH") and "Escalate" not in action:
        action = f"[Priority: {level}] {action}"

    return reason, potential, action


def assess_change_risk(
    impact: AmendmentImpact,
    reference_date: Optional[datetime] = None,
) -> ChangeRiskAssessment:
    """Produce an explainable, evidence-aware Bid Risk Assessment for a single AmendmentImpact."""
    ref_dt = reference_date or datetime.now(timezone.utc)
    risk_cat = classify_risk_category(impact)

    # 1. Compute all 7 explainable factors
    req_score = _CATEGORY_BASE_WEIGHT[risk_cat]
    sev_score = _DIRECTION_SEVERITY.get(impact.change_direction, 55.0)
    mand_score, mand_note = _compute_mandatory_score(impact)
    fin_score, fin_note = _compute_financial_impact_score(impact, risk_cat)
    elig_score, elig_note = _compute_eligibility_impact_score(impact, risk_cat)
    dead_score, dead_note = _compute_deadline_proximity_score(impact, risk_cat, ref_dt)

    # Confidence & missing-evidence uncertainty penalty (never treats missing evidence as compliance!)
    uncertainty = 0.0
    notes: list[str] = []
    if mand_note:
        notes.append(mand_note)
    if fin_note:
        notes.append(fin_note)
    if elig_note:
        notes.append(elig_note)
    if dead_note:
        notes.append(dead_note)

    if not impact.is_unchanged:
        if impact.confidence_score < 0.72:
            uncertainty += round((0.75 - impact.confidence_score) * 35.0, 1)
            notes.append(f"Detection confidence is low ({impact.confidence_score:.2f}); uncertainty penalty applied.")
        if not impact.evidence_verified:
            uncertainty += 10.0
            notes.append("Source evidence is incomplete/unverified — cannot assume compliance.")
        if impact.original_clause_ref.clause_id == "UNMATCHED / NEW":
            uncertainty += 8.0
            notes.append("No matching original clause found; human verification required.")
        if impact.needs_human_review:
            uncertainty += 5.0
            notes.append("Flagged for human review due to ambiguity, conflict, or low confidence.")
    uncertainty = min(30.0, round(uncertainty, 1))

    # Weighted composite (0..100)
    if impact.is_unchanged:
        raw_score = 5.0
        notes.append("Requirement appears unchanged; residual low review score only.")
    else:
        raw_score = (
            0.22 * req_score
            + 0.22 * sev_score
            + 0.14 * mand_score
            + 0.14 * fin_score
            + 0.14 * elig_score
            + 0.14 * dead_score
            + uncertainty
        )
        # Ensure high-impact eligibility tightening (e.g. min experience 2 -> 3) reliably surfaces as HIGH
        if risk_cat == "ELIGIBILITY_RISK" and elig_score >= 74.0:
            raw_score = max(raw_score, 58.0)
        # Ensure bid_opening informational updates don't spuriously become CRITICAL
        if impact.date_kind == "bid_opening":
            raw_score = min(raw_score, 46.0)
        # Ensure large financial jumps or imminent shortened deadlines surface as HIGH/CRITICAL
        if risk_cat == "FINANCIAL_RISK" and fin_score >= 90.0:
            raw_score = max(raw_score, 72.0)
        if risk_cat == "DEADLINE_RISK" and impact.change_direction == "SHORTENED":
            raw_score = max(raw_score, 76.0)
        if impact.change_category == "ADDED" and mand_score >= 80.0:
            raw_score = max(raw_score, 55.0)
        if impact.change_category == "CLARIFIED" and sev_score <= 30.0 and not impact.needs_human_review:
            raw_score = min(raw_score, 34.0)

    final_score = int(round(max(0.0, min(100.0, raw_score))))
    level = score_to_level(final_score)

    # Human review escalation rule:
    # Ambiguous, unverified, conflicting, unmatched, OR HIGH/CRITICAL eligibility/contractual changes
    needs_review = bool(
        impact.needs_human_review
        or (not impact.is_unchanged and not impact.evidence_verified)
        or (risk_cat in ("ELIGIBILITY_RISK", "CONTRACTUAL_RISK") and level in ("HIGH", "CRITICAL"))
        or (level == "CRITICAL")
    )
    review_reason = impact.review_reason
    if needs_review and not review_reason:
        if level == "CRITICAL":
            review_reason = "CRITICAL bid risk requires mandatory human sign-off."
        elif risk_cat == "ELIGIBILITY_RISK":
            review_reason = "Eligibility risk must be reviewed by a qualified bid manager (system never makes eligibility decisions)."
        elif risk_cat == "CONTRACTUAL_RISK":
            review_reason = "Contractual change requires legal/contracts review."
        elif not impact.evidence_verified:
            review_reason = "Evidence could not be fully verified against source documents."

    reason, potential_impact, recommended_action = _build_reason_impact_action(impact, risk_cat, level)

    explanation = (
        f"Score {final_score}/100 ({level}) = 0.22×req({req_score:.0f}) + "
        f"0.22×severity({sev_score:.0f}) + 0.14×mandatory({mand_score:.0f}) + "
        f"0.14×financial({fin_score:.0f}) + 0.14×eligibility({elig_score:.0f}) + "
        f"0.14×deadline({dead_score:.0f}) + uncertainty({uncertainty:.1f})."
    )
    if impact.is_unchanged:
        explanation = f"Score {final_score}/100 (LOW): clause appears unchanged with no material risk impact."

    breakdown = RiskFactorBreakdown(
        requirement_type_score=round(req_score, 1),
        change_severity_score=round(sev_score, 1),
        mandatory_impact_score=round(mand_score, 1),
        financial_impact_score=round(fin_score, 1),
        eligibility_impact_score=round(elig_score, 1),
        deadline_proximity_score=round(dead_score, 1),
        uncertainty_penalty=uncertainty,
        notes=notes,
    )

    return ChangeRiskAssessment(
        change_id=impact.change_id or impact.amendment_ref.amendment_id,
        amendment_id=impact.amendment_ref.amendment_id,
        clause_id=impact.original_clause_ref.clause_id,
        risk_category=risk_cat,
        risk_level=level,
        risk_score=final_score,
        reason=reason,
        potential_impact=potential_impact,
        recommended_action=recommended_action,
        needs_human_review=needs_review,
        review_reason=review_reason,
        factor_breakdown=breakdown,
        scoring_explanation=explanation,
        disclaimer=ADVISORY_DISCLAIMER,
    )


def _summarize_domain(assessments: list[ChangeRiskAssessment], category: RiskCategory, label: str) -> str:
    relevant = [a for a in assessments if a.risk_category == category]
    if not relevant:
        return f"No {label.lower()} changes detected in this corrigendum."
    top = max(relevant, key=lambda a: a.risk_score)
    high_cnt = sum(1 for a in relevant if a.risk_level in ("CRITICAL", "HIGH"))
    return (
        f"{len(relevant)} {label.lower()} change(s) ({high_cnt} high/critical). "
        f"Highest: {top.clause_id} ({top.risk_level}, {top.risk_score}/100) — {top.reason}"
    )


def rebuild_summary_from_assessments(
    assessments: list[ChangeRiskAssessment],
) -> BidRiskSummary:
    """
    Aggregate persisted ChangeRiskAssessment records (including any human review
    overrides to risk_level, risk_score, or needs_human_review) into an up-to-date
    BidRiskSummary.
    """
    if not assessments:
        return build_bid_risk_summary([])

    dist_level: dict[str, int] = {lvl: 0 for lvl in _ALL_LEVELS}
    dist_cat: dict[str, int] = {cat: 0 for cat in _ALL_CATEGORIES}
    for a in assessments:
        dist_level[a.risk_level] = dist_level.get(a.risk_level, 0) + 1
        dist_cat[a.risk_category] = dist_cat.get(a.risk_category, 0) + 1

    scores_desc = sorted((a.risk_score for a in assessments), reverse=True)
    peak = float(scores_desc[0])
    top3 = scores_desc[:3]
    top3_mean = sum(top3) / len(top3)
    pending_reviews = sum(1 for a in assessments if a.needs_human_review)
    review_component = min(100.0, pending_reviews * 18.0)

    overall_raw = 0.50 * peak + 0.35 * top3_mean + 0.15 * review_component
    overall_score = int(round(max(0.0, min(100.0, overall_raw))))
    overall_level = score_to_level(overall_score)
    crit_high = dist_level["CRITICAL"] + dist_level["HIGH"]

    actions = [
        {
            "change_id": a.change_id,
            "clause_id": a.clause_id,
            "risk_level": a.risk_level,
            "risk_category": a.risk_category,
            "action": a.recommended_action,
        }
        for a in sorted(assessments, key=lambda x: x.risk_score, reverse=True)
        if a.risk_score >= 25
    ][:8]

    formula_explanation = (
        f"Overall Bid Risk {overall_score}/100 ({overall_level}) = "
        f"0.50 × peak_change_risk({peak:.0f}) + 0.35 × top3_average({top3_mean:.1f}) + "
        f"0.15 × human_review_exposure({review_component:.0f}; {pending_reviews} pending). "
        f"Peak-weighted so a single CRITICAL change is never diluted by minor clarifications."
    )

    return BidRiskSummary(
        overall_score=overall_score,
        overall_level=overall_level,
        total_changes=len(assessments),
        distribution_by_level=dist_level,
        distribution_by_category=dist_cat,
        critical_high_count=crit_high,
        pending_human_reviews=pending_reviews,
        financial_impact_summary=_summarize_domain(assessments, "FINANCIAL_RISK", "Financial"),
        eligibility_impact_summary=_summarize_domain(assessments, "ELIGIBILITY_RISK", "Eligibility"),
        technical_impact_summary=_summarize_domain(assessments, "TECHNICAL_RISK", "Technical"),
        recommended_actions=actions,
        scoring_explanation=formula_explanation,
        score_formula_breakdown={
            "peak_score": round(peak, 1),
            "top3_mean": round(top3_mean, 1),
            "review_uncertainty": round(review_component, 1),
            "overall": float(overall_score),
        },
        disclaimer=ADVISORY_DISCLAIMER,
        assessments=sorted(assessments, key=lambda x: x.risk_score, reverse=True),
    )


def build_bid_risk_summary(
    impacts: list[AmendmentImpact],
    reference_date: Optional[datetime] = None,
) -> BidRiskSummary:
    """
    Aggregate per-change risk assessments into an overall 0-100 Bid Risk Intelligence Summary.

    Overall formula (prevents one CRITICAL disqualifier from being diluted by LOW clarifications):
      overall = 0.50 * peak_score + 0.35 * mean(top_3_scores) + 0.15 * min(100, pending_reviews * 18)
    """
    if not impacts:
        return BidRiskSummary(
            overall_score=0,
            overall_level="LOW",
            total_changes=0,
            distribution_by_level={lvl: 0 for lvl in _ALL_LEVELS},
            distribution_by_category={cat: 0 for cat in _ALL_CATEGORIES},
            critical_high_count=0,
            pending_human_reviews=0,
            financial_impact_summary="No amendments analyzed yet.",
            eligibility_impact_summary="No amendments analyzed yet.",
            technical_impact_summary="No amendments analyzed yet.",
            recommended_actions=[],
            scoring_explanation="No amendment impacts detected; baseline risk score is 0/100.",
            score_formula_breakdown={"peak_score": 0.0, "top3_mean": 0.0, "review_uncertainty": 0.0, "overall": 0.0},
            disclaimer=ADVISORY_DISCLAIMER,
            assessments=[],
        )

    assessments: list[ChangeRiskAssessment] = []
    for imp in impacts:
        if imp.risk_assessment is not None:
            assessments.append(imp.risk_assessment)
        else:
            assessment = assess_change_risk(imp, reference_date=reference_date)
            imp.risk_assessment = assessment
            assessments.append(assessment)

    return rebuild_summary_from_assessments(assessments)
