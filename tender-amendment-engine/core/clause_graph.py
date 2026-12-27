"""
Phase 5: Cross-Clause Dependency Intelligence (Tender Clause Relationship Graph).

Builds a directed NetworkX graph over extracted tender clauses and identifies:
- Explicit clause references (REFERENCES)
- Temporal / operational / logical dependencies (DEPENDS_ON)
- Supporting hierarchy & standard fulfillment (SUPPORTS)
- Opposing polarity or conflicting quantitative rules on shared entity (CONTRADICTS)
- Conditional modifiers / exemptions / provisos (QUALIFIES)
- Proof documents / certificates / annexures supporting obligations (REQUIRES_DOCUMENTATION_FOR)

Anti-hallucination guarantee:
Does NOT invent relationships merely because two clauses share generic words
("bidder", "shall", "tender"). Every edge requires explicit structural, contextual,
or domain-entity evidence and stores its verbatim evidence excerpt, source/target
page numbers, shared entities, reason, confidence, and human-review flag.
"""

from __future__ import annotations

import hashlib
import re
from collections import deque
from typing import Optional

import networkx as nx

from core.models import (
    AmendmentImpact,
    ClauseEntities,
    ClauseGraphNode,
    ClauseRelationshipEdge,
    ClauseRelationType,
    DependencyGraphResponse,
    IndirectClauseImpact,
    TenderClause,
)
from core.semantic_diff import (
    extract_dates,
    parse_number_and_unit,
)

# Canonical procurement domain entities with targeted matching patterns
_ENTITY_PATTERNS: dict[str, re.Pattern[str]] = {
    "bid_submission_deadline": re.compile(
        r"\b(?:bid\s+submission\s+deadline|last\s+date\s+(?:and\s+time\s+)?for\s+(?:online\s+)?submission|"
        r"closing\s+date|due\s+date\s+for\s+submission|uploaded\s+on\s+or\s+before)\b",
        re.IGNORECASE,
    ),
    "bid_opening_date": re.compile(
        r"\b(?:bid\s+opening|opening\s+of\s+(?:technical\s+)?bids?|bids?\s+will\s+be\s+opened)\b",
        re.IGNORECASE,
    ),
    "bid_validity": re.compile(
        r"\b(?:bid\s+validity|bids?\s+shall\s+remain\s+valid|validity\s+of\s+(?:the\s+)?bid)\b",
        re.IGNORECASE,
    ),
    "emd": re.compile(
        r"\b(?:earnest\s+money\s+deposit|earnest\s+money|emd|bid\s+security)\b",
        re.IGNORECASE,
    ),
    "bank_guarantee": re.compile(
        r"\b(?:bank\s+guarantee|bg\s+valid|irrevocable\s+guarantee)\b",
        re.IGNORECASE,
    ),
    "pbg": re.compile(
        r"\b(?:performance\s+bank\s+guarantee|performance\s+security|pbg)\b",
        re.IGNORECASE,
    ),
    "loa": re.compile(
        r"\b(?:letter\s+of\s+award|loa|notification\s+of\s+award)\b",
        re.IGNORECASE,
    ),
    "turnover": re.compile(
        r"\b(?:annual\s+(?:financial\s+)?turnover|minimum\s+(?:average\s+)?(?:annual\s+)?turnover|turnover\s+requirement)\b",
        re.IGNORECASE,
    ),
    "net_worth": re.compile(r"\bnet\s+worth\b", re.IGNORECASE),
    "experience": re.compile(
        r"\b(?:minimum\s+experience|similar\s+work|past\s+experience|commissioned\s+at\s+least)\b",
        re.IGNORECASE,
    ),
    "grid_forming": re.compile(r"\b(?:grid[\-\s]forming|gfm)\b", re.IGNORECASE),
    "rte": re.compile(r"\b(?:round\s+trip\s+efficiency|rte)\b", re.IGNORECASE),
    "cybersecurity": re.compile(r"\b(?:cyber\s*security|iec\s*62443)\b", re.IGNORECASE),
    "iec_62619": re.compile(r"\biec\s*62619\b", re.IGNORECASE),
    "warranty": re.compile(r"\b(?:warranty|defect\s+liability)\b", re.IGNORECASE),
    "liquidated_damages": re.compile(r"\b(?:liquidated\s+damages|ld\s+clause)\b", re.IGNORECASE),
    "msme_exemption": re.compile(r"\b(?:msme|mse|startup\s+exemption|micro\s+and\s+small)\b", re.IGNORECASE),
    "price_schedule": re.compile(r"\b(?:price\s+schedule|boq|financial\s+bid|commercial\s+offer)\b", re.IGNORECASE),
    "gst_registration": re.compile(r"\bgst\s+registration\b", re.IGNORECASE),
}

