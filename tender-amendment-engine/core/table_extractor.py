"""
Structured table extraction and classification for government tender PDFs and corrigenda.

Uses PyMuPDF's native `page.find_tables()` detector to preserve row-by-row structure
(never flattening cells into unstructured paragraphs) and classifies tables into:
- financial (EMD, turnover, PBG, fees, net worth, BOQ/pricing)
- technical (specifications, RTE, standards, capacity, performance parameters)
- eligibility (qualification criteria, experience, certifications, financial years)
- deadline (submission dates, bid opening, pre-bid meeting, validity schedule)
- amendment_matrix (corrigendum tables mapping Existing vs. Revised text)
- general
"""

from __future__ import annotations

import logging
import re
from typing import Optional

import pymupdf

from core.models import ExtractedTable, TableCategory

logger = logging.getLogger(__name__)

_CATEGORY_KEYWORDS: dict[TableCategory, tuple[str, ...]] = {
    "amendment_matrix": (
        "as per rfp",
        "as per tender",
        "existing clause",
        "existing provision",
        "original clause",
        "revised clause",
        "revised provision",
        "amended text",
        "read as",
        "for (original)",
        "existing text",
    ),
    "deadline": (
        "deadline",
        "last date",
        "submission date",
        "bid opening",
        "pre-bid",
        "pre bid",
        "key dates",
        "schedule of",
        "important dates",
        "closing date",
        "due date",
        "validity period",
        "bid validity",
        "timeline",
        "milestone",
    ),
    "financial": (
        "turnover",
        "net worth",
        "emd",
        "earnest money",
        "pbg",
        "performance bank guarantee",
        "bid security",
        "tender fee",
        "processing fee",
        "inr",
        "crore",
        "lakh",
        "rupees",
        "usd",
        "amount",
        "liquidated damages",
        "price",
        "boq",
        "cost",
        "financial",
    ),
    "eligibility": (
        "eligibility",
        "qualification",
        "experience",
        "similar work",
        "commissioned",
        "past performance",
        "average annual",
        "financial year",
        "bidder shall",
        "minimum requirement",
        "pre-qualification",
        "pq criteria",
        "evaluation criteria",
    ),
    "technical": (
        "specification",
        "parameter",
        "efficiency",
        "rte",
        "capacity",
        "voltage",
        "frequency",
        "iec",
        "iso",
        "ieee",
        "standard",
        "warranty",
        "grid-forming",
        "gfm",
        "cycle life",
        "temperature",
        "technical",
        "rated",
        "compliance",
    ),
}

_EXISTING_COL_PATTERNS = (
    "existing",
    "original",
    "as per rfp",
    "as per tender",
    "as per nit",
    "for",
    "earlier",
    "prior",
    "current",
    "present",
)

_REVISED_COL_PATTERNS = (
    "revised",
    "amended",
    "read as",
    "modified",
    "corrigendum",
    "updated",
    "new provision",
    "new text",
    "changed to",
)

_CLAUSE_COL_PATTERNS = (
    "clause",
    "section",
    "ref",
    "para",
    "page",
    "rfp ref",
    "tender ref",
    "item",
    "sr.",
    "sl.",
    "s.no",
)


def _clean_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\u00a0", " ")
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def classify_table(headers: list[str], rows: list[list[str]], context_heading: str = "") -> TableCategory:
    """Classify an extracted table by domain category using weighted keyword scoring."""
    header_blob = " ".join(headers).lower()
    body_blob = " ".join(" ".join(r) for r in rows[:15]).lower()
    context_blob = (context_heading or "").lower()

    # Fast check: explicit Existing vs. Revised columns indicate a corrigendum matrix
    has_existing = any(p in header_blob for p in ("existing", "original", "as per rfp", "as per tender", "as per nit"))
    has_revised = any(p in header_blob for p in ("revised", "amended", "read as", "modified", "updated"))
    if has_existing and has_revised:
        return "amendment_matrix"

    scores: dict[TableCategory, float] = {}
    for category, keywords in _CATEGORY_KEYWORDS.items():
        score = 0.0
        for kw in keywords:
            if kw in header_blob:
                score += 3.0
            if kw in context_blob:
                score += 2.0
            if kw in body_blob:
                score += 1.0
        scores[category] = score

    best_cat, best_score = max(scores.items(), key=lambda item: item[1])
    if best_score < 2.0:
        return "general"
    return best_cat


def format_table_markdown(headers: list[str], rows: list[list[str]]) -> str:
    """Render headers and rows into a compact, readable Markdown table."""
    if not headers and not rows:
        return ""
    col_count = max(len(headers), *(len(r) for r in rows)) if rows else len(headers)
    if col_count == 0:
        return ""

    norm_headers = headers + [""] * (col_count - len(headers))
    if not any(norm_headers):
        norm_headers = [f"Col {i + 1}" for i in range(col_count)]

    def esc(cell: str) -> str:
        return cell.replace("|", "\\|").strip()

    lines = [
        "| " + " | ".join(esc(h) for h in norm_headers) + " |",
        "| " + " | ".join("---" for _ in range(col_count)) + " |",
    ]
    for row in rows:
        padded = row + [""] * (col_count - len(row))
        lines.append("| " + " | ".join(esc(c) for c in padded) + " |")
    return "\n".join(lines)


