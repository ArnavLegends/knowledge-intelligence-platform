# Knowledge Intelligence Platform (KIP) — v2.0.0

**Retrieve. Reason. Verify. Deliver.**

KIP is a provider-independent, workspace-isolated **Agentic Knowledge Intelligence Platform** built with **FastAPI**, **Streamlit**, **Pydantic**, **SQLite**, and **Qdrant/Chroma**.

## Core Capabilities
- **Multi-Format Ingestion:** PDF, DOCX, TXT, Markdown, CSV, TSV, XLSX (read-only/data-only), PPTX, and JSON.
- **Standard Grounded RAG (`POST /api/v1/rag/answer`):** Fast-path dense retrieval with provenance and prompt-injection hardening.
- **Bounded Agentic Intelligence (`POST /api/v1/agents/run`):** Single-agent state machine supporting 5 workflow modes (`agentic_research`, `multi_doc_comparison`, `contradiction_analysis`, `evidence_brief`, `document_summary`) and 3 execution profiles (`quick`, `intelligent`, `deep_research`).
- **Deterministic Structured-Data Analytics:** `StructuredDataEngine` (`pandas` + `openpyxl`) integrated into `AgentToolRegistry` (`inspect_dataset`, `aggregate_data`, `group_by`) — no model-generated code or formula execution.
- **Adaptive Visual Responses:** Validated `ChartBlock` and `DiagramBlock` (deterministic Mermaid) with Markdown and JSON exports.
- **Security & Isolation:** Server-side workspace provisioning, SHA-256 token authentication (`X-KIP-Workspace-Token`), fail-closed tenant boundaries, and bounded `ThreadPoolExecutor` admission control.

## Quickstart (Windows PowerShell)
```powershell
.venv\Scripts\python.exe -m pip install -e .
$env:PYTHONPATH="backend"; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv\Scripts\python.exe -m streamlit run frontend/app.py
```

## Documentation
- [Final Release Plan](docs/Final-Release-Plan.md)
- [Agent Architecture](docs/Agent-Architecture.md)
- [Technical Case Study](docs/Technical-Case-Study.md)
- [Demo Guide](docs/DEMO_GUIDE.md)
- [Release Notes (v2.0.0)](docs/RELEASE_NOTES_V2.0.0.md)
- [Maintenance Policy](docs/Maintenance-Policy.md)
