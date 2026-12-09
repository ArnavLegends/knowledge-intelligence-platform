# KIP v2.0 — R3.3 Architectural Recovery Report

**Branch:** `release/kip-v2.0`
**Date:** 2026-12-06

---

## 1. Confirmed HTTP 500 Root Cause & Fix
- **Root Cause:** Local `.chroma_data` collection `knowledge_base` was previously initialized with `3072`-dimensional embeddings, whereas `EMBEDDING_DIMENSIONS=768` (`gemini-embedding-2`) is configured. ChromaDB raised `InvalidArgumentError: Collection expecting embedding with dimension of 3072, got 768` during `upsert()` and `search()`.
- **Non-Destructive Fix (`backend/app/services/vector_store/providers/chroma.py`):** Added `_ensure_dimension_compatible(dim)` called at the start of `upsert()` and `search()`. When the existing collection has a different embedding dimension, KIP preserves `knowledge_base` untouched and routes to `knowledge_base_{dim}` (e.g. `knowledge_base_768`).

## 2. Live End-to-End Verification (Real Gemini + Chroma)
Executed against `app.main:app` with `ALLOW_LOCAL_PROVISIONING=true` and `.env` Gemini credentials:
- `POST /api/v1/workspaces/local` → **HTTP 200 OK**
- `POST /api/v1/documents` (`aurora.txt`, `gemini-embedding-2` 768 dims) → **HTTP 200 OK**, `chunks_indexed=1`
- `POST /api/v1/rag/answer` (`gemini-3.5-flash-lite`) → **HTTP 200 OK**, grounded answer: *"Based on the provided context, Project Aurora's approved processing budget is 45 seconds per task."* with source provenance.

## 3. Automated Validation
- **Ruff:** `ruff check backend tests evaluation scripts` & `ruff format --check backend tests evaluation scripts` passed.
- **Full Pytest Suite:** 477 passed, 3 warnings.
- **Frontend Build (`npm run build`):** `tsc -b && vite build` passed.

## 4. Startup Command
```powershell
.\scripts\start-dev.ps1
```
Then open `http://127.0.0.1:5173`.
