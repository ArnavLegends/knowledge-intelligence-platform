# KIP v2.0.0 — Final Release Plan

**Product Identity:** Knowledge Intelligence Platform (KIP) — *Retrieve. Reason. Verify. Deliver.*
**Target Release:** `v2.0.0` (Final Flagship Release before long-term feature freeze)
**Active Branch:** `release/kip-v2.0`
**Verified Baseline:** `v1.4.0` (`cdf3067`) — 457 tests passing, Ruff lint & format clean (174 files).

---

## 1. Verified Current State (v1.4.0 Baseline)

- **Security & Auth:** Server-side workspace provisioning (`POST /api/v1/workspaces`), SHA-256 hashed workspace tokens, constant-time verification, immediate revocation, disabled-by-default direct LLM generation endpoint, RAG prompt-injection hardening.
- **Persistence & Lifecycle:** SQLite workspace registry, SQLite document metadata & version tracking, atomic fsync-safe raw document storage, lifecycle-aware RAG filtering (active-doc-only), on-demand reindexing, filename validation.
- **Runtime & Caching:** Bounded `ThreadPoolExecutor` (`app.core.async_executor`), wall-clock timeout -> HTTP 504, `EmbeddingCache` + `SearchCache` (TTL + workspace/doc eviction).
- **Evaluation:** Frozen dense baseline (80 cases, 50 docs; MRR 0.7623) and metric auditor (`evaluation/validate_benchmark_metrics.py`).

## 2. Final v2.0.0 Product Scope

Transform KIP from single-step document RAG into a bounded, evidence-grounded **Agentic Knowledge Intelligence Platform** supporting:
- Standard grounded document Q&A (preserved).
- Bounded autonomous agentic knowledge research with dynamic internal tool selection.
- Adaptive and document-scoped retrieval.
- Multi-document comparison and identification of contradictory evidence.
- Structured research briefs with evidence provenance and citation validation.
- Sanitized execution traces and reproducible evaluation.
- Reliable, secure workspace operations and coherent Streamlit UX.

## 3. Four Implementation Batches

| Batch | Focus | Status |
|-------|-------|--------|
| **Batch A** | Strategic Reconciliation & Foundation Stabilization (Auth integration, Persistence/Deployment, Concurrency/Timeouts, Isolation/Security, Evidence Foundation) | In Progress |
| **Batch B** | Bounded Agentic Engine, Internal Tools, Multi-Doc Comparison, Contradiction Detection & Structured Briefs | Planned |
| **Batch C** | Frontend Agent Studio UX, Sanitized Execution Traces, Citation Validation UI & Workspace Polish | Planned |
| **Batch D** | End-to-End Evaluation, Operational Profiling, Documentation Freeze & v2.0.0 Release Packaging | Planned |

## 4. Architecture Decisions

- **Retained Stack:** FastAPI, Streamlit, Pydantic, Gemini/OpenAI adapters, Qdrant/Chroma, SQLite, in-process `ThreadPoolExecutor` and `LRUCache`, GitHub Actions CI.
- **No New Heavy Dependencies:** No LangGraph, Google ADK, OpenAI Agents SDK, Redis, Celery, or Kubernetes.
- **Single-Process Concurrency Model:** Process-local `ThreadPoolExecutor` with bounded admission control and per-workspace mutation locks (explicitly documented as single-process).
- **Free-Tier Compatibility:** Local durable deployment supported; cloud deployment (Render free tier) explicitly documented as ephemeral-filesystem-limited unless external persistent storage is approved.

## 5. Release-Critical vs. Optional Requirements & Non-Goals

- **Release-Critical:** Full frontend-to-backend workspace auth contract; fail-closed tenant isolation; bounded concurrency & timeouts; evidence-grounded agentic research with citation validation; 100% passing test suite & Ruff checks.
- **Optional:** Live cloud deployment validation on Render/Streamlit Cloud (subject to free-tier ephemeral constraints).
- **Explicit Non-Goals:** General-purpose ChatGPT clone, persistent cross-session conversational memory, MCP, live web search, knowledge graphs, OCR, multimodal AI, multi-agent swarms.

## 6. Acceptance Criteria & Feature-Freeze Policy

- All existing 457+ tests plus new integration/unit tests pass without weakening assertions.
- `ruff check .` and `ruff format --check .` pass with zero errors.
- Historical benchmark datasets and `evaluation/validate_benchmark_metrics.py` pass without modification.
- Upon v2.0.0 completion, the repository enters a long-term feature freeze (security/bugfix patches only).

