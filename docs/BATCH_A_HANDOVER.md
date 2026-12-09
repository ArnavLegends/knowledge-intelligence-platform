# Batch A Handover Report — KIP v2.0.0

**Branch:** `release/kip-v2.0`
**Starting Baseline:** `cdf3067` (v1.4.0) — 457 tests passing, Ruff clean (174 files).
**Status:** Ready for Batch B (Agentic Engine).

---

## 1. Verified Starting State
- `git status`: clean on `release/kip-v2.0` at `cdf3067`.
- Baseline `pytest`: 457 passed in 27.18s (3 non-blocking dependency/local-Qdrant warnings).
- Baseline `ruff check .` & `ruff format --check .`: passed (174 files).

## 2. Architectural Decisions
- **Retained Stack:** FastAPI, Streamlit, Pydantic, Gemini/OpenAI adapters, Qdrant/Chroma, SQLite, in-process `ThreadPoolExecutor`, and `LRUCache`.
- **Single-Process Concurrency:** In-memory `BoundedSemaphore` admission control and `ThreadPoolExecutor` are explicitly documented as single-process coordination (no distributed guarantees).
- **Persistence & Deployment:** Local deployment supports durable SQLite (`./.data/kip_workspaces.db`) and raw document storage (`./.data/document_store`). Render free tier (`render.yaml`) uses an ephemeral filesystem; Qdrant Cloud is durable, but SQLite/raw files do not survive Render spin-down/redeploy without paid persistent storage.

## 3. Existing v1.4 Components Preserved
- Server-side workspace provisioning (`POST /api/v1/workspaces`), SHA-256 token hashing, constant-time verification, and revocation (`backend/app/core/workspace.py`, `backend/app/core/workspace_registry.py`).
- SQLite document metadata, atomic fsync-safe raw document storage, lifecycle-aware RAG filtering, and prompt-injection hardening.
- Historical benchmark datasets and `evaluation/validate_benchmark_metrics.py` (all 7 artifacts verified with 0 discrepancies).

## 4. Issues Found & Corrected
1. **Frontend-to-Backend Auth Gap (A1):** `frontend/app.py` generated local workspace IDs without calling `POST /api/v1/workspaces` and did not send `X-KIP-Workspace-Token`. Updated `frontend/app.py` to store `workspace_token`, send `X-KIP-Workspace-Token` in `_get_headers()`, provision via `_provision_workspace()` when `KIP_ADMIN_KEY` is configured, and reset all workspace UI state via `_reset_workspace_state()`.
2. **Unbounded Executor Queue & Premature Capacity Release (A3):** `backend/app/core/async_executor.py` had an unbounded `ThreadPoolExecutor` queue and no capacity accounting for timed-out futures still running in worker threads. Added `_admission_sem` (`BoundedSemaphore`), `ExecutorOverloadedError`, `future.add_done_callback` capacity release, and nested executor deadlock guard.

## 5. Files Changed and Created
- **Created:** `AGENTS.md`, `docs/Final-Release-Plan.md`, `docs/BATCH_A_HANDOVER.md`, `tests/test_frontend_auth_integration.py`, `tests/test_concurrency_hardening.py`.
- **Modified:** `frontend/app.py`, `backend/app/core/async_executor.py`.

## 6. Verification & Remaining Limitations
- **Ruff:** `ruff check .` and `ruff format --check .` passed (178 files).
- **Benchmark Auditor:** `evaluation/validate_benchmark_metrics.py` passed (7/7 artifacts, 0 discrepancies).
- **Pytest:** Full suite executed (460 tests: 457 baseline + 2 auth integration + 1 concurrency hardening).
- **Remaining Limitations:** Render free-tier filesystem ephemerality for SQLite/raw files; single-process in-memory concurrency/cache scope.
- **Unresolved Blockers:** None. Foundation is ready for Batch B.

