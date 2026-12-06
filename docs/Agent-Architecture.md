# KIP v2.0 — Bounded Agentic Architecture

## 1. Overview
KIP v2.0 introduces a bounded, single-agent knowledge intelligence engine under `backend/app/services/agents/` that reuses the existing `RetrievalService`, `DocumentMetadataStore`, `LLMService`, and workspace authentication (`get_workspace_id`).

## 2. State Machine
`INITIALIZE -> SELECT_ACTION -> VALIDATE_ACTION -> EXECUTE_TOOL -> UPDATE_EVIDENCE -> (SELECT_ACTION | SYNTHESIZE) -> VALIDATE_OUTPUT -> COMPLETE | PARTIAL | FAILED`

## 3. Structured Action Protocol & Tool Registry
The planner (`planner.py`) returns strict JSON validated against a Pydantic discriminated union (`AgentAction` with `extra="forbid"`):
- `list_documents`: Lists active authorized documents in the workspace.
- `search_knowledge`: Semantic retrieval scoped to the workspace and permitted documents.
- `search_document`: Targeted retrieval against a single ownership-verified document.
- `inspect_evidence`: Inspects previously collected evidence records (`E1`, `E2`, ...).
- `finish`: Terminates planning and proceeds to synthesis.

All tools are read-only. Workspace IDs and document ownership are enforced in `AgentToolRegistry` outside the model.

## 4. Budgets & Stopping Policies
Default `AgentBudget`:
- `max_decision_rounds = 4`
- `max_retrieval_ops = 3`
- `max_llm_calls = 5` (reserving at least 1 call for synthesis)
- `max_deadline_seconds = 45.0`
- `max_evidence_items = 20`
- `max_top_k = 5`

Duplicate actions are detected via `normalize_action_signature()`.

## 5. Evidence Ledger & Citation Validation
`EvidenceLedger` deduplicates by `(document_id, chunk_id)` and assigns deterministic IDs (`E1`, `E2`, ...). `validate_citations()` checks `[E#]` references against the ledger and replaces unknown references with `[unverified-ref]` plus a warning. Citation validity confirms ledger membership, not semantic entailment.

## 6. API Endpoint
`POST /api/v1/agents/run` (authenticated via `get_workspace_id`, offloaded via `run_blocking` with HTTP 503 on `ExecutorOverloadedError` and HTTP 504 on timeout). Standard `POST /api/v1/rag/answer` remains independent.

