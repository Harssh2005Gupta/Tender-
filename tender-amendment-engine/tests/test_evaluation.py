"""
Unit tests for Phase 7: AI Evaluation and Benchmarking Framework.

Covers:
- JSONL dataset loading & Pydantic schema validation
- Data-leakage detector (catches duplicate IDs and cross-split overlaps)
- Precision / Recall / F1 / Confusion Matrix calculations
- Reproducible CLI evaluation execution & JSON/Markdown report outputs
- Synthetic data disclosure guarantee
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from eval.run_eval import (
    _build_confusion_matrix,
    _compute_prf,
    check_data_leakage,
    load_eval_dataset,
    run_evaluation,
)
from eval.schema import EvalSample


def test_prf_and_confusion_matrix_math():
    p, r, f1 = _compute_prf(tp=8, fp=2, fn=2)
    assert p == 0.8
    assert r == 0.8
    assert f1 == 0.8

    assert _compute_prf(0, 0, 0) == (0.0, 0.0, 0.0)

    cm = _build_confusion_matrix(["HIGH", "LOW", "HIGH"], ["HIGH", "MEDIUM", "LOW"])
    assert cm.labels == ["HIGH", "LOW", "MEDIUM"]
    # HIGH -> HIGH:1, LOW:1; LOW -> MEDIUM:1
    hi = cm.labels.index("HIGH")
    lo = cm.labels.index("LOW")
    me = cm.labels.index("MEDIUM")
    assert cm.matrix[hi][hi] == 1
    assert cm.matrix[hi][lo] == 1
    assert cm.matrix[lo][me] == 1


def test_synthetic_dataset_loads_cleanly_without_leakage():
    ds_path = PROJECT_ROOT / "eval" / "datasets" / "synthetic_benchmark.jsonl"
    samples = load_eval_dataset(ds_path)
    assert len(samples) >= 15
    assert all(s.is_synthetic is True for s in samples)
    assert all(s.data_origin == "SYNTHETIC" for s in samples)
    assert {s.split for s in samples} == {"train", "dev", "test"}

    leakage = check_data_leakage(samples)
    assert leakage.passed is True


def test_leakage_detector_catches_cross_split_duplicates():
    base = dict(
        data_origin="SYNTHETIC",
        is_synthetic=True,
        amendment_clause_text="Clause 4.1: EMD increased from INR 5 Crore to INR 8 Crore.",
        ground_truth_change_category="FINANCIAL_CHANGE",
        expected_impact_category="FINANCIAL_RISK",
        expected_risk_level="HIGH",
    )
    s_train = EvalSample(sample_id="S-1", split="train", **base)  # type: ignore[arg-type]
    s_test = EvalSample(sample_id="S-2", split="test", **base)  # type: ignore[arg-type]

    report = check_data_leakage([s_train, s_test])
    assert report.passed is False
    assert report.cross_split_amendment_overlaps


def test_run_evaluation_produces_honest_reports():
    ds_path = PROJECT_ROOT / "eval" / "datasets" / "synthetic_benchmark.jsonl"
    with tempfile.TemporaryDirectory() as tmpdir:
        out_dir = Path(tmpdir)
        report = run_evaluation(ds_path, split="test", output_dir=out_dir, strict_leakage=True)

        assert report.dataset_size >= 5
        assert report.contains_synthetic_data is True
        assert "SYNTHETIC" in report.accuracy_disclaimer
        assert "Do NOT present" in report.accuracy_disclaimer
        assert report.leakage_check.passed is True
        assert 0.0 <= report.clause_match_f1 <= 1.0
        assert 0.0 <= report.false_negative_rate <= 1.0
        assert len(report.retrieval_comparison) == 4
        # Cross-encoder reranker should honestly report unavailable when not installed
        reranker = next(r for r in report.retrieval_comparison if "Reranker" in r.method)
        assert reranker.available is False

        json_file = out_dir / "latest_eval.json"
        md_file = out_dir / "latest_eval.md"
        assert json_file.is_file()
        assert md_file.is_file()
        parsed = json.loads(json_file.read_text(encoding="utf-8"))
        assert parsed["contains_synthetic_data"] is True
