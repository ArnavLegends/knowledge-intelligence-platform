# AGENTS.md — Knowledge Intelligence Platform (KIP)

**Product:** Knowledge Intelligence Platform (KIP) — *Retrieve. Reason. Verify. Deliver.*
**Target Release:** `v2.0.0` (branch `release/kip-v2.0`)
**Baseline:** `v1.4.0` (`cdf3067`) — 457 tests passing, Ruff clean.

## Architecture & Stack
- **Backend:** FastAPI + Uvicorn + Pydantic (`backend/app/`)
- **Frontend:** Streamlit (`frontend/app.py`)
- **Providers:** Gemini / OpenAI adapters (`backend/app/services/llm/`, `backend/app/services/embeddings/`)
- **Vector Store:** Qdrant / Chroma (`backend/app/services/vector_store/`)
- **Persistence:** SQLite workspace registry & document metadata + atomic raw document storage (`backend/app/services/workspaces/`, `backend/app/services/documents/`)
- **Caching & Concurrency:** In-memory thread-safe `LRUCache` (`EmbeddingCache`, `SearchCache`) + bounded `ThreadPoolExecutor` (`backend/app/core/async_executor.py`)
- **Evaluation:** `evaluation/` + `benchmarks/` (frozen historical datasets & metric auditor `evaluation/validate_benchmark_metrics.py`)

## Non-Negotiable Rules
1. **Preserve working functionality & historical artifacts:** Never alter historical benchmark datasets/results or weaken tests.
2. **No new heavy frameworks:** Retain FastAPI, Streamlit, Pydantic, existing adapters, Qdrant/Chroma, and in-process concurrency/caching. Do not introduce LangGraph, ADK, OpenAI Agents SDK, Redis, Celery, or Kubernetes.
3. **Security & Isolation:** Workspace boundaries must fail closed. Never log secrets, workspace tokens, or private document content. Never expose raw secrets or provider internals in public errors.
4. **Git Discipline:** Never perform automatic commits, pushes, merges, tags, or releases. Never modify `main`.
5. **Verification:** Always run `.venv\Scripts\python.exe -m ruff check .`, `.venv\Scripts\python.exe -m ruff format --check .`, and `.venv\Scripts\python.exe -m pytest -q` after changes.