_CLAUSE_REF_RE = re.compile(
    r"\b((?:Sub-?[Cc]lause|Clause|Section|Para(?:graph)?|Article|Schedule|Annexure)"
    r"\s+(?:[IVXLCDM]+|\d+(?:[.\-]\d+)*)(?:\([a-zA-Z0-9]+\))*)",
    re.IGNORECASE,
)

_REQUIREMENT_CUE_RE = re.compile(
    r"\b(?:shall|must|required\s+to|minimum|at\s+least|not\s+less\s+than|mandatory|compulsory)\b",
    re.IGNORECASE,
)

_CONDITION_CUE_RE = re.compile(
    r"\b(?:provided\s+that|subject\s+to|notwithstanding|unless|except|only\s+if|"
    r"exempted?|relaxed?|in\s+the\s+event\s+of|beyond\s+the|prior\s+to|following|within\s+\d+\s+days\s+of)\b",
    re.IGNORECASE,
)

_DOC_PROOF_RE = re.compile(
    r"\b(?:certificate|audited\s+(?:financial\s+)?statements?|ca[\-\s]certified|declaration|"
    r"affidavit|annexure|format|proof|undertaking|datasheet|test\s+report|bank\s+guarantee|"
    r"signed\s+letter|submission\s+of)\b",
    re.IGNORECASE,
)

_DEPENDENCY_TRIGGER_RE = re.compile(
    r"\b(?:beyond\s+the|from\s+the\s+(?:date|last\s+date)|after\s+the|prior\s+to|"
    r"within\s+\d+\s+(?:days?|months?|weeks?)\s+(?:of|from|after)|"
    r"reckoned\s+from|linked\s+to|in\s+accordance\s+with|as\s+per|following\s+the)\b",
    re.IGNORECASE,
)

_QUALIFY_TRIGGER_RE = re.compile(
    r"\b(?:provided\s+that|subject\s+to|notwithstanding|exempted?|relaxed?|waived?|"
    r"applicable\s+only|only\s+if|unless\s+otherwise)\b",
    re.IGNORECASE,
)

_DURATION_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:days?|months?|years?|weeks?)\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(
    r"(?:INR|Rs\.?|₹|USD|\$)\s*[\d,]+(?:\.\d+)?(?:\s*(?:Crore|Cr|Lakh|Million))?",
    re.IGNORECASE,
)


def _extract_core_identifier(label: str) -> str:
    """Extract e.g. '4.2(b)' from 'Clause 4.2(b)' or 'iii' from 'Section III - Eligibility'."""
    s = (label or "").lower().strip()
    s = re.sub(
        r"^(?:sub-?clause|clause|section|para(?:graph)?|article|schedule|annexure)\s+",
        "",
        s,
    )
    return re.split(r"\s+[-–—:]\s+", s, maxsplit=1)[0].strip()


def _excerpt(text: str, limit: int = 180) -> str:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    return clean if len(clean) <= limit else clean[: limit - 3].rstrip() + "..."


def _edge_id(src: str, dst: str, rel: str) -> str:
    raw = f"{src}|{rel}|{dst}"
    return "REL-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10].upper()


