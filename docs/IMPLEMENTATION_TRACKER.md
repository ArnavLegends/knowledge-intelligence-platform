# KIP v2.0 implementation tracker and handover

Branch `release/kip-v2.0` · Baseline at takeover `6add174` plus the existing R3/R4 working tree. VERIFIED identifies behavior exercised by a current check. IMPLEMENTED identifies code that is present with a remaining verification gap. INCOMPLETE and BLOCKED record outstanding work.

The P and I sections retain the evidence available at their respective checkpoints. Read the [release closure](#release-closure) for later stabilization results and [current status](CURRENT_STATUS.md#release-verification) for the full sequence of test counts.

## P0 · Correctness, security and reliability

| ID | Requirement | Status | Source and evidence |
|---|---|---|---|
| P0.1 | Authenticated workspace reindex and protected-route review | VERIFIED | `api/v1/documents.py` binds the URL to the authenticated workspace. `tests/test_takeover_regressions.py` exercises both permitted and denied workspace scopes with issued tokens. Document, RAG, retrieval, analytics and agent routes use the workspace dependency. |
| P0.2 | One collection identity across all configured vector operations | IMPLEMENTED | `services/vector_store/manager.py` derives a fixed identity from the base collection, embedding provider, model, dimensions and schema. Both adapters use it consistently. Older collections remain on disk or in Qdrant. Retained sources can be reindexed, and vector-only legacy data needs its original source. |
| P0.3 | Non-destructive replacement and reindex | VERIFIED | `services/indexing/service.py` stages vectors under fresh generation IDs and publishes the SQLite generation after upsert. A failed metadata commit keeps the old source and searchable vectors in `tests/test_stage_b_persistence.py`. |
| P0.4 | Raw-file and index failure rollback | VERIFIED | `services/documents/storage.py` stages files by generation. Failed source writes never activate a document. Failed publication cleans up staged files and points. Metadata generation filters hide unpublished vectors even if cleanup fails. |
| P0.5 | Unified limits and capability reporting | IMPLEMENTED | `core/config.py`, `api/v1/capabilities.py`, `services/indexing/service.py`, `services/agents/orchestrator.py`. Local defaults 100 MiB/1 GiB/200/20,000. Cloud 10 MiB/50 MiB/50/5,000. Explicit overrides can lower ceilings. |
| P0.6 | Windows port conflicts and backend readiness | VERIFIED | `scripts/start-dev.ps1` rejects an occupied port in a controlled socket test, uses Vite strict-port mode and checks a per-launch readiness nonce plus effective settings. The production browser suite starts its own backend. |
| P0.7 | Preserve credentials when connectivity fails | IMPLEMENTED | `frontend-web/src/services/workspace.ts` retains the selected ID, browser session and any legacy credentials during transient failures. Confirmed invalid legacy tokens and explicit disconnect remove the saved association. |
| P0.8 | Workspace-scoped state, scope, requests, and cache | VERIFIED | `frontend-web/src/app/App.tsx`, `components/ui.tsx`, `services/retrieval/service.py`. Screen instances reset on workspace changes, queries and reports use workspace keys, and search cache identities include active index generations. |
| P0.9 | One ledger insertion per calculation | VERIFIED | `services/agents/tools.py`; analytics scenario asserts values from actual deterministic calculations. |
| P0.10 | Parse backend error code and message | VERIFIED | `frontend-web/src/services/api.ts`; the browser suite checks the upload validation message. |
| P0.11 | Opt-in local provisioning with loopback, Host and Origin checks | VERIFIED | `api/v1/workspaces.py`; `tests/test_frontend_auth_integration.py` checks disabled provisioning, untrusted Origin and the loopback path. |
| P0.12 | Actual embedding dimensions and configured Gemini models | VERIFIED | `scripts/diagnose_gemini_provider.py`; live generation passed for `gemini-3.5-flash-lite`, and the real `gemini-embedding-2` adapter returned 768 values. |
| P0.13 | Bounded off-loop ingestion | VERIFIED | `api/v1/documents.py`, `core/async_executor.py`, real browser uploads through the API and Chroma. |
| P0.14 | Upload, extraction, archive expansion, storage, concurrency, embedding limits | IMPLEMENTED | `main.py`, `services/documents/service.py`, PDF parser, indexing and embedding managers. Admission and payload limits cover normal API entry points. Crash-orphan reclamation and maximum-size format stress tests remain open. |

Paths in backend sections are relative to `backend/app/` unless stated otherwise.

## P1 · Agent execution

| Requirement | Status | Source and evidence |
|---|---|---|
| Intent-aware routes for factual, summary, corpus, comparison, contradiction, evidence brief, analytics and mixed analysis | IMPLEMENTED | `services/agents/models.py`, `orchestrator.py`, `tools.py`; explicit modes and recognized task wording. The chat fast path still uses `api/v1/endpoints/rag.py`. |
| Standard factual RAG and Quick direct execution | IMPLEMENTED | `services/rag/service.py`, `services/agents/orchestrator.py`. Quick factual execution bypasses inventory for an unscoped question. |
| Authorized inventory, actual IDs, per-document retrieval, grouped synthesis | VERIFIED | `services/agents/tools.py`, `evidence.py`, `orchestrator.py`. The deterministic browser fixture exercises six source documents and renders six distinct summaries. |
| Selected, represented and uncovered document IDs; partial when required coverage is missing | IMPLEMENTED | `services/agents/orchestrator.py`; passage IDs sent to synthesis determine valid citations, and required uncited documents produce partial status. |
| Bounded corrective retrieval, malformed action repair, deterministic routes and reserved model capacity | IMPLEMENTED | `services/agents/planner.py`, `orchestrator.py`, `policies.py`. One corrective retry for duplicate retrieval, one schema repair with actual malformed text, direct retrieval, and a reserved model call. Completion time for an already-running provider call is limited by the provider and API timeout. |
| Differentiated Quick, Intelligent and Deep budgets | IMPLEMENTED | `services/agents/orchestrator.py`, `api/v1/agents.py`; distinct retrieval, rounds, context, output and timeout budgets. |
| Strict action schemas, workspace-scoped tools and untrusted-context prompt boundaries | VERIFIED | `services/agents/models.py`, `tools.py`, `prompts.py`; backend action schema and isolation tests. |
| Citation validity, claim-support distinction, understandable stopping reasons | IMPLEMENTED | `services/agents/evidence.py`, `frontend-web/src/features/AgentStudio.tsx`. Citation membership is checked, and the passage inspector supports claim review. Semantic entailment is outside the automated checks. |

## P2 · Persistent workspace experience

| Requirement | Status | Source and evidence |
|---|---|---|
| Server-issued workspace IDs and credentials; validate before connected state | VERIFIED | `core/workspace_registry.py`, `api/v1/workspaces.py`, `frontend-web/src/services/workspace.ts`. |
| Refresh/restart restore, original workspace recovery, authorized selector, switching and disconnect | VERIFIED | SQLite grants and recovery credentials tied to the original workspace ID. Playwright reimports recovery JSON and reconnects after a backend restart. |
| Persistent raw files, metadata and vectors on local restart | VERIFIED | SQLite, generation-qualified files and Chroma. `docs/deployment.md` lists the state directories and cloud limits. |
| Bounded workspace conversations and agent report history | VERIFIED | `core/workspace_registry.py`, `api/v1/workspaces.py`, Chat and Studio views. Thirty recent entries of each kind and a 384 KiB limit per entry. |
| Secure browser sessions and compatible token API; keep administrator secrets server-side | VERIFIED | `core/workspace.py`, `api/v1/workspaces.py`, `frontend-web/src/services/api.ts`. `HttpOnly`, strict same-site browser grants and secure cloud cookies. Existing bearer headers remain available. |

## P3 · Data Intelligence

| Requirement | Status | Source and evidence |
|---|---|---|
| Direct analytics API, dataset and sheet selection, preview pages, column types, row and missing counts | VERIFIED | `api/v1/analytics.py`, `services/analytics/engine.py`, `frontend-web/src/features/DataIntelligence.tsx`. Browser preview exercised against CSV, and XLSX parser/backend coverage is in pytest. |
| Deterministic statistics, filter, group, growth, comparison and correlation | VERIFIED | `services/analytics/engine.py`; fixture verifies sum 66, mean and median 16.5, min 12, max 21, growth 75%, Q4 highest, and 25%, 20%, 16.67% consecutive growth. |
| Validated natural language without executable generated code | IMPLEMENTED | `AnalyzeDatasetAction`, `StructuredDataEngine.run`, dataset-only agent route and explicit operation schemas. Agent Studio mixed prose can still contain unsupported model assertions. |
| Calculation records with IDs, dataset, sheet, rows, operation, filters, result and completeness | IMPLEMENTED | `services/analytics/models.py`, `engine.py`, `services/agents/evidence.py`. Scope details are returned for preview, filter, aggregate and period operations. Other operations expose the analyzed row count. |
| Metrics, charts, interactive tables, and report exports from actual results | VERIFIED | `DataIntelligence.tsx`, `ResponseBlockRenderer.tsx`. Browser verifies growth chart and JSON export. |
| Disclose omitted data and cached spreadsheet values; formulas stay inert | IMPLEMENTED | `services/analytics/engine.py`, `services/documents/parsers/xlsx.py`. Row truncation and numeric exclusions are disclosed on relevant operations. Browser acceptance uses CSV, so the full XLSX UI worksheet workflow lacks browser coverage. |

## P4 · Frontend implementation

| Requirement | Status | Source and evidence |
|---|---|---|
| Visual reference adaptation | VERIFIED | The supplied `KIP_v2_UI_Design_References.zip` informed the overview hierarchy, shell, onboarding, library, chat, analytics and mobile navigation. Chromium verified the activity-date filter and captured all six destinations at desktop and mobile widths in both themes. The chart counts current documents by their latest index dates. |
| Modular React, TypeScript, Vite, Tailwind, Query, Recharts and Mermaid | IMPLEMENTED | `frontend-web/src/{app,components,features,services,styles,types}`. See [frontend architecture](Frontend-Architecture.md). |
| Product identity, semantic themes, typography, layout and responsive controls | VERIFIED | `frontend-web/src/styles/index.css`; browser screen matrix includes both themes on desktop and mobile. |
| Overview metrics, latest documents, activity, quick actions, services and onboarding | IMPLEMENTED | `frontend-web/src/app/App.tsx`. Activity comes from saved reports, and source storage displays bytes for active source files. |
| Knowledge Chat history, scope, follow-ups, Markdown, citations, source inspection, copy and export | IMPLEMENTED | `frontend-web/src/features/KnowledgeChat.tsx`, `components/ui.tsx`, RAG API. |
| Agent Studio workflow cards, profiles, examples, report, coverage, evidence, calculations, trace and exports | IMPLEMENTED | `frontend-web/src/features/AgentStudio.tsx`, `services/agents/`. Report JSON includes calculation records, citations and trace. |
| Data Intelligence workspace | IMPLEMENTED | `frontend-web/src/features/DataIntelligence.tsx` as detailed in P3. |
| Document Library drop, multi-file progress, search, filters, status, previews, replace, reindex, retry, delete | VERIFIED | `frontend-web/src/features/DocumentLibrary.tsx`, `api/v1/documents.py`. |
| Settings and System access, recovery, provider configuration, limits, health, theme, app version and diagnostics | IMPLEMENTED | `frontend-web/src/app/App.tsx`, `components/WorkspaceControls.tsx`, capabilities and readiness. Model changes remain server environment settings. |
| Workflow validation, summary formats, suitable documents and depth trade-offs | IMPLEMENTED | `AgentStudio.tsx`, `orchestrator.py`, Data Intelligence dataset filtering. Comparison and contradiction require at least two ready documents. |
| Adaptive Markdown, math, tables, code, metrics, charts, diagrams and citations | IMPLEMENTED | `components/ui.tsx`, `ResponseBlockRenderer.tsx`. Diagrams reflect cited evidence. New indexes preserve the starting page, sheet, slide or row for supported extracts. The browser checks the passage dialog with TXT fixtures. |

## P5 · Efficiency and deployment

| Requirement | Status | Source and evidence |
|---|---|---|
| Preserve free-tier configuration and Gemini models | VERIFIED | `.env.example`, `render.yaml`, live Gemini probe. |
| Reduce redundant calls and prompts; bounded retries, batching and 429 handling | IMPLEMENTED | Direct retrieval, bounded investigation context, embedding and vector batches, and limited retry for Gemini 503. Provider quota errors have a separate response. |
| Attribute estimated versus provider-reported token usage | IMPLEMENTED | `services/agents/evidence.py`, `orchestrator.py`, `models.py`. |
| Local and cloud storage limits documented | VERIFIED | [Deployment guide](deployment.md). Render free hosting has ephemeral local storage. |
| Integrate React production build and preserve Streamlit fallback | IMPLEMENTED | `docker/Dockerfile`, `render.yaml`, `backend/app/main.py`, legacy `frontend/app.py`. The production static build is exercised through FastAPI. The container image build is unverified because the Docker daemon is unavailable. |
| Version and direct dependencies, Windows startup, frontend CI | IMPLEMENTED | `pyproject.toml`, `requirements.txt`, `frontend-web/package*.json`, `.github/workflows/ci.yml`, `scripts/start-dev.ps1`. |

## P6 · Acceptance checkpoint

| Check | Status | Evidence |
|---|---|---|
| Backend pytest, Ruff, format and historical benchmark auditor | VERIFIED | 483 tests passed with three warnings. Ruff passed and the auditor verified all seven historical benchmark artifacts with zero discrepancies. |
| Frontend typecheck, ESLint and production build | VERIFIED | `npm run typecheck`, `npm run lint`, `npm run build`. |
| Independently launched Chromium and real React → FastAPI → parser → Chroma workflow | VERIFIED | `frontend-web/e2e/workspace.spec.ts`, `tests/browser_fixture.py`. Uses installed Playwright Chromium and an isolated SQLite/Chroma tree. |
| Recovery, refresh, restart, isolation, uploads and document management | VERIFIED | Passed in Chromium and targeted backend regression tests. |
| Summaries, comparisons, analytics, charts, diagrams, citations, export and error paths | VERIFIED | Browser interaction coverage and deterministic fixture results. Scripted agent responses exercise integration. Live provider reasoning quality is a separate acceptance question. |
| Deterministic and live provider checks | VERIFIED | Deterministic backend/browser fixtures and the live Gemini generation and embedding probe. |
| Four layout/theme combinations, screenshots and local performance | VERIFIED | Browser outputs in the handover artifact directory. Performance measures include browser and fixture overhead. |

### Recorded results

| Check | Result |
|---|---|
| Backend pytest | 483 passed in 37.89 s using isolated state directories. |
| Ruff | Lint passed and 229 files passed the format check. |
| Historical benchmark auditor and path integrity | Seven artifacts verified with zero discrepancies. The Git diff for historical data, papers and evaluation reports is empty. |
| Frontend typecheck, lint and production build | Passed. Vite reported large bundled chunks. |
| Playwright Chromium | One full acceptance scenario passed in 24.7 s, including a backend stop and restart against the same workspace state. |
| Gemini | Live generation returned a response and the production embedding adapter returned 768 values. |
| Windows startup conflict | The startup script rejected a controlled listener on port 8000 before launching KIP. |
| Container image | The Docker daemon pipe was unavailable. The built React site was exercised through FastAPI's production static route. |

| Fixture measurement | Wall time |
|---|---:|
| Seven-file browser ingestion batch | 1,870 ms |
| 123,393-byte multi-chunk browser upload | 249 ms |
| Scoped browser retrieval and fixture answer | 111 ms |
| Dataset preview and two calculation operations | 450 ms |

The acceptance artifact directory contains 24 sanitized screen captures, `screen-matrix.png`, `analytics-growth.png`, `agent-six-documents.png` and `performance.json`. Timings are single local runs with deterministic providers. The live Gemini probe is separate.

### Root causes closed during acceptance

- The original reindex handler read the URL scope without comparing it to the authenticated workspace. It now checks both before dispatch.
- Chroma selected a dimension-specific collection only for upsert and search, while replacements deleted the old vectors up front. The provider configuration now determines one collection, and SQLite publishes fully staged index generations.
- Mandatory source persistence exposed Windows path-length limits. Retained generation files now use long-path filesystem calls on Windows.
- The previous React restore flow removed credentials on any network error. The browser session and selected workspace now survive transient failures. Data and requests are scoped to each workspace view.
- Recovery export originally minted an alternate credential that authentication did not check. The registry now checks its hash against the same active workspace.
- Browser review caught an overflowing upload control and cramped mobile rows. File inputs remain visually hidden, and mobile library rows display all document actions.

## Intelligence and Scalability milestone

| Work package | Status | Implementation, evidence and remaining work |
| --- | --- | --- |
| I01 Unified routing | INCOMPLETE | `services/intelligence/intent.py`, `chat.py`, and `agents/orchestrator.py` share typed routing. Chat uses one bounded classifier call for indirect document tasks. Complex mixed analysis and reference resolution still need broader coverage. |
| I02 Conversations | INCOMPLETE | `api/v1/conversations.py`, `services/intelligence/conversations.py`, and `KnowledgeChat.tsx` add durable workspace-owned chat, editing, retry, restore, feedback, export, abort, and drafts. Chrome verified older history search, pagination, and deep-link draft restoration past 51 newer threads. Retained older context uses compact question and scope records. |
| I03 Execution and feedback | INCOMPLETE | `services/intelligence/execution.py` records coverage, explicit scope exclusions, provider codes, citations, limitations and calculation IDs. Tests verify a 2-of-20 explanation and failure without fabricated coverage. Full stage timing and failure detail across all tools remain open. |
| I04 Document intelligence | INCOMPLETE | `outlines.py` derives topics and candidate entities across indexed text, stores locatable section excerpts, and allocates Deep evidence across documents before adding depth. Comparison and contradiction require a statement citing two distinct documents. The 6/20/48 fixture verified coverage and continuation. Semantic claim extraction and hierarchical model synthesis remain open. |
| I05 Retrieval | INCOMPLETE | `passages.py`, `lexical.py`, and `rag/service.py` add workspaced and versioned full-text identifier lookup, adjacent passages for contextual questions, selective dense lookup, deduplication, and bounded context. The 200,000-passage fixture returned all 11 identifiers. Calibrated thresholds and representative production relevance comparisons remain open. |
| I06 Response presentation | INCOMPLETE | `rag/service.py`, `calculations.py`, and `KnowledgeChat.tsx` validate source IDs, group evidence by document, and display typed calculation results. Generated factual claims and numbers outside typed calculations still lack comprehensive validation. |
| I07 Persistent ingestion | VERIFIED | `documents/jobs.py`, `job_registry.py`, `api/v1/ingestion.py`, and `DocumentLibrary.tsx` implement durable admission, leases, quota and password states, pause, retry, cancellation, progress, and restart recovery. Backend tests verified resumed checkpoints and browser acceptance verified queued uploads across navigation. |
| I08 Embedding efficiency | VERIFIED | `embeddings/manager.py`, `quota.py`, and `checkpoints.py` add separate credentials, project-wide durable rolling quotas, transactional leases, restart-persistent provider cooldowns, a bounded cache, and an interactive worker slot. Token reservations use actual provider metadata when available and estimates otherwise. Duplicate-heavy fixtures reduced calls from 10 to 1 cold and 0 warm. |
| I09 Local embeddings | INCOMPLETE | `providers/local_onnx.py` provides opt-in BGE CPU inference and a separate collection identity. The same labeled corpus ran on BGE and Gemini. Selection is deployment-wide, and the Ryzen 3 5300U target and per-workspace switching remain unverified. See [local model setup and results](../evaluation/LOCAL_EMBEDDINGS.md). |
| I10 Capacity | INCOMPLETE | `core/config.py`, `documents/storage.py`, `job_registry.py`, and `CapacitySettings.tsx` add the extended profile, disk reservations, version accounting, cleanup, and pagination. The 76.3 MiB CSV smoke and a 2,000-document, 200,000-passage SQLite index passed. A full vector ingest at those counts and full 250 MiB and 10 GiB tests remain open. |
| I11 Extraction | INCOMPLETE | `documents/parsers/` adds encrypted PDF and Office container classification, bounded extraction, completeness, and source locators. Real Poppler and portable Tesseract recognized a scanned page and verified page provenance. Large scanned-file memory behavior remains unverified. |
| I12 Data Intelligence | VERIFIED | `analytics/service.py`, `engine.py`, `cache.py`, and `DataIntelligence.tsx` use authorized source versions independently of embeddings. Tests verified calculations during a quota pause and after restart. The fixture disclosed row limits, and the parsed cache is bounded at 24 MiB. |
| I13 Agent execution | INCOMPLETE | `agents/orchestrator.py` uses profile budgets, uncovered-document correction and continuation, and cooperative cancellation. Deep decomposition, broader validation of corrective retrieval, and cancellation of active upstream SDK calls remain open. |
| I14 Provider reliability | INCOMPLETE | `core/provider_errors.py`, provider adapters, and the conversation API normalize upstream failures and stream real execution phases and the validated final response. Provider token deltas and active HTTP cancellation remain open. |
| I15 Navigation | VERIFIED | `app/navigation.ts`, `App.tsx`, and `workspace.spec.ts` cover refresh, back and forward, deep links, workspace switching, reconnect, draft restore, independent uploads, and direct Vite HMR. |
| I16 Interaction design | INCOMPLETE | `KnowledgeChat.tsx`, `DocumentLibrary.tsx`, `CapacitySettings.tsx` and `styles/index.css` add source groups, retry states, responsive queue controls, profile settings and reduced motion. Browser capture covered six pages in both themes at both sizes. Actual provider usage totals and a full accessibility audit remain open. |
| I17 Performance | INCOMPLETE | `App.tsx`, lazy chart and diagram components, provider managers, and paginated inventory reduce initial work. Building the prior release commit and current tree with Vite 6.4.6 measured 1,142.71 → 237.65 kB minified and 331.36 → 73.19 kB gzipped for entry JavaScript. Corpus vector calls fell from six to zero on ready outlines. A representative concurrency matrix and an end-to-end 10× gain remain unverified. |
| I18 Security and integrity | INCOMPLETE | Authenticated chat, jobs, analytics and vector paths enforce workspace scope. PDF passwords are transient, prompts isolate reference text, and Settings discloses remote processing. Fixtures verify isolation and the Docker ignore rules exclude secrets and runtime state. Container and full adversarial validation remain open. |
| I19 Evaluation | INCOMPLETE | `tests/test_intelligence_pipeline.py`, `evaluation/run_local_embedding_benchmark.py` and `evaluation/run_mixed_format_evaluation.py` add deterministic corpus, mixed-format provenance, OCR, and local-vs-Gemini comparisons. Historical artifacts match HEAD. Live multi-format claim-quality adjudication remains open. |
| I20 Final acceptance | INCOMPLETE | 529 pytest tests, Ruff lint and format, seven historical benchmark artifacts, frontend typecheck, lint, build, three production Chrome tests, and a live Gemini generation probe passed. The Docker client had no reachable Linux daemon, and full-capacity mixed-format vector tests remain open. |

### Measured results

| Deterministic corpus | Per-document vector search path | Saved outline path | Local fixture wall time |
| --- | --- | --- | --- |
| 6 documents | 6 cited, 6 searches | 6 cited, 0 searches | 4.27 ms → 2.45 ms |
| 20 documents | 6 cited, 6 searches | 20 cited, 0 searches | 1.85 ms → 2.89 ms |
| 48 documents | 6 cited, 6 searches | 20 cited, 0 searches | 2.12 ms → 5.00 ms |

Continuing the 48-document run cited another 20 distinct documents. These runs use scripted retrieval and synthesis, and measure unique citation coverage rather than the accuracy of generated claims. The checkpoint test made two calls before a simulated quota interruption, reused one successful result on restart, and made one additional call to complete three inputs with repeated content. A separate workspace required both unique inputs to be computed.

The [passage scale runner](../evaluation/run_passage_scale.py) indexed 2,000 synthetic documents and 200,000 passages in 40.491 s. SQLite occupied 84,111,360 bytes. All 11 identifier queries retrieved the expected document. First lookup took 12.126 ms and the median of the next ten was 6.888 ms. This test used the text index and structural representations with synthetic passages.

The mixed-format BM25 evaluation ran eight labeled retrieval cases and verified nine source references. The run with portable Tesseract added one scanned-PDF case and verified ten references. Both runs achieved 1.00 MRR and recall@5 on the small synthetic corpus. Unique-document precision@5 was 0.643 without OCR and 0.688 with OCR. These results measure retrieval and provenance. [Mixed-format fixtures and commands](../evaluation/MIXED_FORMAT_RETRIEVAL.md)

| Windows ingestion test with Chroma and deterministic embeddings | 74-byte CSV | 80,000,022-byte CSV |
| --- | --- | --- |
| Source rows | 4 | 1,000,000 |
| Admission | 0.032 s | 0.575 s |
| Parse and pause on a simulated provider quota | 1.600 s with cold imports | 0.480 s |
| Analytics during pause | 0.020 s, 4 rows | 0.028 s, 20,000 rows with limit disclosed |
| Resume and publish | 0.110 s, 1 chunk | 2.407 s, 724 chunks |
| Peak process RSS | 181.3 MiB | 205.6 MiB |

The worker was reinstantiated against the same SQLite database and source directory. During the pause the capacity report showed reserved bytes equal to each source size. Publication transferred those bytes to retained storage. These are synthetic single-file runs with an in-memory index.

The live model comparison used 14 synthetic passages and 18 labeled queries. BGE achieved 0.742 overall MRR, 0.917 English MRR and 0.132 cross-language MRR. Gemini achieved 1.000 across those splits on this sample, using two embedding requests. Quantized BGE on an Intel Core i3-10105 ran at 40.32 passages/s with 13.48 ms median warm query latency, about 160 MiB peak RSS, and about 33.1 MiB model files. [Detailed benchmark and commands](../evaluation/LOCAL_EMBEDDINGS.md)

The final production Chrome fixture measured 3.621 s for a seven-file batch, 1.881 s for a 123,393-byte upload, 614 ms for two analytics operations, and 168 ms for a scoped question. The earlier benchmark used synchronous upload. The current upload measurements include durable admission, status polling and publication. A separate live Gemini generation smoke completed one short synthetic prompt in 4.169 s. Two lazy Mermaid chunks still exceed Vite's 500 kB warning threshold.

### Startup and configuration

Use the setup commands below and retain the existing workspace database, document storage directory, and vector store directory. For a separate embedding credential, set `EMBEDDING_API_KEY` in `.env`. For provider-managed quotas, keep the configured RPM, TPM and daily limits at zero. Set `DEPLOYMENT_PROFILE=local_extended` on a trusted local installation when testing the extended ceilings. Use the Settings page to check reserved and retained capacity.

To try BGE, install the pinned model files, set the four local embedding variables shown in `.env.example`, and reindex retained sources using the deployment guide. Use a persistent data volume for deployment. The local queue cannot run while the backend is stopped.

## Release closure

| Work | Result |
| --- | --- |
| F01 Routing | Informal rankings use corpus assessment and a shared rubric. Length and rating constraints stay separate from intent. Regression cases include the five reproduced questions and follow-up variants. |
| F02 Continuity | A saved thread reconciles current inventory, selections and source generations. Tests cover unrelated deletion, replaced evidence, new files, older history, reload and workspace isolation. Deleted excerpts are removed from stored source entries. Generated historical text and previously downloaded exports have separate retention semantics. |
| F03 Evidence | Coverage records distinguish candidate scope, explicit examination, representation and citations. Diagnostics refer to the historical run. Citation checking validates references against supplied evidence. Semantic support still depends on the quality of the cited evidence and generation. |
| F04 Document Library | Browser tests cover visible confirmation, cancellation, paged and filtered bulk selection, and partial failure with retry. Backend regressions verify deletion revokes stale ingestion leases and removes derived passages. |
| F05 Workspaces | Browser tests cover both indicators, keyboard and touch-width interactions, switching, recovery and disconnect. Authorized rename is available. Whole-workspace purge is outside this release. |
| F06 Frontend | Production Chrome exercises desktop, mobile, light and dark. Chat uses one bounded message region and a separate composer. System status describes observed API availability. |
| F07 Operations | The extended launcher returned 250 MiB per upload, 10 GiB per workspace, 2,000 documents and 200,000 chunks through the Vite proxy. The derived-index recovery test uses published passages without an embedding call. |
| F08 Documentation | README, deployment and migration, API reference, feature and architecture guides, evaluation, demo screenshots, maintenance policy and release notes were reconciled. Frozen research remains intact. |
| F09 Hygiene and CI | The release uses v2.0.0 consistently. CI includes backend, frontend, production browser tests and the historical auditor. |
| F10 Local acceptance | 552 backend tests, Ruff lint and format, seven historical benchmark artifacts, frontend typecheck/lint/build and six Chrome scenarios passed. Docker validation was blocked by the missing Linux daemon. |
| F11 Publication | Maintainer-operated and pending at the local documentation audit. The verified stabilization and original documentation commits are `f7a5394` and `dbc34ca`. The release-branch push, CI, PR integration, annotated tag and release are separate steps. [Publication checklist](Final-Release-Plan.md#maintainer-publication) |

### Intelligence requirements at release

| Earlier requirement | Release evidence and boundary |
| --- | --- |
| I01–I03 Routing, threads and coverage | F01–F03 cover reproduced intents, current generations, full-history lookup, scope disclosure and diagnostic follow-ups. Detailed timing for every stage and richer long-history compaction remain open. |
| I04–I06 Document representations, retrieval and answers | F01–F03 verify prepared corpus selection, bounded coverage and citation references. Semantic claim verification, hierarchical model synthesis and broader relevance calibration remain open. |
| I07–I12 Intake, quotas, storage and analytics | F04, F07 and F10 verify deletion safety, resumable ingestion, derived-index recovery, independent analytics and effective capacity settings. Local ONNX and OCR have scoped earlier evidence. Full extended vector ingestion and large scanned-file stress remain open. |
| I13–I16 Agent execution, providers, navigation and UI | F05, F06 and F10 verify bounded workflows, observable status, session and navigation behavior, and desktop/mobile interaction. Active upstream cancellation and a comprehensive accessibility audit remain open. |
| I17–I20 Performance, isolation and evaluation | F08–F10 verify documented fixture conditions, scoped storage and the final local suite. Representative concurrent load, semantic adjudication and container startup remain unverified. F11 requires separate remote CI. |

One live Gemini call assessed six synthetic documents in approximately 7.91 seconds. All six appeared in the assessment context. The output cited two selected files and contained exactly two starred lines. A follow-up diagnostic read the previous execution record. The run verifies the behavior on that input.

The production browser fixture measured 3.621 seconds for a seven-file ingestion, 1.862 seconds for a 123,393-byte upload, 619 ms for two analytics operations and 211 ms for a scoped answer. The initial JavaScript entry measured 248.17 kB minified and 75.84 kB gzipped. These measurements used deterministic providers. [Final browser captures](DEMO_GUIDE.md#screenshots)

## Final documentation audit

The inventory covers all 67 tracked Markdown files (`git ls-files -- '*.md'`) and the root [configuration template](../.env.example). It includes the flagship README, architecture and requirements, API and deployment, product and research roadmaps, release and maintenance records, directory guides, archived batch and recovery handovers, and evaluation and paper records. The audit compared the release documentation with `main` and cross-checked current claims against OpenAPI, the settings model, dependency manifests, CI and the recorded acceptance evidence.

All relative link and image targets resolved. Chrome rendered the README's Mermaid diagram, and all eight production-build screenshot files were visually inspected. The config template loaded in isolation, the four extended profile limits matched the documented values and all 47 documented path/method combinations matched OpenAPI. The offline auditor recomputed all seven frozen benchmark artifacts with zero discrepancies. The local publication review covered the intended history and the documentation changes. An older evaluation audit already in remote release history contains historical absolute file references that only resolved on its original machine. [Historical audit](evaluation/GATE_0_VERIFICATION_AUDIT.md)

## Reproduce locally

From the repository root, use the existing `.env`. A new installation needs the Gemini API key in `.env`.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
npm ci --prefix frontend-web
.\scripts\start-dev.ps1
```

Open `http://127.0.0.1:5173`. To check the same-origin production frontend and the isolated browser fixture:

```powershell
npm run build --prefix frontend-web
Push-Location frontend-web
npx playwright install chromium
npm run test:e2e
Pop-Location
```
