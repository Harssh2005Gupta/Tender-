# Evaluation & Benchmarking Framework (`eval/`)

> **IMPORTANT:** The included starter file `eval/datasets/synthetic_benchmark.jsonl` contains **SYNTHETIC examples only** (`data_origin: "SYNTHETIC"`, `is_synthetic: true`).
> **Never present synthetic evaluation scores as real-world accuracy.**

## Quick Start (Command Line)

From inside `tender-amendment-engine/`:

```bash
# Evaluate held-out test split (recommended)
python -m eval.run_eval --dataset eval/datasets/synthetic_benchmark.jsonl --split test --output-dir eval/reports

# Evaluate all splits (for sanity checking only — never tune prompts on test!)
python -m eval.run_eval --dataset eval/datasets/synthetic_benchmark.jsonl --split all --output-dir eval/reports
```

Generated artifacts:
- `eval/reports/latest_eval.json` — machine-readable report served by `GET /eval/latest` and rendered in the React **Evaluation** dashboard.
- `eval/reports/latest_eval.md` — human-readable summary with metrics, retrieval comparison, confusion matrices, and failure examples.

## How to Add Manually Labelled Real Tender Examples

Create a new JSONL file (e.g. `eval/datasets/real_tenders.jsonl`), one JSON object per line, matching `eval/schema.py::EvalSample`:

```json
{
  "sample_id": "REAL-GOA-001",
  "split": "test",
  "data_origin": "REAL_PUBLIC",
  "is_synthetic": false,
  "tender_clauses": [
    {"clause_id": "Clause 2.1", "title": "Bid Submission", "text": "<exact text from original PDF>", "page_number": 2}
  ],
  "original_clause_text": "<exact text from original PDF>",
  "amendment_clause_text": "<exact text from corrigendum PDF>",
  "amendment_clause_hint": "Clause 2.1",
  "ground_truth_clause_id": "Clause 2.1",
  "ground_truth_change_category": "DEADLINE_CHANGE",
  "expected_old_value": "10/08/2026 15:00",
  "expected_new_value": "14/08/2026 15:00",
  "expected_impact_category": "DEADLINE_RISK",
  "expected_risk_level": "HIGH",
  "notes": "Verified against original tender PDF and Corrigendum I PDF by two annotators."
}
```

### Best Practices to Avoid Data Leakage
1. **Split by tender family, not by individual clause:** put all amendments from the same tender inside the same split (`train`, `dev`, or `test`).
2. **Double-annotate and reconcile:** have two team members label each real case independently before locking `ground_truth_*` fields.
3. **Never tune rules/prompts on `test`:** tune only on `train`/`dev`, then run `--split test` once to record honest held-out metrics.
4. **Keep `is_synthetic` accurate:** set `is_synthetic: false` and `data_origin: "REAL_PUBLIC"` only when both source PDFs have been opened and verified manually.

The runner automatically executes a **leakage check** across `train`/`dev`/`test` splits and fails cleanly with exit code `2` if `--strict-leakage` is passed and overlaps exist.
