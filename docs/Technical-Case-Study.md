# KIP v2.0 — Technical Case Study

## 1. Problem & Evolution
Knowledge Intelligence Platform (KIP) evolved from a single-step document RAG service (`v1.0`–`v1.4`) into a bounded, evidence-grounded **Agentic Knowledge Intelligence Platform (`v2.0.0`)** (*Retrieve. Reason. Verify. Deliver.*).

## 2. Key Architectural Decisions
- **Bounded Single-Agent Orchestration over Multi-Agent Swarms:** `AgentOrchestrator` uses a deterministic state machine (`INITIALIZE -> SELECT_ACTION -> VALIDATE_ACTION -> EXECUTE_TOOL -> UPDATE_EVIDENCE -> SYNTHESIZE -> VALIDATE_OUTPUT`) with strict resource budgets (`AgentBudget`), avoiding multi-agent coordination overhead and unbounded loops.
- **Deterministic Structured-Data Analytics:** `StructuredDataEngine` (`pandas` + read-only `openpyxl`) executes allowlisted operations (`inspect_dataset`, `aggregate_data`, `group_by`, `filter_records`, `correlation_analysis`) without ever executing model-generated code or spreadsheet formulas.
- **Negative & Neutral Retrieval Findings Preserved:** Historical v1.2 experiments (reranking, hybrid BM25+dense, sentence-boundary chunking, context optimization) failed preregistered targets; dense whole-document retrieval remains the production default.
- **Security & Isolation:** Workspace token hashing, constant-time verification, fail-closed tenant boundaries, bounded `ThreadPoolExecutor` admission control (`ExecutorOverloadedError` -> HTTP 503), and citation validation (`[unsupported-ref: E#]`).

