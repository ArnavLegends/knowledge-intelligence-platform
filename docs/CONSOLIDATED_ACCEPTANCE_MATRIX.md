# Consolidated Acceptance Matrix — KIP v2.0.0

**Branch:** `release/kip-v2.0`
**Audit Date:** 2026-12-06

| ID | Requirement | Implementation | Entry Point | Test Evidence | Status |
|----|-------------|----------------|-------------|---------------|--------|
| A1 | Workspace auth integration | `backend/app/core/workspace.py`, `frontend/app.py` | `POST /api/v1/workspaces`, `X-KIP-Workspace-Token` | `tests/test_frontend_auth_integration.py` | VERIFIED |
| A3 | Bounded executor & timeout accounting | `backend/app/core/async_executor.py` | `run_blocking()` | `tests/test_concurrency_hardening.py` | VERIFIED |
| B1 | Bounded agent state machine | `backend/app/services/agents/orchestrator.py` | `POST /api/v1/agents/run` | `tests/test_agent_engine.py` | VERIFIED |
| B2 | Read-only knowledge tools | `backend/app/services/agents/tools.py` | `AgentToolRegistry` | `tests/test_agent_engine.py` | VERIFIED |
| B3 | Evidence ledger & citation validation | `backend/app/services/agents/evidence.py` | `EvidenceLedger.validate_citations` | `tests/test_agent_engine.py` | VERIFIED |
| C2 | Capacity profiles (Cloud/Local) | `backend/app/core/config.py` | `get_capacity_profile()` | `tests/test_config.py` | VERIFIED |
| C3 | Token estimation & context bounds | `backend/app/services/agents/evidence.py` | `estimate_tokens()` | `tests/test_agent_engine.py` | VERIFIED |
| C4 | Execution profiles (`quick`, `intelligent`, `deep_research`) | `backend/app/services/agents/models.py`, `orchestrator.py` | `AgentRequest.profile` | `tests/test_agent_engine.py` | VERIFIED |
| C6 | Streamlit Agent Studio & exports | `frontend/app.py` | Streamlit UI | `tests/test_frontend.py` | VERIFIED |
| C+1 | Multi-format parsers (CSV, TSV, XLSX, PPTX, JSON) | `backend/app/services/documents/parsers/` | `build_default_registry()` | `tests/test_batch_c_plus_p0.py` | VERIFIED |
| C+2 | Deterministic analytics engine | `backend/app/services/analytics/engine.py` | `StructuredDataEngine` | `tests/test_batch_c_plus_p0.py` | VERIFIED |
| C+3 | Analytics integrated into Agent tools | `backend/app/services/agents/tools.py`, `models.py` | `AgentToolRegistry` | `tests/test_e2e_acceptance_scenarios.py` | IN PROGRESS (Remediation) |
| C+4 | Adaptive response blocks (Chart/Diagram) | `backend/app/services/agents/blocks.py`, `frontend/app.py` | `AgentResponse.blocks` | `tests/test_batch_c_plus_p0.py` | VERIFIED |
| C8 | Independent agent evaluation | `evaluation/evaluate_agent_v2.py` | CLI runner | `evaluation/agent_v2_eval_results.json` | VERIFIED (Deterministic) |
| P1/P2 | Optional Docling/OCR, Web Search, Hybrid/Reranking | — | — | — | DEFERRED OPTIONAL |
| LIVE | Live Gemini/OpenAI provider E2E | `backend/app/services/llm/` | `.env` credentials | — | BLOCKED (No live quota/run in offline env) |