def detect_amendment_matrix_columns(headers: list[str]) -> tuple[Optional[int], Optional[int], Optional[int]]:
    """Return (clause_col_idx, existing_col_idx, revised_col_idx) if recognizable."""
    clause_idx: Optional[int] = None
    existing_idx: Optional[int] = None
    revised_idx: Optional[int] = None

    for idx, header in enumerate(headers):
        h = header.lower().strip()
        if existing_idx is None and any(p in h for p in _EXISTING_COL_PATTERNS):
            # Avoid misclassifying "for remarks" or single short word unless paired clearly
            if p_match_safe(h, _EXISTING_COL_PATTERNS):
                existing_idx = idx
                continue
        if revised_idx is None and any(p in h for p in _REVISED_COL_PATTERNS):
            revised_idx = idx
            continue
        if clause_idx is None and any(p in h for p in _CLAUSE_COL_PATTERNS):
            # Prefer explicit clause/section/ref over plain Sr. No.
            if any(k in h for k in ("clause", "section", "ref", "para")):
                clause_idx = idx

    # Second pass: accept generic column label if no explicit clause column was found
    if clause_idx is None:
        for idx, header in enumerate(headers):
            if idx in (existing_idx, revised_idx):
                continue
            h = header.lower().strip()
            if any(k in h for k in ("item", "subject", "particular", "description")):
                clause_idx = idx
                break

    return clause_idx, existing_idx, revised_idx


def p_match_safe(header_lower: str, patterns: tuple[str, ...]) -> bool:
    for p in patterns:
        if p == "for":
            if re.fullmatch(r"for(\s+.*)?", header_lower) and len(header_lower) <= 25:
                return True
        elif p in header_lower:
            return True
    return False


def _is_meaningful_table(headers: list[str], rows: list[list[str]]) -> bool:
    """Filter out single-cell layout boxes and empty decorative borders."""
    total_cols = max(len(headers), *(len(r) for r in rows)) if rows else len(headers)
    if total_cols < 2:
        return False
    non_empty_rows = [r for r in rows if any(c.strip() for c in r)]
    if not non_empty_rows:
        return False
    non_empty_cells = sum(1 for r in non_empty_rows for c in r if c.strip())
    return non_empty_cells >= 2


def extract_tables_from_page(
    page: pymupdf.Page,
    page_number: int,
    document_name: str = "",
    context_heading: str = "",
) -> list[ExtractedTable]:
    """
    Detect and extract structured tables from a PyMuPDF page.

    Returns an empty list cleanly if table detection fails or no real tables exist.
    """
    if not hasattr(page, "find_tables"):
        return []

    extracted: list[ExtractedTable] = []
    try:
        finder = page.find_tables()
        raw_tables = getattr(finder, "tables", None) or []
    except Exception as exc:
        logger.debug("Table detection failed on page %s: %s", page_number, exc)
        return []

    for tbl_idx, tbl in enumerate(raw_tables):
        try:
            raw_rows = tbl.extract() or []
        except Exception as exc:
            logger.debug("Table extraction failed on page %s index %s: %s", page_number, tbl_idx, exc)
            continue

        if len(raw_rows) < 2:
            continue

        cleaned = [[_clean_cell(c) for c in row] for row in raw_rows]
        cleaned = [r for r in cleaned if any(r)]
        if len(cleaned) < 2:
            continue

        headers = cleaned[0]
        rows = cleaned[1:]
        if not _is_meaningful_table(headers, rows):
            continue

        # Normalize jagged row lengths
        col_count = max(len(headers), *(len(r) for r in rows))
        headers = headers + [""] * (col_count - len(headers))
        rows = [r + [""] * (col_count - len(r)) for r in rows]

        category = classify_table(headers, rows, context_heading=context_heading)
        bbox_list: Optional[list[float]] = None
        if getattr(tbl, "bbox", None):
            bbox_list = [round(float(v), 2) for v in tbl.bbox]

        extracted.append(
            ExtractedTable(
                table_id=f"tbl-p{page_number}-{tbl_idx + 1}",
                document_name=document_name,
                page_number=page_number,
                table_index=tbl_idx,
                category=category,
                section_heading=context_heading,
                headers=headers,
                rows=rows,
                markdown_text=format_table_markdown(headers, rows),
                bbox=bbox_list,
            )
        )

    return extracted


def block_overlaps_table(
    block_bbox: tuple[float, float, float, float],
    tables: list[ExtractedTable],
    overlap_ratio: float = 0.55,
) -> bool:
    """Return True if a text block lies predominantly inside any extracted table bbox."""
    bx0, by0, bx1, by1 = block_bbox
    b_area = max((bx1 - bx0) * (by1 - by0), 1e-6)

    for tbl in tables:
        if not tbl.bbox or len(tbl.bbox) != 4:
            continue
        tx0, ty0, tx1, ty1 = tbl.bbox
        ix0 = max(bx0, tx0 - 2)
        iy0 = max(by0, ty0 - 2)
        ix1 = min(bx1, tx1 + 2)
        iy1 = min(by1, ty1 + 2)
        if ix1 <= ix0 or iy1 <= iy0:
            continue
        inter_area = (ix1 - ix0) * (iy1 - iy0)
        if (inter_area / b_area) >= overlap_ratio:
            return True
    return False
