# TenderGuard AI — Tender Intelligence & Bid Risk Management Platform

Self-contained, clean copy of the complete project (backend, frontend, evaluation framework, tests, demo PDFs, and Vercel stateless demo endpoint).

## Folder Structure

```text
TenderGuard-AI/
├── api/
│   └── compare.py                  # Stateless Vercel demo endpoint
├── tender-amendment-engine/
│   ├── api.py                      # FastAPI backend server (all Phase 1–8 routes)
│   ├── core/                       # Parsing, OCR, tables, matcher, semantic diff,
│   │                               # verifier, risk engine, version engine,
│   │                               # clause graph, report generator, SQLite store
│   ├── eval/                       # Reproducible CLI evaluation framework + synthetic dataset
│   ├── tests/                      # Pytest suite (54 tests across Phases 1–8)
│   ├── demo_data/                  # Real sample tender & corrigendum PDFs
│   ├── generate_demo_pdfs.py       # Regenerates sample PDFs using PyMuPDF
│   ├── requirements.txt            # Backend Python dependencies
│   └── frontend/                   # React 19 + Vite 8 + Tailwind v4 + TypeScript app
│       ├── src/                    # Enterprise UI modules & API client
│       ├── public/demo/            # Sample PDFs served by "Try sample"
│       └── dist/                   # Pre-built production bundle
├── requirements.txt                # Vercel Python dependencies
├── vercel.json                     # Vercel deployment configuration
└── README.md                       # This guide
```

## Quick Start (Local)

### 1. Backend (FastAPI, port `8000`)

```powershell
cd tender-amendment-engine
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install "pymupdf>=2.2"
uvicorn api:app --host 127.0.0.1 --port 8000 --reload
```

Optional LLM keys (create `tender-amendment-engine/.env`, never commit):

```env
GEMINI_API_KEY=...
GROQ_API_KEY=...
OPENAI_API_KEY=...
```

If no LLM keys are configured, the backend automatically runs deterministic heuristic + semantic analysis.

### 2. Frontend (Vite, port `5173`)

Open a second terminal:

```powershell
cd tender-amendment-engine\frontend
npm install
npm run dev
```

Open `http://localhost:5173/` (requests to `/api/*` are proxied automatically to `http://127.0.0.1:8000`).

### 3. Tests & Evaluation

```powershell
cd tender-amendment-engine
pytest tests -v
python -m eval.run_eval --dataset eval/datasets/synthetic_benchmark.jsonl --split test --output-dir eval/reports --strict-leakage
```

> Note: `eval/datasets/synthetic_benchmark.jsonl` contains **synthetic** samples for pipeline validation — do not report its metrics as real-world accuracy.

## Notes
- SQLite database (`tender-amendment-engine/data/tender_engine.db`) is created automatically on first backend startup.
- Excluded from this package for portability: `node_modules/`, `__pycache__/`, `.pytest_cache/`, `.figma/`, and runtime `data/*.db*`.
