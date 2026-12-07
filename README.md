# Knowledge Intelligence Platform (KIP) — v2.0.0

**Retrieve. Reason. Verify. Deliver.**

KIP is a workspace-isolated knowledge intelligence platform with a React frontend, FastAPI API, SQLite metadata, and Chroma or Qdrant indexes. The Streamlit client remains available for existing workflows.

## Core Capabilities
- **Multi-Format Ingestion:** PDF, DOCX, TXT, Markdown, CSV, TSV, XLSX (read-only/data-only), PPTX, and JSON.
- **Standard Grounded RAG (`POST /api/v1/rag/answer`):** Fast-path dense retrieval with provenance and prompt-injection hardening.
- **Bounded agent workflows (`POST /api/v1/agents/run`).** Research, document summaries, comparison, contradictions, evidence briefs, and corpus overview use Quick, Intelligent, or Deep execution.
- **Deterministic Structured-Data Analytics:** `StructuredDataEngine` (`pandas` + `openpyxl`) integrated into `AgentToolRegistry` (`inspect_dataset`, `aggregate_data`, `group_by`) — no model-generated code or formula execution.
- **Adaptive Visual Responses:** Validated `ChartBlock` and `DiagramBlock` (deterministic Mermaid) with Markdown and JSON exports.
- **Security & Isolation:** Server-side workspace provisioning, SHA-256 token authentication (`X-KIP-Workspace-Token`), fail-closed tenant boundaries, and bounded `ThreadPoolExecutor` admission control.

## Quickstart (Windows PowerShell)

Run from the repository root. Create `.env` from `.env.example` on a fresh install and set `LLM_API_KEY` for Gemini. Keep your existing `.env` when upgrading.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
npm ci --prefix frontend-web
.\scripts\start-dev.ps1
```

Open [KIP](http://127.0.0.1:5173). Run `npm run build --prefix frontend-web` to build the React site for same-origin serving by FastAPI. See the [deployment guide](docs/deployment.md) for storage and index migration details.

## Documentation

- [Implementation tracker](docs/IMPLEMENTATION_TRACKER.md)
- [Final Release Plan](docs/Final-Release-Plan.md)
- [Agent Architecture](docs/Agent-Architecture.md)
- [Technical Case Study](docs/Technical-Case-Study.md)
- [Demo Guide](docs/DEMO_GUIDE.md)
- [Release Notes (v2.0.0)](docs/RELEASE_NOTES_V2.0.0.md)
- [Maintenance Policy](docs/Maintenance-Policy.md)
