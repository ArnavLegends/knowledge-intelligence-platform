# Chronological Engineering History of KIP

## Purpose

This document traces the early engineering decisions in detail and summarizes the transition from v1.3 to the local v2.0.0 release candidate.

It serves as the definitive historical record of architectural decisions, implementation milestones, bug fixes, deployment evolutions, and validation records.

Unlike [Product-Roadmap.md](Product-Roadmap.md) (which is forward-looking) and [Changelog.md](Changelog.md) (which summarizes releases for developers and users), this document traces the detailed engineering journey and technical rationale behind each evolutionary phase.

## From v1.3 to the v2.0 release candidate

| Milestone | Engineering decision |
| --- | --- |
| v1.3, 397-test checkpoint | Keep the v1.2 dense retrieval baseline and improve runtime behavior with bounded offloading and in-process caches. Streamlit was the primary UI. |
| v1.4 baseline, `cdf3067`, 457 tests | Put workspace authentication, source lifecycle and benchmark integrity ahead of new retrieval strategies. |
| v2.0 product acceptance, 483 tests | Keep FastAPI and add a React client that makes sources, workspaces, versions, agent workflows and analytic results visible. |
| v2.0 intelligence milestone, 529 tests | Introduce durable intake and quotas, generation-scoped outlines and lexical passages, and independent analytics. Evaluate specific workloads separately from the frozen retrieval study. |
| v2.0 stabilization, 552 tests | Exercise natural-language ranking, scope changes, safe deletion and browser workspace controls. Record local acceptance and the limits of provider and load evidence. |

