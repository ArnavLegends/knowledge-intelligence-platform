# Release Notes — KIP v2.0.0 (Release Candidate)

**Target Version:** `2.0.0` (recommended `v2.0.0-rc.1` until live-provider smoke test is executed by maintainer)
**Branch:** `release/kip-v2.0`

## Major Changes Since v1.4.0
- **Bounded Agentic Intelligence (`POST /api/v1/agents/run`):** Single-agent state machine with 5 workflow modes (`agentic_research`, `multi_doc_comparison`, `contradiction_analysis`, `evidence_brief`, `document_summary`), 3 execution profiles (`quick`, `intelligent`, `deep_research`), and sanitized execution traces.
- **Multi-Format Ingestion:** Added `CSV`, `TSV`, `XLSX` (read-only/data-only), `PPTX`, and `JSON` parsers.
- **Deterministic Structured-Data Analytics:** `StructuredDataEngine` integrated into `AgentToolRegistry` (`inspect_dataset`, `aggregate_data`, `group_by`).
- **Adaptive Response Blocks:** Validated `ResponseBlock` union including `ChartBlock` and `DiagramBlock` (deterministic Mermaid).
- **Security & Concurrency:** Frontend-to-backend `X-KIP-Workspace-Token` integration, bounded executor admission control (`ExecutorOverloadedError` -> 503), and `[unsupported-ref: E#]` citation validation.

## Known Limitations
- Render free-tier filesystem is ephemeral for SQLite/raw files; local deployment is the durable reference configuration.
- Live-provider E2E smoke test is pending maintainer credentials.

