# Knowledge Intelligence Platform (KIP)

**Retrieve. Reason. Verify. Deliver.**

![KIP v2.0.0](https://img.shields.io/badge/KIP-2.0.0-145a7b)
[![MIT license](https://img.shields.io/badge/License-MIT-247a48)](LICENSE)
[![CI](https://github.com/ArnavLegends/knowledge-intelligence-platform/actions/workflows/ci.yml/badge.svg?branch=release%2Fkip-v2.0)](https://github.com/ArnavLegends/knowledge-intelligence-platform/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab)
![React and TypeScript](https://img.shields.io/badge/React-TypeScript-3178c6)

KIP is a workspace-scoped application for asking questions about documents, assessing a library, tracing answers to evidence, and calculating results from datasets. Its primary client is a React application backed by FastAPI, SQLite, retained source files, and a Chroma or Qdrant vector index.

[![KIP overview with indexed documents and knowledge activity](docs/assets/release/overview.webp)](docs/DEMO_GUIDE.md#screenshots)

| Explore | Build and verify |
| --- | --- |
| [What KIP does](#what-kip-does) | [Quickstart](#quickstart) |
| [Architecture](#architecture) | [Configuration and deployment](#configuration-and-deployment) |
| [Walkthrough](#walkthrough) | [Research and evaluation](#research-and-evaluation) |
| [Limits and maintenance](#limits-and-maintenance) | [Documentation](#documentation) |

## What KIP does

A search engine can retrieve good passages while missing most of the documents relevant to a comparison. A chat interface can make that discrepancy hard to see. KIP records which documents were available, selected, covered, represented in synthesis, and cited. For spreadsheet questions it also records the operations and data used to calculate the answer.

KIP started as a retrieval and evidence-grounded generation research project. The v1.x work established reproducible dense retrieval, in-process caching, workspace isolation and provenance. Version 2.0.0 adds persistent conversations and jobs, corpus-level intelligence, reproducible analytics and a React interface. The [release notes](docs/RELEASE_NOTES_V2.0.0.md) record the release state. Stable publication begins the [feature freeze](docs/Maintenance-Policy.md).

| Subsystem | Capabilities |
| --- | --- |
| Knowledge Chat | Persistent scoped conversations, grounded answers, follow-ups, corpus assessment and ranking, citations and expandable execution coverage. |
| Agent Studio | Bounded research, comparison, contradiction analysis, evidence briefs, summaries and corpus overview with Quick, Intelligent and Deep profiles. |
| Document Library | Batch upload, queue and retry controls, explicit OCR, previews, retained versions, replacement, reindexing and confirmed single or bulk deletion. |
| Data Intelligence | Dataset and sheet inspection, filtering, deterministic aggregation and grouping, trends, charts, calculation records and export. |
| Workspaces | Isolated documents, conversations and jobs, browser reconnect, recovery files, regulated local or administrator provisioning, and storage diagnostics. |

## Architecture

```mermaid
flowchart TD
    Browser["React / TypeScript / Vite"] --> API["FastAPI · workspace authorization"]
    API --> Jobs["Ingestion: durable queue and checkpoints"]
    API --> Chat["Chat routing / Agent Studio"]
    API --> Analytics["Deterministic analytics"]
    Jobs --> Sources["Retained source files"]
    Jobs --> SQLite["SQLite: versions, jobs, outlines, passages and conversations"]
    Jobs --> Embedding["Gemini / OpenAI / local ONNX embeddings"]
    Embedding --> Vectors["Chroma or Qdrant"]
    Chat --> SQLite
    Chat --> Vectors
    Chat --> Model["Gemini or OpenAI generation"]
    Analytics --> Sources
```

**Ingestion.** The queue admits a batch under workspace and disk limits, retains source bytes, extracts text and source locators, builds passages and outlines, and embeds chunks. The new index generation is published after successful staging. SQLite-backed job state, leases, embedding quota windows and checkpoints let retriable work resume after restart. A replacement keeps the prior searchable generation available until publication.

**Intelligence.** Chat resolves the current workspace inventory, explicit selections and earlier substantive answers before routing. Factual questions retrieve relevant passages. Corpus assessments apply criteria to authorized document outlines and supporting evidence, disclose incomplete coverage and can resume bounded work. Follow-ups reuse valid references and resolve current evidence where relevant. Execution explanations read an earlier run's record. Output constraints such as a two-line format travel alongside the intent.

**Evidence.** Dense similarity search is paired with workspace- and generation-scoped lexical passage lookup for exact identifiers. Bounded Agent Studio workflows use structured actions, profiles and an evidence ledger. Citation references are checked against supplied evidence and source locators when available. Comparing a reference with the evidence does not establish that every generated claim is semantically supported. [System architecture](docs/Architecture.md) · [Agent architecture](docs/Agent-Architecture.md)

**Analytics.** Data Intelligence reads authorized retained CSV, TSV, XLSX and structured JSON sources. It applies typed operations and renders calculated values or charts. Its bounded parsed-data cache keys results by source version and table. Analytics can continue while a retained upload waits for remote embedding quota, provided its source is available and parseable.

**Workspace lifecycle.** The server authenticates access tokens and browser sessions, then scopes metadata, source reads, indexes and history to the resolved workspace. Recovery credentials restore access to the existing workspace. Removing a document changes current evidence eligibility. [Workspace and deletion behavior](docs/Architecture.md#workspace-lifecycle-and-deletion)

| Format | Extraction and use |
| --- | --- |
| TXT, Markdown | UTF-8 text, including Markdown in linear form. |
| PDF | Embedded text with page provenance. Optional OCR for scanned pages requires Poppler and Tesseract. Authorized PDF passwords are transient. |
| DOCX, PPTX | Word text and supported presentation text including selected notes. Embedded media and some layout structures have limited extraction. |
| CSV, TSV, XLSX, JSON | Searchable text and supported tabular operations. XLSX reads cached cell values without evaluating formulas. Bounded extraction and row sampling can limit results. |

## Walkthrough

1. Start KIP, create or reconnect a workspace, and upload the sample documents.
2. In Knowledge Chat, ask a document question and open a cited source. Follow up on the answer or ask for a ranking across the library and inspect coverage.
3. In Agent Studio, compare documents or ask for an evidence brief. In Data Intelligence, calculate a grouped total or build a trend from a dataset.
4. Use Document Library to check ingestion progress and manage versions. Settings shows workspace access, provider configuration and capacity.

The [demo guide](docs/DEMO_GUIDE.md) includes synthetic inputs and a repeatable walkthrough.

## Quickstart

Use Python 3.12 and Node.js 22 for the reference setup. Create a configuration file on a fresh install and keep the existing file on upgrades.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm ci --prefix frontend-web
.\scripts\start-dev.ps1
```

Set the appropriate server-side keys in `.env` before using live generation or remote embeddings. Open the [React development UI](http://127.0.0.1:5173/) and use the [local API reference](http://127.0.0.1:8000/docs) for interactive API schemas. The development UI proxies API calls to FastAPI. The deployment guide gives [same-origin serving and POSIX setup](docs/deployment.md#same-origin-build) and the [legacy Streamlit startup](docs/deployment.md#legacy-streamlit-client).

## Configuration and deployment

| Setting | Fresh local setup |
| --- | --- |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` | The example selects Gemini with `gemini-3.5-flash-lite` and a blank credential. OpenAI is available with an OpenAI model and key. |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | The example uses Gemini `gemini-embedding-2` with 768 dimensions. OpenAI and opt-in local CPU ONNX embeddings are supported. Changing embedding spaces requires separate collections and reindexing retained sources. |
| `VECTOR_STORE_PROVIDER` | Local reference uses persistent Chroma. Qdrant requires a compatible collection and a server URL, plus an API key for authenticated instances. |
| `WORKSPACE_DB_PATH`, `DOCUMENT_STORAGE_DIR`, `VECTOR_STORE_PERSIST_DIRECTORY` | Preserve the SQLite database, retained sources and local Chroma directory together when moving or backing up a deployment. |
| `DEPLOYMENT_PROFILE` | `cloud`, `local` or `local_extended`. The backend reports active effective limits. |

| Profile | Upload ceiling | Retained source quota | Documents | Indexed chunks |
| --- | ---: | ---: | ---: | ---: |
| Cloud | 10 MiB | 50 MiB | 50 | 5,000 |
| Local | 100 MiB | 1 GiB | 200 | 20,000 |
| Local extended | 250 MiB | 10 GiB | 2,000 | 200,000 |

The table lists configured maximums. Uploads can also be limited by retained versions, pending reservations, available disk space, extraction ceilings and administrator overrides. Extended ceilings are only partially exercised in controlled benchmarks.

FastAPI can serve the built React bundle and API from one origin. The Dockerfile and Render blueprint describe a hosted configuration. Render's free local filesystem is ephemeral, including SQLite and source files even when Qdrant is remote. Remote models can rate-limit or become unavailable. Persistent single-host storage is the reference for keeping workspaces through restarts. [Deployment and storage guide](docs/deployment.md)

## Research and evaluation

KIP's five controlled v1.2 retrieval experiments preserved their datasets, criteria and outcomes. The separate asymmetric formatting pilot used 18 documents and 25 cases. Both control and treatment achieved **0.9133 MRR**. The expanded study used 50 documents and 80 cases.

| Expanded dense control | Value |
| --- | ---: |
| MRR | 0.7623 |
| Hit@1 / Hit@3 / Hit@5 | 0.6875 / 0.8375 / 0.8750 |
| Retrieval P95 | 643 ms |

Cross-encoder reranking reached 0.7762 MRR but failed the full adoption criteria. Hybrid BM25+dense retrieval, sentence-boundary chunking and context optimization also failed their criteria. All five candidates left the original dense research baseline in place. The independent-corpus protocol is a draft without recorded results, and the retained paper material is unpublished. [Frozen baseline](benchmarks/kip_v1_2_expanded_baseline_20261014_112147.json) · [Research history](docs/Research-Roadmap.md) · [Paper records](paper/README.md)

Current engineering measurements use different workloads. A synthetic SQLite text index retrieved all 11 tested identifiers over 200,000 passages. On the 20-document scripted corpus fixture, ready outlines increased unique citation coverage from 6 to 20 and eliminated 6 per-document vector calls. Measured time on that fixture rose from 1.85 to 2.89 ms. These measurements concern lookup and orchestration. [Benchmark conditions and limitations](docs/Benchmarking.md)

Run deterministic verification from the repository root with your virtual environment's Python:

```text
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
python -m evaluation.validate_benchmark_metrics
npm run typecheck --prefix frontend-web
npm run lint --prefix frontend-web
npm run build --prefix frontend-web
npx --prefix frontend-web playwright install chromium
npm run test:e2e --prefix frontend-web
```

The browser suite uses the production frontend and an isolated backend with scripted provider fixtures. See [current status](docs/CURRENT_STATUS.md) for acceptance and optional-provider evidence.

## Limits and maintenance

- Remote generation depends on credentials, quotas and provider availability. Local ONNX can remove the remote embedding dependency, and has a measured English retrieval advantage over its own multilingual results on the small labeled comparison.
- Reference validation verifies linkage to supplied evidence. Human review remains appropriate for claim accuracy and subjective assessments.
- OCR, extraction and analytics have format and resource limits. KIP does not execute spreadsheet formulas.
- SQLite, in-process workers and caches target a bounded single-host deployment. Full extended-scale vector ingestion, representative concurrent workloads and generalization to an independent retrieval corpus remain open.
- Post-release maintenance covers security, provider compatibility, critical bugs, dependencies, reproducibility and documentation. [Maintenance policy](docs/Maintenance-Policy.md)

## Documentation

| Topic | Documents |
| --- | --- |
| Status and decisions | [Current status](docs/CURRENT_STATUS.md) · [Implementation tracker](docs/IMPLEMENTATION_TRACKER.md) · [Release notes](docs/RELEASE_NOTES_V2.0.0.md) · [Engineering history](docs/PROJECT_HISTORY.md) |
| Architecture | [System](docs/Architecture.md) · [Agent execution](docs/Agent-Architecture.md) · [Frontend](docs/Frontend-Architecture.md) · [Requirements](docs/SRS.md) |
| Operation | [API reference](docs/API-Reference.md) · [Deployment](docs/deployment.md) · [Demo guide](docs/DEMO_GUIDE.md) |
| Evidence | [Technical case study](docs/Technical-Case-Study.md) · [Benchmarks](docs/Benchmarking.md) · [Research program](docs/Research-Roadmap.md) |

Maintained by **Arnav Bhatt**. KIP is available under the [MIT License](LICENSE).
