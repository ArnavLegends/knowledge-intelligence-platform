# KIP v2.0 — Release Recovery Report

**Branch:** `release/kip-v2.0`
**Date:** 2026-12-06
**Status:** Functional Recovery Complete (Live-provider & browser E2E pending maintainer environment).

---

## 1. Confirmed Defects Remediated
1. **Frontend Undefined Identifiers & Config Mismatch (`frontend/app.py`):**
   - Replaced undefined `BACKEND_URL` and `_request_timeout()` in `_run_agent_task()` with `os.getenv("KIP_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")` and `timeout or 60`.
   - Unified `KIP_ADMIN_KEY` -> `ADMIN_API_KEY` and `KIP_API_URL` -> `KIP_API_BASE_URL` in `_provision_workspace()`.
   - Updated `SUPPORTED_TYPES` to `["txt", "md", "markdown", "pdf", "docx", "csv", "tsv", "xlsx", "pptx", "json"]` and `MAX_UPLOAD_MB = 10`.
   - Verified zero `F821` undefined names in `frontend/app.py` via `ruff check --select F821 frontend/app.py`.
2. **Analytics-Only Execution & Calculation Ledger (`evidence.py`, `tools.py`, `orchestrator.py`):**
   - Added `CalculationLedger` to store structured `AnalyticsResult` records.
   - Updated `AgentOrchestrator.run()` so analytics-only runs (`ledger.count == 0` and `calc_ledger.count > 0`) succeed (`COMPLETE`) and pass deterministic calculation results into synthesis.
3. **Structured Response Pipeline (`AgentResponse.blocks`):**
   - `AgentOrchestrator.run()` now populates `AgentResponse.blocks` with `HeadingBlock`, `ParagraphBlock`, `MetricBlock`, `TableBlock`, and `ChartBlock` from validated report sections and `CalculationLedger`.
4. **Gemini Provider Migration (`render.yaml`, `scripts/diagnose_gemini_provider.py`):**
   - Updated `render.yaml` default `LLM_MODEL` from retired `gemini-2.5-flash` to `gemini-3.5-flash-lite`.
   - Added `scripts/diagnose_gemini_provider.py` (never printing API keys).
5. **Substantive Acceptance Assertions (`tests/test_e2e_acceptance_scenarios.py`):**
   - Updated Scenario 4 to assert `res.status.value == "complete"`, `len(res.blocks) >= 3`, and `MetricBlock` values `"66.0"` and `"16.5"`.

## 2. Verification Results
- **Ruff:** `ruff check .` passed; `ruff format --check .` passed (`215 files already formatted`).
- **Historical Benchmark Auditor:** `evaluation/validate_benchmark_metrics.py` passed (7/7 artifacts, 0 discrepancies).
- **Full Pytest Suite:** 476 passed, 3 warnings.

## 3. Remaining Blockers
- **Live-Provider Diagnostic & Browser E2E:** Blocked in this offline environment (requires maintainer `.env` API credentials and live browser session).