def _split_sentences(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return []
    return [s.strip() for s in re.split(r"(?<=[.;])\s+", clean) if s.strip()]


def extract_clause_entities(clause: TenderClause) -> ClauseEntities:
    """Extract procurement domain entities, obligations, conditions, refs, and values."""
    blob = f"{clause.clause_id} {clause.title} {clause.section_heading}\n{clause.text}"
    self_core = _extract_core_identifier(clause.clause_id)

    entities = [name for name, pat in _ENTITY_PATTERNS.items() if pat.search(blob)]

    refs: list[str] = []
    for m in _CLAUSE_REF_RE.finditer(clause.text or ""):
        ref_str = re.sub(r"\s+", " ", m.group(1).strip())
        ref_core = _extract_core_identifier(ref_str)
        if ref_core and ref_core != self_core and ref_str not in refs:
            refs.append(ref_str)

    sentences = _split_sentences(clause.text)
    requirements = [_excerpt(s, 140) for s in sentences if _REQUIREMENT_CUE_RE.search(s)][:4]
    conditions = [_excerpt(s, 140) for s in sentences if _CONDITION_CUE_RE.search(s)][:4]

    amounts = list(dict.fromkeys(m.group(0).strip() for m in _AMOUNT_RE.finditer(clause.text or "")))[:5]
    durations = list(dict.fromkeys(m.group(0).strip() for m in _DURATION_RE.finditer(clause.text or "")))[:5]
    dates = extract_dates(clause.text or "")[:5]

    return ClauseEntities(
        clause_id=clause.clause_id,
        entities=entities,
        requirements=requirements,
        conditions=conditions,
        referenced_clauses=refs,
        amounts=amounts,
        durations=durations,
        dates=dates,
    )


def _sentence_with_cue(text: str, pattern: re.Pattern[str]) -> str:
    for s in _split_sentences(text):
        if pattern.search(s):
            return _excerpt(s, 180)
    return _excerpt(text, 180)


def _primary_entity_owner(
    clauses: list[TenderClause],
    entities_map: dict[str, ClauseEntities],
) -> dict[str, str]:
    """
    Identify the canonical defining clause for each domain entity (preferring clauses
    whose title/heading names the entity directly).
    """
    owners: dict[str, str] = {}
    for ent, pat in _ENTITY_PATTERNS.items():
        # Prefer explicit title/heading match
        for c in clauses:
            header = f"{c.clause_id} {c.title} {c.section_heading}"
            if pat.search(header):
                owners[ent] = c.clause_id
                break
        if ent not in owners:
            for c in clauses:
                if ent in entities_map[c.clause_id].entities:
                    owners[ent] = c.clause_id
                    break
    return owners


def _extract_entity_value(clause: TenderClause, entity: str) -> tuple[Optional[float], Optional[str], Optional[str]]:
    """Extract numeric/unit value or polarity specifically for an entity inside a clause."""
    for s in _split_sentences(clause.text):
        if _ENTITY_PATTERNS[entity].search(s):
            low = s.lower()
            if entity == "grid_forming":
                if "mandatory" in low and "not mandatory" not in low:
                    return 1.0, "polarity", "mandatory"
                if "optional" in low or "preferred" in low or "not mandatory" in low:
                    return 0.0, "polarity", "optional/preferred"
            num, unit, norm = parse_number_and_unit(s)
            if norm is not None and unit:
                return norm, unit.lower(), f"{num:g} {unit}"
    return None, None, None


def extract_clause_relationships(
    clauses: list[TenderClause],
    entities_map: Optional[dict[str, ClauseEntities]] = None,
) -> list[ClauseRelationshipEdge]:
    """
    Extract contextual, evidence-backed relationships between tender clauses.
    Never creates edges purely from generic word overlap.
    """
    if not clauses:
        return []

    ent_map = entities_map or {c.clause_id: extract_clause_entities(c) for c in clauses}
    by_id = {c.clause_id: c for c in clauses}
    by_core: dict[str, TenderClause] = {}
    for c in clauses:
        core = _extract_core_identifier(c.clause_id)
        if core and core not in by_core:
            by_core[core] = c

    owners = _primary_entity_owner(clauses, ent_map)
    edges: dict[tuple[str, str, str], ClauseRelationshipEdge] = {}

    def add_edge(
        src: TenderClause,
        dst: TenderClause,
        rel: ClauseRelationType,
        reason: str,
        evidence: str,
        shared: list[str],
        confidence: float,
        method: str,
    ) -> None:
        if src.clause_id == dst.clause_id:
            return
        key = (src.clause_id, dst.clause_id, rel)
        if key in edges and edges[key].confidence >= confidence:
            return
        conf = round(max(0.0, min(1.0, confidence)), 3)
        edges[key] = ClauseRelationshipEdge(
            edge_id=_edge_id(src.clause_id, dst.clause_id, rel),
            source_clause_id=src.clause_id,
            target_clause_id=dst.clause_id,
            relationship_type=rel,
            reason=reason,
            evidence_excerpt=evidence,
            source_page=src.page_number,
            target_page=dst.page_number,
            shared_entities=sorted(set(shared)),
            confidence=conf,
            needs_human_review=conf < 0.75 or rel == "CONTRADICTS",
            detection_method=method,
        )

    for src in clauses:
        src_ent = ent_map[src.clause_id]

        # 1. REFERENCES: explicit clause/section/annexure citations in text
        for ref in src_ent.referenced_clauses:
            ref_core = _extract_core_identifier(ref)
            dst = by_core.get(ref_core)
            if dst is None:
                # Try matching Annexure letters inside clause_id/title
                m_ann = re.search(r"annexure\s+([a-z0-9]+)", ref, re.IGNORECASE)
                if m_ann:
                    letter = m_ann.group(1).lower()
                    dst = next(
                        (c for c in clauses if f"annexure {letter}" in c.clause_id.lower()),
                        None,
                    )
            if dst is not None and dst.clause_id != src.clause_id:
                add_edge(
                    src,
                    dst,
                    "REFERENCES",
                    f"{src.clause_id} explicitly cites {dst.clause_id}.",
                    _sentence_with_cue(src.text, re.compile(re.escape(ref), re.IGNORECASE)),
                    [ref],
                    0.94,
                    "explicit_reference",
                )

        # 2. SUPPORTS: subclause hierarchical relationship
        if src.parent_clause_id and src.parent_clause_id in by_id:
            parent = by_id[src.parent_clause_id]
            add_edge(
                src,
                parent,
                "SUPPORTS",
                f"{src.clause_id} is a sub-clause supporting parent clause {parent.clause_id}.",
                _excerpt(src.text, 160),
                [],
                0.88,
                "clause_hierarchy",
            )

        # 3. DEPENDS_ON: explicit temporal / operational dependency pointing to entity owner
        if _DEPENDENCY_TRIGGER_RE.search(src.text):
            ev = _sentence_with_cue(src.text, _DEPENDENCY_TRIGGER_RE)
            for ent in src_ent.entities:
                owner_id = owners.get(ent)
                if not owner_id or owner_id == src.clause_id:
                    continue
                # Confirm the trigger sentence itself actually mentions the target entity
                if not _ENTITY_PATTERNS[ent].search(ev):
                    continue
                dst = by_id[owner_id]
                add_edge(
                    src,
                    dst,
                    "DEPENDS_ON",
                    f"{src.clause_id} depends on {ent.replace('_', ' ')} defined in {dst.clause_id}.",
                    ev,
                    [ent],
                    0.86,
                    "contextual_dependency",
                )

        # 4. REQUIRES_DOCUMENTATION_FOR: proof document / certificate supporting a requirement
        if _DOC_PROOF_RE.search(src.text):
            ev = _sentence_with_cue(src.text, _DOC_PROOF_RE)
            for ent in src_ent.entities:
                owner_id = owners.get(ent)
                if not owner_id or owner_id == src.clause_id:
                    continue
                if ent in ("gst_registration",):
                    continue
                if not _ENTITY_PATTERNS[ent].search(ev):
                    continue
                # Require explicit proof cue rather than bare mention
                has_explicit_proof = bool(
                    re.search(
                        r"\b(?:certificate|audited|statement|proof|bank\s+guarantee|declaration|annexure|format|datasheet|report)\b",
                        ev,
                        re.IGNORECASE,
                    )
                )
                if not has_explicit_proof:
                    continue
                dst = by_id[owner_id]
                add_edge(
                    src,
                    dst,
                    "REQUIRES_DOCUMENTATION_FOR",
                    f"{src.clause_id} specifies documentation/evidence supporting {ent.replace('_', ' ')} in {dst.clause_id}.",
                    ev,
                    [ent],
                    0.82 if ("proving" in ev.lower() or "certif" in ev.lower() or "annexure" in ev.lower() or "statement" in ev.lower()) else 0.70,
                    "documentation_link",
                )

        # 5. QUALIFIES: proviso / exemption / conditional modifier scoping another clause
        if _QUALIFY_TRIGGER_RE.search(src.text):
            ev = _sentence_with_cue(src.text, _QUALIFY_TRIGGER_RE)
            for ent in src_ent.entities:
                owner_id = owners.get(ent)
                if not owner_id or owner_id == src.clause_id:
                    continue
                if not _ENTITY_PATTERNS[ent].search(ev) and not (
                    "msme_exemption" in src_ent.entities and ent in ("emd", "turnover", "experience")
                ):
                    continue
                dst = by_id[owner_id]
                add_edge(
                    src,
                    dst,
                    "QUALIFIES",
                    f"{src.clause_id} adds a condition, exception, or exemption qualifying {dst.clause_id} ({ent.replace('_', ' ')}).",
                    ev,
                    [ent],
                    0.80 if _ENTITY_PATTERNS[ent].search(ev) else 0.68,
                    "contextual_qualifier",
                )

    # 6. CONTRADICTS: opposing polarity or conflicting numeric values on the same explicit entity
    check_entities = ("bid_validity", "emd", "pbg", "turnover", "net_worth", "grid_forming", "rte")
    for ent in check_entities:
        holders = [c for c in clauses if ent in ent_map[c.clause_id].entities]
        for i in range(len(holders)):
            for j in range(i + 1, len(holders)):
                ca, cb = holders[i], holders[j]
                va, ua, la = _extract_entity_value(ca, ent)
                vb, ub, lb = _extract_entity_value(cb, ent)
                if va is None or vb is None or ua is None or ub is None:
                    continue
                if ua != ub:
                    continue
                # Avoid flagging EMD amount vs. EMD validity days (units checked above)
                if abs(va - vb) > 1e-6:
                    # Only flag contradiction if both clauses are authoritative statements of the same parameter
                    label = ent.replace("_", " ")
                    add_edge(
                        ca,
                        cb,
                        "CONTRADICTS",
                        f"Potential contradiction on {label}: {ca.clause_id} states '{la}' while {cb.clause_id} states '{lb}'.",
                        f"{ca.clause_id}: {la}  vs.  {cb.clause_id}: {lb}",
                        [ent],
                        0.86,
                        "value_contradiction",
                    )

    return sorted(edges.values(), key=lambda e: (-e.confidence, e.source_clause_id, e.target_clause_id))


def build_dependency_graph(
    clauses: list[TenderClause],
    impacts: Optional[list[AmendmentImpact]] = None,
    tender_id: str = "",
    max_hops: int = 2,
) -> DependencyGraphResponse:
    """
    Build a NetworkX directed dependency graph of tender clauses and propagate
    DIRECT / INDIRECT amendment impacts up to `max_hops`.
    """
    entities_map = {c.clause_id: extract_clause_entities(c) for c in clauses}
    edges = extract_clause_relationships(clauses, entities_map=entities_map)

    g = nx.DiGraph()
    for c in clauses:
        ent = entities_map[c.clause_id]
        g.add_node(
            c.clause_id,
            title=c.title,
            section_heading=c.section_heading,
            page_number=c.page_number,
            entities=ent.entities,
            requirements=ent.requirements,
            conditions=ent.conditions,
        )

    for e in edges:
        g.add_edge(
            e.source_clause_id,
            e.target_clause_id,
            edge_id=e.edge_id,
            relationship_type=e.relationship_type,
            reason=e.reason,
            evidence_excerpt=e.evidence_excerpt,
            source_page=e.source_page,
            target_page=e.target_page,
            shared_entities=e.shared_entities,
            confidence=e.confidence,
            needs_human_review=e.needs_human_review,
        )

    # Mark direct impacts (ignoring unchanged clauses so no spurious cascades happen)
    direct_info: dict[str, AmendmentImpact] = {}
    for imp in impacts or []:
        if imp.is_unchanged:
            continue
        cid = imp.original_clause_ref.clause_id
        if cid in g.nodes:
            direct_info[cid] = imp

    # BFS propagation to connected dependent/referencing clauses
    indirect_map: dict[str, IndirectClauseImpact] = {}
    queue: deque[tuple[str, str, str, int, float]] = deque()
    for cid, imp in direct_info.items():
        queue.append((cid, cid, imp.amendment_ref.amendment_id, 0, 1.0))

    while queue:
        current, root_cid, amd_id, depth, path_conf = queue.popleft()
        if depth >= max_hops:
            continue

        # Incoming edges: neighbor -> current (neighbor DEPENDS_ON / REFERENCES / QUALIFIES / REQUIRES_DOCUMENTATION_FOR current)
        for neighbor in g.predecessors(current):
            if neighbor in direct_info:
                continue
            edata = g.get_edge_data(neighbor, current)
            if not edata:
                continue
            rel = edata["relationship_type"]
            hop = depth + 1
            prop_conf = round(path_conf * float(edata["confidence"]) * (0.85 if hop > 1 else 1.0), 3)
            reason = (
                f"Indirectly affected by amendment to {root_cid} because "
                f"{neighbor} {rel.lower().replace('_', ' ')} {current}."
            )
            if neighbor not in indirect_map or prop_conf > indirect_map[neighbor].confidence:
                indirect_map[neighbor] = IndirectClauseImpact(
                    affected_clause_id=neighbor,
                    source_amended_clause_id=root_cid,
                    amendment_id=amd_id,
                    relationship_type=rel,
                    via_clause_id=current,
                    hop_distance=hop,
                    reason=reason,
                    evidence_excerpt=edata["evidence_excerpt"],
                    source_page=edata["source_page"],
                    target_page=edata["target_page"],
                    confidence=prop_conf,
                    needs_human_review=bool(prop_conf < 0.75 or hop >= 2 or rel == "CONTRADICTS"),
                )
                queue.append((neighbor, root_cid, amd_id, hop, prop_conf))

        # Outgoing CONTRADICTS edges propagate symmetrically
        for neighbor in g.successors(current):
            if neighbor in direct_info:
                continue
            edata = g.get_edge_data(current, neighbor)
            if not edata or edata["relationship_type"] != "CONTRADICTS":
                continue
            hop = depth + 1
            prop_conf = round(path_conf * float(edata["confidence"]) * 0.9, 3)
            if neighbor not in indirect_map or prop_conf > indirect_map[neighbor].confidence:
                indirect_map[neighbor] = IndirectClauseImpact(
                    affected_clause_id=neighbor,
                    source_amended_clause_id=root_cid,
                    amendment_id=amd_id,
                    relationship_type="CONTRADICTS",
                    via_clause_id=current,
                    hop_distance=hop,
                    reason=(
                        f"Indirectly impacted: amendment to {root_cid} touches a clause "
                        f"with a detected contradiction against {neighbor}."
                    ),
                    evidence_excerpt=edata["evidence_excerpt"],
                    source_page=edata["source_page"],
                    target_page=edata["target_page"],
                    confidence=prop_conf,
                    needs_human_review=True,
                )

    nodes: list[ClauseGraphNode] = []
    for c in clauses:
        ent = entities_map[c.clause_id]
        deg = int(g.degree(c.clause_id))
        if c.clause_id in direct_info:
            imp = direct_info[c.clause_id]
            nodes.append(
                ClauseGraphNode(
                    clause_id=c.clause_id,
                    title=c.title,
                    section_heading=c.section_heading,
                    page_number=c.page_number,
                    impact_type="DIRECT",
                    change_category=imp.change_category,
                    risk_level=imp.risk_assessment.risk_level if imp.risk_assessment else None,
                    hop_distance=0,
                    amended_by=imp.amendment_ref.amendment_id,
                    impact_reason=imp.delta_summary,
                    entities=ent.entities,
                    requirements=ent.requirements,
                    conditions=ent.conditions,
                    degree=deg,
                )
            )
        elif c.clause_id in indirect_map:
            ind = indirect_map[c.clause_id]
            nodes.append(
                ClauseGraphNode(
                    clause_id=c.clause_id,
                    title=c.title,
                    section_heading=c.section_heading,
                    page_number=c.page_number,
                    impact_type="INDIRECT",
                    hop_distance=ind.hop_distance,
                    amended_by=ind.amendment_id,
                    via_clause_id=ind.via_clause_id,
                    impact_reason=ind.reason,
                    entities=ent.entities,
                    requirements=ent.requirements,
                    conditions=ent.conditions,
                    degree=deg,
                )
            )
        else:
            nodes.append(
                ClauseGraphNode(
                    clause_id=c.clause_id,
                    title=c.title,
                    section_heading=c.section_heading,
                    page_number=c.page_number,
                    impact_type="NONE",
                    entities=ent.entities,
                    requirements=ent.requirements,
                    conditions=ent.conditions,
                    degree=deg,
                )
            )

    rel_counts: dict[str, int] = {}
    for e in edges:
        rel_counts[e.relationship_type] = rel_counts.get(e.relationship_type, 0) + 1

    indirect_list = sorted(indirect_map.values(), key=lambda x: (x.hop_distance, -x.confidence))

    return DependencyGraphResponse(
        tender_id=tender_id,
        graph_engine=f"networkx-{nx.__version__}",
        total_nodes=len(nodes),
        total_edges=len(edges),
        direct_impacts_count=len(direct_info),
        indirect_impacts_count=len(indirect_list),
        contradictions_count=rel_counts.get("CONTRADICTS", 0),
        uncertain_edges_count=sum(1 for e in edges if e.needs_human_review),
        nodes=nodes,
        edges=edges,
        indirect_impacts=indirect_list,
        relationship_counts=rel_counts,
    )
