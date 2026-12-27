"""
Reproducible CLI Evaluation & Benchmarking Runner (Phase 7).

Usage (from tender-amendment-engine/):
    python -m eval.run_eval --dataset eval/datasets/synthetic_benchmark.jsonl --split test --output-dir eval/reports
    python -m eval.run_eval --dataset eval/datasets/synthetic_benchmark.jsonl --split all --output-dir eval/reports

Produces:
    <output-dir>/latest_eval.json
    <output-dir>/latest_eval.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import AmendmentImpact, AmendmentItem, AmendmentRef, ClauseRef, TenderClause
from core.risk_engine import assess_change_risk
from core.semantic_diff import analyze_semantic_change
from core.verifier import build_evidence_grounding, compute_calibrated_confidence, compute_change_id
from eval.schema import (
    ConfusionMatrixData,
    EvalSample,
    EvaluationReport,
    FailureExample,
    LeakageReport,
    RetrievalMethodMetrics,
)

_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
        "in", "is", "it", "its", "of", "on", "or", "shall", "should", "that", "the",
        "this", "to", "was", "were", "will", "with", "must", "may", "all", "any",
        "hereby", "now", "also", "such", "under", "per", "clause", "section", "para",
    }
)

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "emd": ("earnest", "money", "deposit"),
    "pbg": ("performance", "bank", "guarantee"),
    "bg": ("bank", "guarantee"),
    "rte": ("round", "trip", "efficiency"),
    "gfm": ("grid", "forming"),
    "fy": ("financial", "year"),
}


def _tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", (text or "").lower())
    out: list[str] = []
    for tok in raw:
        if len(tok) <= 1 or tok in _STOP_WORDS:
            continue
        out.append(tok)
        if tok in _SYNONYMS:
            out.extend(_SYNONYMS[tok])
    return out


def _norm_text(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).rstrip(".")


def _core_id(label: str) -> str:
    s = re.sub(r"^(?:sub-?clause|clause|section|para(?:graph)?|article|schedule|annexure)\s+", "", (label or "").lower().strip())
    return re.split(r"\s+[-–—:]\s+", s, maxsplit=1)[0].strip()


def load_eval_dataset(path: Path) -> list[EvalSample]:
    samples: list[EvalSample] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        data = json.loads(stripped)
        try:
            samples.append(EvalSample.model_validate(data))
        except Exception as exc:
            raise ValueError(f"Invalid sample at {path}:{lineno}: {exc}") from exc
    return samples


def check_data_leakage(samples: list[EvalSample]) -> LeakageReport:
    """Detect duplicate IDs or identical examples leaking across train/dev/test splits."""
    id_counts = Counter(s.sample_id for s in samples)
    dup_ids = sorted(k for k, v in id_counts.items() if v > 1)

    amd_splits: dict[str, set[str]] = {}
    pair_splits: dict[tuple[str, str], set[str]] = {}

    for s in samples:
        anorm = _norm_text(s.amendment_clause_text)
        onorm = _norm_text(s.original_clause_text)
        amd_splits.setdefault(anorm, set()).add(s.split)
        pair_splits.setdefault((onorm, anorm), set()).add(s.split)

    amd_overlaps = sorted(k[:80] for k, sp in amd_splits.items() if len(sp) > 1 and len(k) >= 12)
    pair_overlaps = sorted(f"{a[:40]} | {b[:40]}" for (a, b), sp in pair_splits.items() if len(sp) > 1)

    passed = not dup_ids and not amd_overlaps and not pair_overlaps
    return LeakageReport(
        passed=passed,
        duplicate_sample_ids=dup_ids,
        cross_split_amendment_overlaps=amd_overlaps,
        cross_split_pair_overlaps=pair_overlaps,
    )


def _bm25_scores(query: str, corpus_texts: list[str]) -> tuple[np.ndarray, str]:
    tokenized = [_tokenize(t) for t in corpus_texts]
    q_toks = _tokenize(query)
    if not corpus_texts:
        return np.zeros(0, dtype=np.float32), "empty"

    try:
        from rank_bm25 import BM25Okapi

        bm = BM25Okapi(tokenized)
        return np.asarray(bm.get_scores(q_toks), dtype=np.float32), "rank_bm25.BM25Okapi"
    except Exception:
        # Pure-Python BM25Okapi baseline (exact formula, zero extra deps)
        n = len(tokenized)
        doc_lens = [len(d) for d in tokenized]
        avgdl = (sum(doc_lens) / n) if n else 1.0
        df: Counter[str] = Counter()
        for d in tokenized:
            for term in set(d):
                df[term] += 1
        k1, b = 1.5, 0.75
        scores = np.zeros(n, dtype=np.float32)
        for i, doc in enumerate(tokenized):
            tf = Counter(doc)
            dl = doc_lens[i] or 1
            s = 0.0
            for t in q_toks:
                if tf[t] == 0:
                    continue
                idf = math.log(((n - df[t] + 0.5) / (df[t] + 0.5)) + 1.0)
                denom = tf[t] + k1 * (1.0 - b + b * (dl / max(avgdl, 1e-6)))
                s += idf * ((tf[t] * (k1 + 1.0)) / max(denom, 1e-6))
            scores[i] = s
        return scores, "pure_python_bm25_okapi"


def _hashed_vec(text: str, dim: int = 1024) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    toks = _tokenize(text)
    feats = list(toks) + [f"{toks[i]}_{toks[i+1]}" for i in range(max(0, len(toks) - 1))]
    for w in toks:
        if len(w) >= 4:
            for i in range(len(w) - 2):
                feats.append(f"c:{w[i:i+3]}")
    for f in feats:
        h = int.from_bytes(hashlib.blake2b(f.encode("utf-8"), digest_size=4).digest(), "little")
        idx = h % dim
        v[idx] += 1.0 if ((h >> 31) & 1) == 0 else -1.0
    nrm = float(np.linalg.norm(v))
    if nrm > 0:
        v /= nrm
    return v


def _dense_scores(query: str, corpus_texts: list[str], embedder=None) -> tuple[np.ndarray, str]:
    if not corpus_texts:
        return np.zeros(0, dtype=np.float32), "empty"
    if embedder is not None:
        c_emb = np.asarray(embedder.encode(corpus_texts, normalize_embeddings=True), dtype=np.float32)
        q_emb = np.asarray(embedder.encode([query], normalize_embeddings=True), dtype=np.float32)[0]
        return (c_emb @ q_emb).astype(np.float32), "sentence-transformers/all-MiniLM-L6-v2"
    c_mat = np.stack([_hashed_vec(t) for t in corpus_texts])
    q_vec = _hashed_vec(query)
    return (c_mat @ q_vec).astype(np.float32), "hashed_ngram_cosine"


def _domain_conflict(amd_text: str, clause_text: str) -> bool:
    al = amd_text.lower()
    cl = clause_text.lower()
    amd_bv = "bid validity" in al or "validity of bid" in al
    cl_bg = "bank guarantee" in cl and "validity" in cl
    return amd_bv and cl_bg


def _rank_hybrid(
    amd: AmendmentItem,
    clauses: list[TenderClause],
    embedder=None,
) -> tuple[list[tuple[str, float]], str]:
    if not clauses:
        return [], "none"
    corpus_texts = [f"{c.clause_id} {c.title}\n{c.text}" for c in clauses]

    # Stage 1 exact reference match (with subject conflict guardrail)
    if amd.amendment_clause_hint if hasattr(amd, "amendment_clause_hint") else amd.referenced_clause_hint:
        hint = amd.referenced_clause_hint or ""
        h_core = _core_id(hint)
        for c in clauses:
            if _core_id(c.clause_id) == h_core and not _domain_conflict(amd.raw_text, f"{c.title} {c.text}"):
                return [(c.clause_id, 0.96)], "stage1_exact"

    bm_raw, _ = _bm25_scores(amd.raw_text, corpus_texts)
    dn_raw, _ = _dense_scores(amd.raw_text, corpus_texts, embedder=embedder)
    bm_pos = np.maximum(bm_raw, 0.0)
    bm_norm = bm_pos / (bm_pos + 3.0)
    dn_norm = np.clip(dn_raw, 0.0, 1.0)

    n = len(clauses)
    bm_rank = {i: r + 1 for r, i in enumerate(sorted(range(n), key=lambda i: float(bm_pos[i]), reverse=True))}
    dn_rank = {i: r + 1 for r, i in enumerate(sorted(range(n), key=lambda i: float(dn_norm[i]), reverse=True))}
    rrf_k = 10.0
    max_rrf = 2.0 / (rrf_k + 1.0)

    ranked: list[tuple[str, float]] = []
    for i, c in enumerate(clauses):
        rrf = ((1.0 / (rrf_k + bm_rank[i])) + (1.0 / (rrf_k + dn_rank[i]))) / max_rrf
        sc = 0.40 * float(bm_norm[i]) + 0.42 * float(dn_norm[i]) + 0.18 * rrf
        if _domain_conflict(amd.raw_text, f"{c.title} {c.text}"):
            sc *= 0.2
        ranked.append((c.clause_id, sc))
    ranked.sort(key=lambda x: x[1], reverse=True)
    if not ranked or ranked[0][1] < 0.22:
        return [], "none"
    return ranked, "stage2_hybrid"


def _compute_prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return round(prec, 4), round(rec, 4), round(f1, 4)


def _build_confusion_matrix(gold: list[str], pred: list[str]) -> ConfusionMatrixData:
    labels = sorted(set(gold) | set(pred))
    idx_map = {lbl: i for i, lbl in enumerate(labels)}
    mat = [[0 for _ in labels] for _ in labels]
    for g, p in zip(gold, pred):
        mat[idx_map[g]][idx_map[p]] += 1
    return ConfusionMatrixData(labels=labels, matrix=mat)


def _values_match(expected: Optional[str], predicted: Optional[str]) -> bool:
    if expected is None:
        return True
    if not predicted:
        return False
    en = _norm_text(expected)
    pn = _norm_text(predicted)
    if en == pn or en in pn or pn in en:
        return True
    # Compare first numeric token as fallback (e.g. "15" vs "15 units")
    em = re.search(r"\d+(?:\.\d+)?", en)
    pm = re.search(r"\d+(?:\.\d+)?", pn)
    return bool(em and pm and float(em.group(0)) == float(pm.group(0)))


def _evaluate_retrieval_method(
    name: str,
    samples: list[EvalSample],
    rank_fn,
    status_note: str,
) -> RetrievalMethodMetrics:
    tp = fp = fn = 0
    top1_hits = 0
    top3_hits = 0
    total = len(samples)

    for s in samples:
        clauses = [
            TenderClause(
                clause_id=c.clause_id,
                title=c.title,
                section_heading=c.section_heading,
                text=c.text,
                page_number=c.page_number,
                original_text=c.text,
            )
            for c in s.tender_clauses
        ]
        amd = AmendmentItem(
            amendment_id=s.sample_id,
            raw_text=s.amendment_clause_text,
            referenced_clause_hint=s.amendment_clause_hint,
            page_number=s.amendment_page_number,
        )
        ranked = rank_fn(amd, clauses)
        pred_top1 = ranked[0][0] if ranked else None
        pred_top3 = [cid for cid, _ in ranked[:3]]
        gold = s.ground_truth_clause_id

        if gold is None:
            if pred_top1 is None:
                top1_hits += 1
                top3_hits += 1
            else:
                fp += 1
        else:
            if pred_top1 == gold:
                tp += 1
                top1_hits += 1
            else:
                if pred_top1 is not None:
                    fp += 1
                fn += 1
            if gold in pred_top3:
                top3_hits += 1

    prec, rec, f1 = _compute_prf(tp, fp, fn)
    return RetrievalMethodMetrics(
        method=name,
        available=True,
        status_note=status_note,
        samples_evaluated=total,
        precision=prec,
        recall=rec,
        f1=f1,
        top1_accuracy=round(top1_hits / total, 4) if total else 0.0,
        top3_recall=round(top3_hits / total, 4) if total else 0.0,
    )


def run_evaluation(
    dataset_path: Path,
    split: str = "test",
    output_dir: Optional[Path] = None,
    strict_leakage: bool = False,
) -> EvaluationReport:
    all_samples = load_eval_dataset(dataset_path)
    leakage = check_data_leakage(all_samples)
    if strict_leakage and not leakage.passed:
        raise RuntimeError(f"Data leakage detected across splits: {leakage.model_dump()}")

    split_counts = dict(Counter(s.split for s in all_samples))
    selected = all_samples if split == "all" else [s for s in all_samples if s.split == split]
    if not selected:
        raise ValueError(f"No samples found for split='{split}' in {dataset_path}")

    synthetic_count = sum(1 for s in selected if s.is_synthetic or s.data_origin == "SYNTHETIC")
    real_count = len(selected) - synthetic_count

    # Optional dense / reranker availability probe (honest — never fakes unavailable models)
    embedder = None
    has_st = False
    try:
        import sentence_transformers  # type: ignore # noqa: F401

        has_st = True
    except Exception:
        has_st = False

    has_rank_bm25 = False
    try:
        import rank_bm25  # type: ignore # noqa: F401

        has_rank_bm25 = True
    except Exception:
        has_rank_bm25 = False

    # Benchmark retrieval approaches
    retrieval_metrics: list[RetrievalMethodMetrics] = []
    bm25_note = "rank_bm25.BM25Okapi" if has_rank_bm25 else "pure_python_bm25_okapi fallback (rank-bm25 not installed)"
    dense_note = (
        "hashed_ngram_cosine baseline (sentence-transformers not loaded in CLI mode)"
        if not has_st
        else "sentence-transformers installed (pass --use-neural to enable download)"
    )

    def bm25_ranker(amd: AmendmentItem, clauses: list[TenderClause]):
        if not clauses:
            return []
        corpus = [f"{c.clause_id} {c.title}\n{c.text}" for c in clauses]
        scores, _ = _bm25_scores(amd.raw_text, corpus)
        pairs = [(clauses[i].clause_id, float(scores[i])) for i in range(len(clauses))]
        pairs.sort(key=lambda x: x[1], reverse=True)
        return pairs if pairs and pairs[0][1] > 0.25 else []

    def dense_ranker(amd: AmendmentItem, clauses: list[TenderClause]):
        if not clauses:
            return []
        corpus = [f"{c.clause_id} {c.title}\n{c.text}" for c in clauses]
        scores, _ = _dense_scores(amd.raw_text, corpus, embedder=embedder)
        pairs = [(clauses[i].clause_id, float(scores[i])) for i in range(len(clauses))]
        pairs.sort(key=lambda x: x[1], reverse=True)
        return pairs if pairs and pairs[0][1] > 0.20 else []

    retrieval_metrics.append(_evaluate_retrieval_method("BM25", selected, bm25_ranker, bm25_note))
    retrieval_metrics.append(_evaluate_retrieval_method("Dense", selected, dense_ranker, dense_note))
    retrieval_metrics.append(
        _evaluate_retrieval_method(
            "Hybrid (RRF + Ref + Guardrail)",
            selected,
            lambda amd, cls: _rank_hybrid(amd, cls, embedder=embedder)[0],
            "Stage-1 exact ref + BM25 + dense + RRF + subject conflict guardrail",
        )
    )
    retrieval_metrics.append(
        RetrievalMethodMetrics(
            method="Cross-Encoder Reranker",
            available=False,
            status_note="Not installed in current runtime (optional sentence-transformers CrossEncoder).",
            samples_evaluated=0,
        )
    )

    # Full pipeline evaluation on selected split
    tp = fp = fn = 0
    change_gold: list[str] = []
    change_pred: list[str] = []
    risk_lvl_gold: list[str] = []
    risk_lvl_pred: list[str] = []
    risk_cat_correct = 0
    num_total = 0
    num_correct = 0
    fn_material = 0
    total_material = 0
    failures: list[FailureExample] = []

    for s in selected:
        clauses = [
            TenderClause(
                clause_id=c.clause_id,
                title=c.title,
                section_heading=c.section_heading,
                text=c.text,
                page_number=c.page_number,
                document_name=f"{s.sample_id}_tender.pdf",
                original_text=c.text,
            )
            for c in s.tender_clauses
        ]
        amd = AmendmentItem(
            amendment_id=s.sample_id,
            raw_text=s.amendment_clause_text,
            referenced_clause_hint=s.amendment_clause_hint,
            page_number=s.amendment_page_number,
            document_name=f"{s.sample_id}_corrigendum.pdf",
        )
        ranked, method = _rank_hybrid(amd, clauses, embedder=embedder)
        pred_cid = ranked[0][0] if ranked else None
        matched_clause = next((c for c in clauses if c.clause_id == pred_cid), None)

        # Clause match metrics
        if s.ground_truth_clause_id is None:
            if pred_cid is not None:
                fp += 1
                failures.append(
                    FailureExample(
                        sample_id=s.sample_id,
                        split=s.split,
                        is_synthetic=s.is_synthetic,
                        stage="clause_match",
                        expected="None (unmatched / ADDED)",
                        predicted=pred_cid,
                        amendment_text=s.amendment_clause_text,
                        reason="Falsely matched an unrelated clause on a newly added item.",
                    )
                )
        else:
            if pred_cid == s.ground_truth_clause_id:
                tp += 1
            else:
                if pred_cid is not None:
                    fp += 1
                fn += 1
                failures.append(
                    FailureExample(
                        sample_id=s.sample_id,
                        split=s.split,
                        is_synthetic=s.is_synthetic,
                        stage="clause_match",
                        expected=s.ground_truth_clause_id,
                        predicted=pred_cid or "NONE",
                        amendment_text=s.amendment_clause_text,
                        reason=f"Hybrid matcher ({method}) did not select ground-truth clause.",
                    )
                )

        # Semantic change detection
        sem = analyze_semantic_change(matched_clause, amd)
        ev = build_evidence_grounding(
            matched_clause=matched_clause,
            amendment=amd,
            original_excerpt=(matched_clause.text[:200] if matched_clause else ""),
            amendment_excerpt=amd.raw_text[:200],
            quoted_old_value=sem.old_value,
            quoted_new_value=sem.new_value,
        )
        conf, _ = compute_calibrated_confidence(
            retrieval_score=(ranked[0][1] if ranked else 0.0),
            match_method=method,
            has_matched_clause=matched_clause is not None,
            is_tie=False,
            is_ambiguous=("to be notified" in amd.raw_text.lower() or "will be notified later" in amd.raw_text.lower()),
            evidence=ev,
            has_structured_delta=bool(sem.old_value or sem.new_value or sem.financial_years_old != sem.financial_years_new),
            is_unchanged=sem.is_unchanged,
        )

        # Material false-negative rate (real change wrongly labelled UNCHANGED or missed match)
        if s.ground_truth_change_category != "UNCHANGED":
            total_material += 1
            if sem.is_unchanged or (s.ground_truth_clause_id is not None and pred_cid is None):
                fn_material += 1

        change_gold.append(s.ground_truth_change_category)
        change_pred.append(sem.change_category)
        if sem.change_category != s.ground_truth_change_category:
            failures.append(
                FailureExample(
                    sample_id=s.sample_id,
                    split=s.split,
                    is_synthetic=s.is_synthetic,
                    stage="change_category",
                    expected=s.ground_truth_change_category,
                    predicted=sem.change_category,
                    amendment_text=s.amendment_clause_text,
                    reason="Semantic change classifier returned a different category.",
                )
            )

        # Numerical / value extraction accuracy
        if s.expected_old_value is not None or s.expected_new_value is not None:
            num_total += 1
            old_ok = _values_match(s.expected_old_value, sem.old_value or sem.old_date)
            new_ok = _values_match(s.expected_new_value, sem.new_value or sem.new_date)
            if old_ok and new_ok:
                num_correct += 1
            else:
                failures.append(
                    FailureExample(
                        sample_id=s.sample_id,
                        split=s.split,
                        is_synthetic=s.is_synthetic,
                        stage="numerical_extraction",
                        expected=f"{s.expected_old_value} -> {s.expected_new_value}",
                        predicted=f"{sem.old_value or sem.old_date} -> {sem.new_value or sem.new_date}",
                        amendment_text=s.amendment_clause_text,
                        reason="Extracted old/new value did not match ground truth.",
                    )
                )

        # Risk assessment evaluation
        impact = AmendmentImpact(
            change_id=compute_change_id(pred_cid or "UNMATCHED", amd.amendment_id, sem.change_category, amd.document_name),
            change_type=sem.legacy_change_type,
            change_category=sem.change_category,
            change_direction=sem.change_direction,
            changed_parameter=sem.changed_parameter,
            old_value=sem.old_value,
            new_value=sem.new_value,
            old_numerical_value=sem.old_numerical_value,
            new_numerical_value=sem.new_numerical_value,
            old_date=sem.old_date,
            new_date=sem.new_date,
            date_kind=sem.date_kind,
            financial_years_old=sem.financial_years_old,
            financial_years_new=sem.financial_years_new,
            new_requirement=sem.new_requirement,
            delta_summary=sem.delta_summary,
            original_clause_ref=ClauseRef(
                clause_id=pred_cid or "UNMATCHED / NEW",
                page_number=matched_clause.page_number if matched_clause else 0,
                excerpt=matched_clause.text[:200] if matched_clause else "",
            ),
            amendment_ref=AmendmentRef(amendment_id=amd.amendment_id, page_number=amd.page_number, excerpt=amd.raw_text[:200]),
            confidence_score=conf,
            evidence_verified=ev.amendment_quote_verified and (ev.original_quote_verified if matched_clause else True),
            evidence_details=ev,
            needs_human_review=conf < 0.72 or matched_clause is None,
            is_unchanged=sem.is_unchanged,
        )
        risk = assess_change_risk(impact, reference_date=datetime(2026, 12, 23, tzinfo=timezone.utc))

        if risk.risk_category == s.expected_impact_category:
            risk_cat_correct += 1
        else:
            failures.append(
                FailureExample(
                    sample_id=s.sample_id,
                    split=s.split,
                    is_synthetic=s.is_synthetic,
                    stage="risk_category",
                    expected=s.expected_impact_category,
                    predicted=risk.risk_category,
                    amendment_text=s.amendment_clause_text,
                    reason="Risk category mismatch.",
                )
            )

        risk_lvl_gold.append(s.expected_risk_level)
        risk_lvl_pred.append(risk.risk_level)
        if risk.risk_level != s.expected_risk_level:
            failures.append(
                FailureExample(
                    sample_id=s.sample_id,
                    split=s.split,
                    is_synthetic=s.is_synthetic,
                    stage="risk_level",
                    expected=s.expected_risk_level,
                    predicted=f"{risk.risk_level} ({risk.risk_score})",
                    amendment_text=s.amendment_clause_text,
                    reason=risk.scoring_explanation,
                )
            )

    prec, rec, f1 = _compute_prf(tp, fp, fn)
    n_sel = len(selected)
    contains_syn = synthetic_count > 0
    disclaimer = (
        f"WARNING: {synthetic_count}/{n_sel} evaluated sample(s) are SYNTHETIC. "
        "Do NOT present these scores as real-world production accuracy."
        if contains_syn
        else f"All {n_sel} evaluated sample(s) are marked non-synthetic. Report dataset size and annotation process alongside metrics."
    )

    report = EvaluationReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        dataset_path=str(dataset_path),
        split_evaluated=split,
        dataset_size=n_sel,
        total_dataset_samples=len(all_samples),
        split_counts=split_counts,
        synthetic_count=synthetic_count,
        real_count=real_count,
        contains_synthetic_data=contains_syn,
        accuracy_disclaimer=disclaimer,
        leakage_check=leakage,
        clause_match_precision=prec,
        clause_match_recall=rec,
        clause_match_f1=f1,
        change_classification_accuracy=round(sum(1 for g, p in zip(change_gold, change_pred) if g == p) / n_sel, 4),
        numerical_extraction_accuracy=round(num_correct / num_total, 4) if num_total else 0.0,
        numerical_samples_count=num_total,
        risk_category_accuracy=round(risk_cat_correct / n_sel, 4),
        risk_level_accuracy=round(sum(1 for g, p in zip(risk_lvl_gold, risk_lvl_pred) if g == p) / n_sel, 4),
        false_negative_rate=round(fn_material / total_material, 4) if total_material else 0.0,
        retrieval_comparison=retrieval_metrics,
        change_confusion_matrix=_build_confusion_matrix(change_gold, change_pred),
        risk_level_confusion_matrix=_build_confusion_matrix(risk_lvl_gold, risk_lvl_pred),
        failure_examples=failures,
        environment={
            "python": sys.version.split()[0],
            "rank_bm25_installed": has_rank_bm25,
            "sentence_transformers_installed": has_st,
        },
    )

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "latest_eval.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        (output_dir / "latest_eval.md").write_text(render_markdown_report(report), encoding="utf-8")

    return report


def render_markdown_report(report: EvaluationReport) -> str:
    lines = [
        "# Evaluation & Benchmark Report",
        "",
        f"> **{report.accuracy_disclaimer}**",
        "",
        f"- **Generated:** `{report.generated_at}`",
        f"- **Dataset:** `{report.dataset_path}` (`split={report.split_evaluated}`, `{report.dataset_size}` samples evaluated / `{report.total_dataset_samples}` total)",
        f"- **Composition:** `{report.synthetic_count}` synthetic, `{report.real_count}` real",
        f"- **Data Leakage Check:** `{'PASS' if report.leakage_check.passed else 'FAIL'}`",
        "",
        "## Core Metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Clause Match Precision | {report.clause_match_precision:.2%} |",
        f"| Clause Match Recall | {report.clause_match_recall:.2%} |",
        f"| Clause Match F1-Score | {report.clause_match_f1:.2%} |",
        f"| Change Classification Accuracy | {report.change_classification_accuracy:.2%} |",
        f"| Numerical Extraction Accuracy (n={report.numerical_samples_count}) | {report.numerical_extraction_accuracy:.2%} |",
        f"| Risk Category Accuracy | {report.risk_category_accuracy:.2%} |",
        f"| Risk Level Accuracy | {report.risk_level_accuracy:.2%} |",
        f"| False-Negative Rate (material changes) | {report.false_negative_rate:.2%} |",
        "",
        "## Retrieval Method Comparison",
        "",
        "| Method | Available | Precision | Recall | F1 | Top-1 Acc | Top-3 Recall | Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for m in report.retrieval_comparison:
        if m.available:
            lines.append(
                f"| {m.method} | Yes | {m.precision:.2%} | {m.recall:.2%} | {m.f1:.2%} | {m.top1_accuracy:.2%} | {m.top3_recall:.2%} | {m.status_note} |"
            )
        else:
            lines.append(f"| {m.method} | No | — | — | — | — | — | {m.status_note} |")

    lines.extend(["", f"## Failure Examples ({len(report.failure_examples)})", ""])
    if not report.failure_examples:
        lines.append("No failures recorded on this split.")
    else:
        for f in report.failure_examples:
            lines.append(
                f"- **`{f.sample_id}`** (`{f.stage}`, synthetic={f.is_synthetic}): expected `{f.expected}`, got `{f.predicted}` — {f.reason}"
            )
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run reproducible Tender Amendment Engine evaluation.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=PROJECT_ROOT / "eval" / "datasets" / "synthetic_benchmark.jsonl",
        help="Path to JSONL evaluation dataset.",
    )
    parser.add_argument("--split", choices=["all", "train", "dev", "test"], default="test")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "eval" / "reports")
    parser.add_argument("--strict-leakage", action="store_true", help="Exit non-zero if cross-split leakage exists.")
    args = parser.parse_args(argv)

    try:
        report = run_evaluation(
            dataset_path=args.dataset,
            split=args.split,
            output_dir=args.output_dir,
            strict_leakage=args.strict_leakage,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(render_markdown_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