The v2.0 lexical lookup was introduced for targeted identifier matching. Broad BM25 and dense fusion remains a rejected treatment in the frozen v1.2 research. [Historical findings](Benchmarking.md#frozen-retrieval-research) · [Release closure](IMPLEMENTATION_TRACKER.md#release-closure)

---

## Evolution Overview & Hierarchy

KIP adheres to the following categorization for its engineering timeline:

1. **Official Release / Tag**: A packaged, tagged semantic release (e.g., `v1.0.0`, `v1.0.1`, `v1.1.0`).
2. **Engineering Milestone**: A coherent body of engineering work achieving a significant architectural or operational objective, grouping related commits without inventing artificial releases.
3. **Commit**: An atomic version-controlled change in the git history.

```text
v0.1.0 — Repository Foundation & Project Planning
  │
v0.2.0 (Phase 1) — Backend Infrastructure & Core Services
  │
v0.2.0 (Phase 2) / v0.3 Foundation — RAG Core Pipeline (Chroma + OpenAI + TXT)
  │
Engineering Milestone — Repository Professionalization & Test Isolation
  │
v1.0.0 — Productionization (Multi-Format, Gemini, Streamlit, Evaluation Harness)
  │
v1.0.1 — Patch: Document Idempotency Wiring
  │
v1.1.0 — Multi-Tenant Cloud Knowledge Layer (Qdrant Cloud, Workspaces, Render)
  │
Engineering Milestone — Cloud Cold-Start, UX Stabilization & Multi-File Indexing
  │
Engineering Milestone — Public Testing Readiness, Feedback API & Authenticated GET Transport
  │
v1.2.0 — Retrieval Intelligence Research & Benchmark Suite (Dense Baseline Retained)
  │
v1.3.0 — Performance Engineering & Concurrency Hardening (In-Memory LRU Caching, Async Offloading, Timeouts)
```

---

## Chronological Timeline

---

### Milestone 1: Repository Foundation & Project Planning

- **Category**: Official Release Milestone (`v0.1.0`)
- **Status**: Completed
- **Period**: 2026-07-19
- **Related Commits**: [`bde42e2`], [`095cf64`], [`2ad1d95`]

#### Objective
Establish a solid engineering foundation for the Knowledge Intelligence Platform. Set up repository architecture, development infrastructure, coding standards, and a comprehensive planning documentation suite prior to writing application code.

#### Implemented
- Initialized Git repository with MIT License, `.gitignore`, and standard directory tree (`backend/`, `frontend/`, `docs/`, `tests/`, `research/`, `benchmarks/`, `evaluation/`, `datasets/`, `examples/`, `docker/`, `configs/`, `assets/`, `scripts/`, `paper/`).
- Authored the core planning documents:
  - [Vision.md](Vision.md): Long-term mission, strategic goals, and engineering philosophy.
  - [SRS.md](SRS.md): Software Requirements Specification covering functional and non-functional requirements.
  - [Architecture.md](Architecture.md): Modular, layered architectural blueprint.
  - [Product-Roadmap.md](Product-Roadmap.md): Multi-version product evolutionary milestones.
  - [Research-Roadmap.md](Research-Roadmap.md): Applied AI systems research framework and evaluation methodology.
  - [Benchmarking.md](Benchmarking.md): Benchmarking lifecycle and metric definitions.
  - [Development-Workflow.md](Development-Workflow.md): Coding conventions, Git workflows, and testing guidelines.
- Configured Python packaging with `pyproject.toml` using `hatchling` and defined `dev` dependencies (`pytest`, `pytest-cov`, `ruff`).
- Set up initial test scaffold (`tests/test_scaffold.py`) to validate directory structures and packaging.

#### Architectural Impact
Established strict component boundaries, clean separation of concerns, and documentation-driven development standards. Defined the future platform as a modular ecosystem rather than a monolithic script.

#### Validation
- Verified initial test suite: `tests/test_scaffold.py` passed cleanly.
- Packaging validated via `pip install -e ".[dev]"`.

#### Documentation / Engineering Outcome
A complete blueprint of technical requirements and architecture ready to transition into backend development without structural uncertainty.

#### Result
The repository structure was locked, documented, and ready for backend service construction.

---

### Milestone 2: Backend Foundation & Infrastructure

- **Category**: Engineering Milestone (`v0.2.0` Phase 1)
- **Status**: Completed
- **Period**: 2026-08-23
- **Related Commits**: [`1bfecd2`], [`40f46b7`], [`a454978`], [`53f1faa`], [`86a3576`], [`40808f4`]

#### Objective
Construct the core FastAPI application infrastructure, centralized settings management, structured logging, centralized exception handling, operational health checks, and a provider-agnostic language model gateway.

#### Implemented
- **FastAPI Scaffold**: Created `backend/app/main.py` with application lifespan management and API router aggregation under `/api/v1`.
- **Central Configuration**: Implemented `backend/app/core/config.py` using `pydantic-settings` to parse environment variables from `.env` with strict type validation. Created `.env.example`.
- **Logging Infrastructure**: Implemented structured JSON/console logging in `backend/app/core/logging.py` and `RequestLoggingMiddleware` in `backend/app/middleware/request_logging.py` to trace HTTP requests, method execution times, and status codes.
- **Error Handling**: Implemented custom exception hierarchy (`AppException`, `NotFoundError`, `BadRequestError`, etc.) in `backend/app/core/exceptions.py` with global FastAPI exception handlers returning consistent JSON error structures.
- **Operational Endpoints**: Created `GET /health` (liveness) and `GET /ready` (readiness) endpoints.
- **LLM Gateway Foundation**: Defined the provider-agnostic interface (`LLMProvider`) in `backend/app/services/llm/base.py`, provider models (`Message`, `LLMRequest`, `LLMResponse`) in `backend/app/services/llm/models.py`, `LLMManager` for provider selection in `backend/app/services/llm/manager.py`, and `OpenAIProvider` in `backend/app/services/llm/providers/openai.py`.

#### Architectural Impact
Isolated low-level vendor SDKs behind internal abstract gateways. Centralized configuration and logging so that business services remain decoupled from environmental specifics.

#### Validation
- Unit tests added and verified: `test_config.py`, `test_logging.py`, `test_exceptions.py`, `test_health.py`, `test_llm.py`.
- Server boot validated via Uvicorn.

#### Documentation / Engineering Outcome
FastAPI operational infrastructure established and verified.

#### Result
The backend platform was capable of starting, routing requests, handling errors gracefully, and executing provider-agnostic LLM calls.

---

### Milestone 3: RAG Core Pipeline (Ingestion, Chunking, Embeddings, ChromaDB, Retrieval, RAG API)

- **Category**: Engineering Milestone (`v0.2.0` Phase 2 / `v0.3.0` Core)
- **Status**: Completed
- **Period**: 2026-09-17
- **Related Commits**: [`3854002`], [`aaeced5`], [`6175b66`], [`7bc7fc9`], [`7fc1d7d`], [`decd3e6`], [`1b9832f`], [`a67fb7f`]

#### Objective
Implement the complete end-to-end Retrieval-Augmented Generation (RAG) backend pipeline for plain-text documents: ingestion, text segmentation, embedding generation, vector storage, similarity search, prompt assembly, and response synthesis.

#### Implemented
- **LLM Application Service & API**: Added `LLMService` (`backend/app/services/llm/service.py`) and `POST /api/v1/llm/generate` endpoint for direct model interaction.
- **Document Ingestion Foundation**: Implemented `DocumentIngestionService` (`backend/app/services/documents/service.py`), parser registry, UTF-8 text parser (`txt.py`), and `POST /api/v1/documents`.
- **Chunking Service**: Implemented `FixedSizeChunker` (`backend/app/services/chunking/chunkers/fixed_size.py`) and `ChunkingService` with configurable `chunk_size` and `chunk_overlap`.
- **Embedding Pipeline**: Implemented `EmbeddingService` (`backend/app/services/embeddings/service.py`), `EmbeddingManager`, and `OpenAIEmbeddingProvider` (`openai.py`).
- **Vector Storage Service**: Implemented `VectorStoreService` (`backend/app/services/vector_store/service.py`), `VectorStoreManager`, and `ChromaVectorStoreProvider` (`chroma.py`) wrapping ChromaDB for persistent or ephemeral vector indexing.
- **Retrieval Pipeline**: Implemented `RetrievalService` (`backend/app/services/retrieval/service.py`) and `POST /api/v1/retrieval/search` supporting top-k ranking and score thresholding.
- **RAG Generation Service**: Implemented `ContextBuilder` (`backend/app/services/rag/context.py`) for deterministic prompt assembly, `RAGService` (`backend/app/services/rag/service.py`), and `POST /api/v1/rag/answer` returning grounded answers with structured source citations. Empty retrieval context was explicitly handled with a predefined honest fallback message.
- **Repo Tooling**: Added `.chroma_data` to `.gitignore` to avoid leaking local test databases.

#### Architectural Impact
Completed the full end-to-end dataflow of RAG:
```text
Upload File → Parser → Normalized Document → Chunker → Chunks → Embedding Service → Embeddings → Vector Store (Chroma)
User Query → Embedding Service → Query Vector → Vector Store Search → Retrieved Chunks → Context Builder → LLM Service → Answer + Sources
```

#### Validation
- Added comprehensive unit tests for each layer: `test_document_ingestion.py`, `test_documents_api.py`, `test_chunking.py`, `test_embeddings.py`, `test_vector_store.py`, `test_retrieval.py`, `test_retrieval_api.py`, `test_rag.py`, `test_rag_api.py`.
- Fixed retrieval validation edge-cases in `a67fb7f`.

#### Documentation / Engineering Outcome
Documented core API endpoints and ingestion data models.

#### Result
A functioning, fully tested local RAG pipeline capable of indexing plain text documents into ChromaDB and answering user queries with OpenAI.

---

### Milestone 4: Repository Professionalization & Test Isolation

- **Category**: Engineering Milestone
- **Status**: Completed
- **Period**: 2026-09-17
- **Related Commits**: [`d09b855`]

#### Objective
Synchronize repository documentation with the implemented v0.3 foundation, purge test artifacts, enforce in-memory test isolation, and ensure no fabricated claims existed in the docs.

#### Implemented
- Configured `tests/conftest.py` to enforce an in-memory ChromaDB client for all automated tests, preventing `.chroma_data` directory creation during testing.
- Removed stray test artifacts from the repository root.
- Reconciled documentation across `README.md`, `docs/Product-Roadmap.md`, `docs/Research-Roadmap.md`, `docs/Architecture.md`, and `docs/Benchmarking.md`.
- Explicitly documented that research baselines were **Baseline / Not Yet Evaluated**.
- Authored initial `docs/API-Reference.md` reflecting the live endpoints.

#### Architectural Impact
Zero disk side-effects during test execution. Complete documentation truthfulness separating implemented capabilities from forward-looking vision.

#### Validation
- Verified entire pytest suite ran with zero filesystem pollution (116/116 tests passing).

#### Documentation / Engineering Outcome
Cleaned documentation hierarchy and verified all links.

#### Result
The repository reached a professional, highly disciplined open-source baseline.

---

### Milestone 5: KIP v1.0.0 — Productionization & Product Release

- **Category**: Official Release (`v1.0.0`)
- **Status**: Completed
- **Period**: 2026-10-07
- **Related Commits**: [`1b8d3f7`]
- **Tag**: `v1.0.0`

#### Objective
Deliver the first production-ready release of KIP: expand document ingestion beyond plain text to Markdown, PDF, and DOCX; integrate Google Gemini for low-cost/free LLM and embedding access; implement deterministic chunk and document identity for idempotency; establish an automated evaluation framework and benchmark dataset; and deliver an interactive Streamlit frontend.

#### Implemented
- **Multi-Format Ingestion**:
  - Implemented `MarkdownParser` (`backend/app/services/documents/parsers/md.py`) for `.md` and `.markdown`.
  - Implemented `PDFParser` (`backend/app/services/documents/parsers/pdf.py`) using `pypdf`.
  - Implemented `DOCXParser` (`backend/app/services/documents/parsers/docx.py`) using `python-docx`.
  - Created extensible `ParserRegistry` (`backend/app/services/documents/parsers/registry.py`).
- **Deterministic Identity & Idempotency**:
  - Document ID generated via SHA-256 hash of raw file bytes (`hashlib.sha256(content).hexdigest()`).
  - Chunk ID generated deterministically from `hashlib.sha256(f"{doc_id}:{chunk_index}".encode()).hexdigest()`.
  - Guaranteed idempotent re-indexing: uploading identical content yields identical IDs.
- **Google Gemini Integration**:
  - Implemented `GeminiProvider` (`backend/app/services/llm/providers/gemini.py`) utilizing Google's `google-genai` SDK (`gemini-2.5-flash`).
  - Implemented `GeminiEmbeddingProvider` (`backend/app/services/embeddings/providers/gemini.py`) utilizing `gemini-embedding-2` (768 dimensions).
- **Evaluation Framework & Benchmark Baseline**:
  - Implemented `evaluation/models.py` defining evaluation metrics (`RetrievalMetrics`, `AnswerMetrics`, `CaseResult`, `BenchmarkResult`).
  - Implemented `evaluation/runner.py` executing mechanical evaluations (hit rate, MRR, keyword coverage, stage latencies) without external network dependencies.
  - Authored deterministic baseline benchmark dataset: `benchmarks/kip_v1_baseline.json` (5 test cases).
- **Streamlit Frontend**:
  - Built interactive single-page application in `frontend/app.py` for uploading documents, querying the knowledge base, and viewing answers with source citations.
- **Dependency Injection Modernization**:
  - Standardized service getters in FastAPI route modules (`get_indexing_service`, `get_retrieval_service`, `get_rag_service`) allowing seamless test overrides.
- **Testing**:
  - Added end-to-end integration tests in `tests/test_e2e_rag.py`, parser tests in `tests/test_parsers.py`, idempotency tests in `tests/test_idempotency.py`, evaluation tests in `tests/test_evaluation.py`, and Gemini unit tests in `tests/test_llm.py` and `tests/test_embeddings.py`.

#### Architectural Impact
Unified multi-provider AI gateway supporting both OpenAI and Google Gemini. Format-agnostic ingestion pipeline producing normalized `Document` objects. Deterministic hashing preventing vector store duplication. Automated evaluation harness separated from external judging LLMs.

#### Validation
- Expanded test suite passed completely (over 180 tests).
- E2E tests verified full flow from upload to retrieved citations without external API calls.

#### Documentation / Engineering Outcome
Recorded engineering milestone in `paper/milestone-record.md`, updated `frontend/README.md`, `benchmarks/README.md`, and `evaluation/README.md`.

#### Result
KIP v1.0.0 was officially released as a multi-format, multi-provider, self-contained RAG application.

---

### Milestone 6: Patch Release v1.0.1 — Document Idempotency Wiring

- **Category**: Official Release Patch (`v1.0.1`)
- **Status**: Completed
- **Period**: 2026-10-07
- **Related Commits**: [`fcdb6b8`]
- **Tag**: `v1.0.1`

#### Objective
Fix document idempotency detection wiring in the document ingestion API to prevent redundant indexing calls when uploading already-indexed content.

#### Implemented
- Updated `backend/app/api/v1/documents.py` to check `indexing_service.document_exists(document.id)` prior to invoking `index_document`.
- When an existing document is detected, the API returns the document metadata with `chunks_indexed=0`, skipping chunking, embedding, and storage.
- Added verification tests in `tests/test_idempotency.py` and `tests/test_documents_api.py`.

#### Architectural Impact
Eliminated redundant vector store writes and wasted embedding API calls for duplicate uploads.

#### Validation
- Verified `test_idempotency.py` and `test_documents_api.py` passed with 100% precision.

#### Documentation / Engineering Outcome
Documented idempotent behavior in API documentation.

#### Result
Idempotent document upload verified and tagged as `v1.0.1`.

---

### Milestone 7: KIP v1.1.0 — Multi-Tenant Cloud Knowledge Layer & Zero-Cost Cloud Deployment

- **Category**: Official Release (`v1.1.0`)
- **Status**: Completed
- **Period**: 2026-10-07
- **Related Commits**: [`6a5d4e6`], [`1a546b6`], [`7c7eefc`]
- **Tag**: `v1.1.0`

#### Objective
Transform KIP from a single-tenant local application into a multi-tenant cloud-ready platform deployable at zero cost ($0 / ₹0) across free-tier cloud infrastructure (Render + Streamlit Community Cloud + Qdrant Cloud Free Tier + Gemini Free Tier).

#### Implemented
- **Multi-Tenant Workspaces**:
  - Implemented workspace token dependency in `backend/app/core/workspace.py` requiring `X-KIP-Workspace-ID` header on all knowledge endpoints.
  - Enforced workspace validation rules (valid high-entropy alphanumeric/urlsafe token).
- **Qdrant Cloud Vector Store Provider**:
  - Implemented `QdrantVectorStoreProvider` (`backend/app/services/vector_store/providers/qdrant.py`) utilizing `qdrant-client`.
  - Implemented payload filtering ensuring queries strictly filter by `workspace_id == requested_workspace_id`.
  - Implemented deterministic UUID5 point IDs: `uuid5(NAMESPACE_URL, f"kip://{workspace_id}/{chunk_id}")` ensuring idempotent point storage and workspace collision prevention.
  - Created payload indexes for efficient tenant-isolated filtering.
- **Workspace Document Management**:
  - Implemented `GET /api/v1/documents` endpoint to list documents, filenames, chunk counts, media types, and sizes belonging strictly to the requesting workspace.
- **Free-Tier Operational Guardrails**:
  - Configured `MAX_DOCUMENTS_PER_WORKSPACE=50` and `MAX_CHUNKS_PER_WORKSPACE=1000` to prevent quota exhaustion on free-tier clusters.
- **Exception Preservation**:
  - Updated `backend/app/core/exceptions.py` to preserve original HTTP status codes from downstream errors rather than flattening them to 500.
- **Eager Workspace Validation**:
  - In commit `7c7eefc`, ensured `workspace_id` is validated before initializing heavy service singletons.
- **Cloud Deployment Infrastructure**:
  - Authored `render.yaml` infrastructure-as-code configuration for Render Web Service.
  - Authored comprehensive [deployment.md](deployment.md).
  - Updated Streamlit frontend to support private workspace tokens, switching workspaces, and listing active documents.

#### Architectural Impact
Single-collection multi-tenancy in Qdrant Cloud with strict payload isolation. Clean dual-vector-store role:
- **ChromaDB**: Retained for local development and fast offline unit/integration testing.
- **Qdrant Cloud**: Cloud production vector store providing persistence across stateless Render instances.

#### Validation
- Authored comprehensive test suite: `tests/test_workspace_multitenancy.py` (356 lines) validating cross-workspace isolation, point ID determinism, and payload filtering.
- Validated error status preservation in `tests/test_exceptions.py`.

#### Documentation / Engineering Outcome
Created `docs/deployment.md` and updated `README.md` with multi-tenant architecture and deployment guidelines.

#### Result
KIP v1.1.0 tagged and released as a production-grade multi-tenant cloud knowledge platform.

---

### Milestone 8: Cloud Cold-Start, UX Stabilization & Multi-File Indexing

- **Category**: Engineering Milestone
- **Status**: Completed
- **Period**: 2026-10-08
- **Related Commits**: [`58038bf`], [`b3d6bf4`], [`64c6562`], [`cc4ee47`]

#### Objective
Harden the deployed platform against operational edge cases: Render free-tier 15-minute cold starts, Streamlit state management across workspace switching, Gemini batch embedding limits, and multi-file document indexing.

#### Implemented
- **Encoding Normalization**: Fixed `.streamlit/config.toml` encoding to standard UTF-8 in `58038bf`.
- **Render Cold-Start Handling**:
  - Implemented health check ping and automatic retry with exponential backoff in `frontend/app.py` (`b3d6bf4`).
  - Added informative user status indicators ("Waking up backend...", "Backend ready") when the free-tier container spins up.
  - Added cold-start tests in `tests/test_frontend.py`.
- **Workspace UX Consistency**:
  - In `64c6562`, resolved state carryover bug: switching or creating a workspace now resets query text, generated answers, retrieved sources, error messages, and upload widget keys.
  - Expanded Top-K slider to range 1–20, ensuring backend retrieval respects the selected value without silent truncation.
  - Improved error reporting for API timeouts and network drops.
- **Gemini Multi-Chunk Embedding Fix & Multi-File Indexing**:
  - In `cc4ee47`, updated `GeminiEmbeddingProvider` (`backend/app/services/embeddings/providers/gemini.py`) to correctly batch chunk texts into Gemini API calls using `types.Content` objects, resolving serialization and rate limit failures when indexing large documents.
  - Supported multi-file upload in Streamlit UI with per-file status badges.
  - Added tests in `tests/test_embeddings.py` (multi-input batch ordering and dimension validation), `tests/test_frontend.py` (multi-file handling), and `tests/test_retrieval.py` (cross-document contributions to a single query).

#### Architectural Impact
Eliminated client-side crashes during backend sleep cycles; enabled batch embedding compatibility with the Google GenAI SDK; established verified cross-document multi-chunk retrieval within workspace boundaries.

#### Validation
- Cold-start simulation tests passed in `test_frontend.py`.
- Gemini batch embedding tests passed in `test_embeddings.py`.
- Cross-document retrieval test verified in `test_retrieval.py`.

#### Documentation / Engineering Outcome
Updated UI documentation and verified multi-document RAG capabilities.

#### Result
The cloud-deployed application became robust against cold starts, multi-document indexing, and interactive workspace transitions.

---

### Milestone 9: Public Testing Readiness, Feedback System & Authenticated GET Transport

- **Category**: Engineering Milestone
- **Status**: Completed
- **Period**: 2026-10-08
- **Related Commits**: [`09842ef`], [`ce1c42a`]

#### Objective
Finalize KIP v1.1 for public community evaluation: add orientation guidance for first-time visitors, provide structured test workflows, and implement a zero-cost, persistent feedback submission pipeline that routes submissions to Google Sheets without storing state on ephemeral Render instances.

#### Implemented
- **Public Testing Orientation**:
  - Added "Welcome to KIP" orientation card to `frontend/app.py`.
  - Added suggested test steps (single doc, cross-doc, unanswerable query, citation check) and feedback collection card.
- **Feedback REST API**:
  - Implemented `POST /api/v1/feedback` in `backend/app/api/v1/feedback.py`.
  - Validated feedback category (`Bug`, `Incorrect Answer`, `Retrieval`, `UX`, `Performance`, `Improvement Idea`, `Other`).
  - Enforced non-empty message with maximum 30-word limit.
  - Accepted optional `workspace_id`.
- **Authenticated GET Webhook Transport**:
  - Diagnosed that Google Apps Script web apps on free Google accounts consistently return HTTP 404 on `doPost` before reaching the runtime script.
  - Refactored backend transport in `ce1c42a`: FastAPI receives public `POST /api/v1/feedback`, validates payload, then dispatches an authenticated HTTPS `GET` request with query parameters to Google Apps Script `doGet()`.
  - Configured shared secret token authentication via `FEEDBACK_WEBHOOK_TOKEN` and destination URL via `FEEDBACK_WEBHOOK_URL`.
  - Apps Script validates token, category, message, and word count, appends row to Google Sheet, and returns HTTP 200 `OK`.
  - Guarded against missing configuration: returns HTTP 503 `feedback_destination_unconfigured`.
  - Redacted secrets and URLs from all logs and error responses.
- **Testing**:
  - Comprehensive unit test suite in `tests/test_feedback_api.py` (14 tests covering validation, word counts, missing configs, delivery errors, timeouts, token security).
  - Frontend feedback tests in `tests/test_frontend.py`.

#### Architectural Impact
Zero-cost, serverless, persistent feedback loop:
```text
Public User (Streamlit / API)
        │ POST /api/v1/feedback
        ▼
FastAPI (Validates category, message ≤ 30 words, optional workspace)
        │ Authenticated HTTPS GET (with token & params)
        ▼
Google Apps Script (doGet handler validates secret token)
        │
        ▼
Google Sheet (Appends row: timestamp, category, message, workspace, word count)
```

#### Validation
- End-to-end verified with live Apps Script execution creating rows in Google Sheets.
- Unit test suite: 14/14 tests passed in `test_feedback_api.py`.
- Full pytest suite: 245/245 tests passed.

#### Documentation / Engineering Outcome
Updated `.env.example`, documented feedback architecture, and established public testing guidelines.

#### Result
The v1.1 platform reached complete feature-freeze and operational readiness for public testing.

---

### Milestone 10: Documentation Reconciliation & Complete Project History Audit

- **Category**: Current Engineering Milestone
- **Status**: Completed
- **Period**: 2026-10-08
- **Related Commits**: Working Tree Documentation Synchronization

#### Objective
Reconcile the entire documentation suite to eliminate historical blanks, remove obsolete claims (such as old feedback POST architecture, stale test counts, or future features described as current), synchronize all architecture diagrams, and ensure the repository tells one coherent, technically accurate story from inception to frozen v1.1.

#### Implemented
- Created canonical `docs/PROJECT_HISTORY.md` mapping all 28 git commits to 9 distinct milestones.
- Created canonical `docs/CURRENT_STATUS.md` establishing the frozen v1.1 state, test metrics, and boundaries.
- Overhauled `README.md` to represent current reality (multi-tenant, Qdrant/Chroma, Gemini/OpenAI, authenticated GET feedback, public testing guide, honest limitations).
- Overhauled `docs/Changelog.md` to chronologically document all releases and milestones without gaps.
- Converted `docs/Product-Roadmap.md` to be strictly forward-looking, summarizing historical work and positioning v1.2 Retrieval Intelligence as the next phase.
- Synchronized `docs/Architecture.md`, `docs/deployment.md`, `docs/API-Reference.md`, `docs/Benchmarking.md`, `docs/Research-Roadmap.md`, and subsystem READMEs.
- Globally audited and purged references to obsolete JSON POST webhook transport.

#### Architectural Impact
Documentation is established as a synchronized, verified engineering artifact reflecting real implementation reality.

#### Validation
- Global grep searches verified zero remaining references to stale POST webhook transport, obsolete versions, or fabricated claims.
- Verified test suite status (245/245 tests passing).

#### Result
Complete repository documentation coherence achieved.

---

### Milestone 11: KIP v1.2 Research Preparation & Controlled Gemini Input-Formatting Experiment

- **Category**: Engineering & Applied Research Milestone
- **Status**: Completed
- **Period**: 2026-10-14
- **Related Commits**: Active Research Milestone / Working Tree

#### Objective
Establish a reproducible, scientifically disciplined research baseline for KIP v1.2, address degenerate top-5 evaluation metrics from the 3-document v1.1 baseline, and execute a controlled empirical evaluation of Gemini Embedding 2 input formatting (raw text vs Google's documented asymmetric question-answering task formatting).

#### Implemented
- **Evaluation Harness Modernization**:
  - Derived deterministic SHA-256 ground-truth document IDs matching `DocumentIngestionService`.
  - Added explicit workspace propagation in `EvaluationRunner` to prevent workspace leakage or default fallbacks.
  - Added `retrieval_error` visibility in `RetrievalMetrics` to separate infrastructure failures from retrieval misses.
  - Updated `BenchmarkResult` to exclude unlabelled cases from Hit Rate and MRR aggregation.
  - Added fine-grained metrics: `hit_at_1`, `hit_at_3`, `retrieved_chunk_ids`, `expected_chunk_ids` in `RetrievalMetrics`, and `hit_rate_at_1`, `hit_rate_at_3`, `hit_rate_at_5` in `BenchmarkResult`.
  - Enabled pure retrieval evaluation (`rag_service=None`) to isolate vector retrieval mechanics and eliminate redundant LLM generation calls.
- **Provider-Neutral Ingestion & Query Formatting Hooks**:
  - Implemented optional `doc_formatter` in `EmbeddingService` to format text passed to the embedding model while strictly preserving raw chunk text in payload metadata (`meta["text"]`) for storage and provenance.
  - Implemented optional `query_formatter` in `RetrievalService` to format query text passed to the embedding model.
- **Corpus & Benchmark Expansion**:
  - Created expanded 18-document reference corpus in `benchmarks/corpus_v1_2/` (14 core architecture documents + 4 adversarial distractors) using LF-only line endings. Under 1000/200 fixed chunking, each document forms 1 chunk, allowing top-5 retrieval to evaluate ~28% of corpus candidates (resolving the v1.1 degenerate 5/3 coverage).
  - Preserved original 3-document corpus in `benchmarks/corpus/` to protect v1.1 baseline reproducibility.
  - Created 25-case evaluation benchmark in `benchmarks/kip_v1_2_benchmark.json` covering exact token lookup, semantic paraphrase, and distractor disambiguation.
- **Controlled Experiment Execution (`evaluation/run_v1_2_formatting_experiment.py`)**:
  - Executed controlled comparison using live `gemini-embedding-2` (768 dimensions) across isolated Qdrant collections:
    - Control: `kip_eval_v1_2_control` (unmodified raw query and chunk text).
    - Treatment: `kip_eval_v1_2_formatted` (asymmetric formatting: `task: question answering | query: {query}` and `title: none | text: {chunk}`).
    - In accordance with Google's official documentation, no unsupported `task_type` API parameter was passed.
  - Saved timestamped result artifacts:
    - `benchmarks/kip_v1_2_formatting_control_20261014_094111.json`
    - `benchmarks/kip_v1_2_formatting_treatment_20261014_094111.json`

#### Empirical Results
- **Control (Raw Text)**: Hit Rate@1: 0.8400 (21/25), Hit Rate@3: 1.0000 (25/25), Hit Rate@5: 1.0000 (25/25), MRR: 0.9133, Mean Latency: 556.89 ms.
- **Treatment (Formatted Text)**: Hit Rate@1: 0.8400 (21/25), Hit Rate@3: 1.0000 (25/25), Hit Rate@5: 1.0000 (25/25), MRR: 0.9133, Mean Latency: 536.51 ms.
- **Paired Query Comparison**: 23/25 queries (92%) exhibited identical ranks. 1 query improved (`v12-017`: rank 2 -> rank 1); 1 query degraded (`v12-010`: rank 1 -> rank 2). Net MRR delta: +0.0000.

#### Architectural Impact & Engineering Decision
- Because the aggregate retrieval performance was exactly neutral on this benchmark, **raw-text embedding is retained as the production default**, avoiding unnecessary prompt token overhead.
- Formatter hooks remain in the production codebase as provider-neutral extension points.
- **Pilot Limitations Recognized**: The evaluation covers 25 queries and 18 documents. Saturated top-3 and top-5 retrieval (1.0000) indicates that larger, multi-domain benchmarks are required to differentiate future retrieval enhancements (such as hybrid BM25 + dense search and cross-encoder reranking). The ~20 ms latency delta is within normal cloud network variance and is not claimed as statistically meaningful.

#### Validation
- Automated test suite expanded from 245 to **267 automated tests** (267/267 passing), verifying corpus integrity, benchmark loading, formatter hooks, and fine-grained metric computations.

---

### Milestone 12: KIP v1.2 Expanded Retrieval Research Cycle & Benchmark Suite

- **Category**: Engineering & Applied Research Milestone (`v1.2.0`)
- **Status**: Completed
- **Period**: 2026-10-14
- **Related Commits**: `benchmarks/corpus_v1_2_expanded/`, `evaluation/validate_benchmark_metrics.py`, `docs/evaluation/`

#### Objective
Systematically evaluate retrieval enhancements against an expanded multi-topic benchmark, moving beyond the 25-case pilot to evaluate candidate retrieval techniques across 50 documents and 80 labelled cases spanning six categories.

#### Implemented & Evaluated
- **Expanded Evaluation Infrastructure**:
  - Curated 50-document reference corpus (`benchmarks/corpus_v1_2_expanded/`) and 80-case ground-truth benchmark across six categories (exact token, semantic paraphrase, cross-document, multi-concept, adversarial distractor, unanswerable).
  - Established canonical frozen dense baseline on Google Gemini `gemini-embedding-2` (768 dims) + Qdrant Cloud (`benchmarks/kip_v1_2_expanded_baseline_20261014_112147.json`):
    - **MRR: 0.7623 | Hit@1: 0.6875 | Hit@3: 0.8375 | Hit@5: 0.8750**
- **Five Candidate Techniques Evaluated**:
  1. *Asymmetric Input Formatting*: Neutral (MRR 0.9133 on 25-case pilot); raw-text embedding retained.
  2. *Cross-Encoder Reranking*: Did not meet preregistered improvement criteria; rejected.
  3. *Hybrid BM25 + Dense Retrieval*: Did not outperform dense baseline; rejected.
  4. *Sentence-Boundary Chunking*: Did not satisfy adoption criteria; rejected.
  5. *Context Optimization*: Did not satisfy adoption criteria; rejected.
- **Metric Auditor**:
  - Implemented `evaluation/validate_benchmark_metrics.py` and unit tests in `tests/test_benchmark_audit.py` to prevent regression and ensure exact metric recalculation matches committed artifacts.

#### Empirical Decision
All five candidate techniques were rejected under the preregistered research protocol. **Dense whole-document retrieval is retained as the production standard**. All negative findings and analysis reports (`v1.2_research_synthesis.md`, `v1.2_failure_analysis.md`) were permanently archived for scientific reproducibility.

#### Validation
- Automated test suite expanded to **275 tests**, with all 8 benchmark audit tests passing with zero discrepancies.

---

### Milestone 13: KIP v1.3 Performance Engineering & Concurrency Hardening

- **Category**: Official Release Milestone (`v1.3.0`)
- **Status**: Completed
- **Period**: 2026-10-15
- **Related Commits**: Working tree / performance engineering batch

#### Objective
Implement a zero-cost, in-memory caching layer, thread-pool offloading for blocking AI operations, endpoint timeout protection, and structured latency telemetry without introducing paid cloud infrastructure (e.g., Redis).

#### Implemented
- **In-Memory Caching Foundation**:
  - Pure Python thread-safe generic LRU cache (`LRUCache`) using `collections.OrderedDict` + `threading.RLock`.
  - `EmbeddingCache`: Keyed by SHA-256 of `(normalized_text, model, dimensions)`. Single query embeddings look up cache; bulk indexing bypasses it. Repeated queries drop provider calls to 0 (100% reduction) and p50 latency to 0.01 ms.
  - `SearchCache`: Multi-tenant, TTL-backed vector search cache keyed by SHA-256 of `(workspace_id, collection, vector_hash, top_k, threshold, document_id, canonical_filters)`. Includes workspace- and document-level invalidation hooks automatically called on document indexing and deletion.
- **Async Thread-Pool Offloading & Timeouts**:
  - Implemented `run_blocking` in `app.core.async_executor` using a bounded process-level `ThreadPoolExecutor` (`RETRIEVAL_EXECUTOR_WORKERS=4`).
  - Offloaded blocking Gemini and Qdrant network calls from FastAPI's async event loop, preventing event-loop freezing under concurrent requests.
  - Enforced wall-clock timeout budgets on `/api/v1/retrieval/search` and `/api/v1/rag/answer`, mapping hung calls to HTTP 504 Gateway Timeout.
  - Registered graceful thread-pool termination (`shutdown_executor`) in application `lifespan`.
- **Production Observability**:
  - Structured latency telemetry (`embed_ms`, `search_ms`, `total_ms`) and cache hit/miss statuses logged at `INFO` level for visibility under Render's production `LOG_LEVEL=INFO`.
- **Cross-Platform Test Stabilization**:
  - Configured `--basetemp=.pytest_temp` in `pyproject.toml` and `.gitignore` to resolve Windows symlink cleanup permission issues.

#### Architectural Impact
- Zero external infrastructure cost preserved (no Redis, no paid hosting).
- Repeated queries execute in <0.05 ms locally.
- Concurrency safety improved by decoupling blocking I/O from the async event loop.
- Guardrail: Realistic scale and high-concurrency testing remain scheduled for the v1.7 development checkpoint.

#### Validation
- Automated test suite expanded to **396 automated tests** (396/396 passing, 100% pass rate).
- Full benchmark audit re-executed: 8/8 suites passing with zero material discrepancies.
- Clean Ruff linting and formatting across `backend` and `tests`.
