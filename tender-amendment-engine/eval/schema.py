"""Pydantic schemas for reproducible evaluation datasets and benchmark reports."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from core.models import ChangeCategory, RiskCategory, RiskLevel

DatasetSplit = Literal["train", "dev", "test"]
DataOrigin = Literal["SYNTHETIC", "REAL_PUBLIC", "INTERNAL_VERIFIED"]


class EvalCorpusClause(BaseModel):
    clause_id: str
    title: str = ""
    section_heading: str = ""
    text: str
    page_number: int = 1


class EvalSample(BaseModel):
    sample_id: str
    split: DatasetSplit
    data_origin: DataOrigin = "SYNTHETIC"
    is_synthetic: bool = True
    tender_clauses: list[EvalCorpusClause] = Field(default_factory=list)
    original_clause_text: Optional[str] = None
    amendment_clause_text: str
    amendment_clause_hint: Optional[str] = None
    amendment_page_number: int = 1
    ground_truth_clause_id: Optional[str] = None
    ground_truth_change_category: ChangeCategory
    expected_old_value: Optional[str] = None
    expected_new_value: Optional[str] = None
    expected_impact_category: RiskCategory
    expected_risk_level: RiskLevel
    notes: str = ""


class RetrievalMethodMetrics(BaseModel):
    method: str
    available: bool = True
    status_note: str = ""
    samples_evaluated: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    top1_accuracy: float = 0.0
    top3_recall: float = 0.0


class ConfusionMatrixData(BaseModel):
    labels: list[str] = Field(default_factory=list)
    matrix: list[list[int]] = Field(default_factory=list)


class FailureExample(BaseModel):
    sample_id: str
    split: str
    is_synthetic: bool
    stage: Literal[
        "clause_match",
        "change_category",
        "numerical_extraction",
        "risk_category",
        "risk_level",
    ]
    expected: str
    predicted: str
    amendment_text: str
    reason: str = ""


class LeakageReport(BaseModel):
    passed: bool = True
    duplicate_sample_ids: list[str] = Field(default_factory=list)
    cross_split_amendment_overlaps: list[str] = Field(default_factory=list)
    cross_split_pair_overlaps: list[str] = Field(default_factory=list)


class EvaluationReport(BaseModel):
    generated_at: str
    dataset_path: str
    split_evaluated: str
    dataset_size: int
    total_dataset_samples: int
    split_counts: dict[str, int] = Field(default_factory=dict)
    synthetic_count: int = 0
    real_count: int = 0
    contains_synthetic_data: bool = True
    accuracy_disclaimer: str
    leakage_check: LeakageReport = Field(default_factory=LeakageReport)
    # Core metrics
    clause_match_precision: float = 0.0
    clause_match_recall: float = 0.0
    clause_match_f1: float = 0.0
    change_classification_accuracy: float = 0.0
    numerical_extraction_accuracy: float = 0.0
    numerical_samples_count: int = 0
    risk_category_accuracy: float = 0.0
    risk_level_accuracy: float = 0.0
    false_negative_rate: float = 0.0
    # Comparative retrieval
    retrieval_comparison: list[RetrievalMethodMetrics] = Field(default_factory=list)
    # Confusion matrices
    change_confusion_matrix: ConfusionMatrixData = Field(default_factory=ConfusionMatrixData)
    risk_level_confusion_matrix: ConfusionMatrixData = Field(default_factory=ConfusionMatrixData)
    # Debugging
    failure_examples: list[FailureExample] = Field(default_factory=list)
    environment: dict[str, object] = Field(default_factory=dict)
