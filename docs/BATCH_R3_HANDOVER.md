# Batch R3 Handover — Flagship Frontend Redevelopment & Integration

**Branch:** `release/kip-v2.0`
**Date:** 2026-12-06

---

## 1. Summary of Work Completed
- **Backend Capabilities Endpoint (`backend/app/api/v1/capabilities.py`):** Added `GET /api/v1/capabilities` exposing safe metadata (version `2.0.0`, supported formats, `max_upload_bytes`, `deployment_profile`, active LLM/embedding models & dimensions) without secrets.
- **Flagship React Frontend (`frontend-web/`):** Built with React 18, TypeScript (strict), Vite 6, Tailwind CSS v4, TanStack Query, Recharts, Mermaid (`securityLevel: "strict"`), and Lucide icons.
- **Six Integrated Screens (`frontend-web/src/app/App.tsx`):**
  1. Overview (workspace status, indexed docs, active LLM, deployment profile)
  2. Knowledge Chat (standard RAG Q&A + evidence sources)
  3. Agent Studio (5 workflow modes, 3 execution profiles, `ResponseBlockRenderer` for charts/tables/diagrams/metrics)
  4. Data Intelligence (guidance for CSV/TSV/XLSX deterministic analytics)
  5. Document Library (multi-file upload using backend `supported_formats`, delete, listing)
  6. Settings & System (authenticated workspace connect/switch, dark/light theme toggle, capabilities)
- **Legacy Fallback:** `frontend/app.py` (Streamlit) preserved as documented fallback.

## 2. Windows Startup Commands
```powershell
# Terminal 1: FastAPI Backend
$env:PYTHONPATH="backend"; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: React Frontend (Vite dev proxy -> 127.0.0.1:8000)
cd frontend-web; npm run dev
```

## 3. Remaining Live-Only / Browser Items
- Live Gemini 3.5 Flash-Lite + 768-dim `gemini-embedding-2` E2E and Playwright browser screenshots require maintainer `.env` credentials and interactive browser execution.
