# Evaluation & Benchmark Report

> **WARNING: 7/7 evaluated sample(s) are SYNTHETIC. Do NOT present these scores as real-world production accuracy.**

- **Generated:** `2026-12-23T08:02:00.504672+00:00`
- **Dataset:** `eval\datasets\synthetic_benchmark.jsonl` (`split=test`, `7` samples evaluated / `18` total)
- **Composition:** `7` synthetic, `0` real
- **Data Leakage Check:** `PASS`

## Core Metrics

| Metric | Value |
|---|---|
| Clause Match Precision | 100.00% |
| Clause Match Recall | 100.00% |
| Clause Match F1-Score | 100.00% |
| Change Classification Accuracy | 100.00% |
| Numerical Extraction Accuracy (n=5) | 100.00% |
| Risk Category Accuracy | 100.00% |
| Risk Level Accuracy | 85.71% |
| False-Negative Rate (material changes) | 0.00% |

## Retrieval Method Comparison

| Method | Available | Precision | Recall | F1 | Top-1 Acc | Top-3 Recall | Note |
|---|---|---|---|---|---|---|---|
| BM25 | Yes | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | pure_python_bm25_okapi fallback (rank-bm25 not installed) |
| Dense | Yes | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | hashed_ngram_cosine baseline (sentence-transformers not loaded in CLI mode) |
| Hybrid (RRF + Ref + Guardrail) | Yes | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | Stage-1 exact ref + BM25 + dense + RRF + subject conflict guardrail |
| Cross-Encoder Reranker | No | — | — | — | — | — | Not installed in current runtime (optional sentence-transformers CrossEncoder). |

## Failure Examples (1)

- **`SYN-TS-07`** (`risk_level`, synthetic=True): expected `HIGH`, got `MEDIUM (43)` — Score 43/100 (MEDIUM) = 0.22×req(62) + 0.22×severity(45) + 0.14×mandatory(45) + 0.14×financial(78) + 0.14×eligibility(8) + 0.14×deadline(5) + uncertainty(0.0).
