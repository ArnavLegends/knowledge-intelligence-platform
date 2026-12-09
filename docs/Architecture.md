# KIP v2.0 system architecture

KIP keeps workspace authorization, durable state and evidence selection in the application. External generation and embedding adapters are replaceable and receive only the inputs selected for their operation. The application deliberately uses a bounded in-process execution model and SQLite to make a single-host installation practical.

## High-level system architecture

| Component | Responsibility |
| --- | --- |
| [React client](Frontend-Architecture.md) | Workspace session, document and queue management, persistent chat, agent workflows, structured analytics, and source inspection. |
| [FastAPI](../backend/app/main.py) | Authentication, validation, normalized errors, readiness and optional same-origin serving of the React build. |
| [Workspace registry](../backend/app/core/workspace_registry.py) | Workspace identities, credential hashes, browser grants, recovery credentials and workspace-owned reports and conversations. |
| [Document services](../backend/app/services/documents) | Retained bytes, version metadata, indexes, job leases and extraction bounds. |
| [Intelligence services](../backend/app/services/intelligence) | Turn routing, source references, document outlines, exact-identifier retrieval and execution records. |
| [Retrieval and generation](../backend/app/services/rag) | Grounded context assembly, provider call, reference validation and response provenance. |
| [Analytics](../backend/app/services/analytics) | Typed calculations, row-scope disclosure, parsed-data reuse and auditable values. |

## Document ingestion and persistence

Persistent uploads enter a SQLite-backed batch. Admission accounts for retained storage, pending bytes, workspace limits and free disk. Source files are retained atomically. A worker leases eligible records, parses the file within format limits, stages an index generation and writes vectors in batches. SQLite publication exposes the new active version to retrieval. A failed staged generation leaves the prior published version available when replacing or reindexing.

Parser results include source locators where supported, for example a PDF page, presentation slide or worksheet row. SQLite stores an outline and a lexical passage index linked to the published generation. Outlines preserve selected section excerpts, topic hints and candidate entities used to allocate analysis across documents. Cross-document comparison can leverage those summaries and their locators. The data model has no full knowledge graph or hierarchical semantic reasoning engine.

A persistent cache avoids repeating embeddings within the same workspace and configured embedding identity. Checkpoints preserve successful partial batches across retriable stops. The application records rolling provider quota reservations and cooldowns, bounds cache size and holds capacity for interactive operations. Job states expose actionable quota, password and extraction conditions. Cancellation cooperates at bounded stage boundaries.

### Identity and visibility

An upload's SHA-256 content hash identifies its bytes and supports deduplication within a workspace. A replacement retains the logical document ID and records the new content hash. Chunks derive a stable ID from the parsed document identity and chunk number. Published vectors include a generation prefix and the vector adapters derive storage IDs from workspace and chunk identity. Retrieval filters to the authorized workspace and active generation, so staging and replacement do not expose a half-built index. [Chunk identity](../backend/app/services/chunking/service.py) · [Publication](../backend/app/services/indexing/service.py)

The in-memory search cache keys requests by workspace, collection, query vector and filters, and incorporates the active generation set. A write invalidates affected cached results. Durable embedding cache entries and job checkpoints are separate. They reduce provider calls without becoming a searchable source index.

## Conversational intelligence and evidence

On a turn the application resolves the authorized inventory and explicit document scope. Durable conversation records hold turns, generation references and execution metadata. The router selects a direct operation for obvious intent. Genuine strategy ambiguity can trigger one bounded classification request. Output formatting is an independent concern.

Factual retrieval combines dense or targeted lexical evidence with a bounded context. Reused outlines and supporting excerpts make corpus work possible without one vector request for every prepared document. Global assessments report required scope and incomplete work. The [agent architecture](Agent-Architecture.md) describes profile budgets, continuation and evidence collection. Execution explanations reuse recorded coverage, while transformations may reuse prior current evidence or retrieve again when appropriate.

Candidate search scope measures the documents authorized for a search. It does not expose the approximate nearest-neighbor engine's internal visit count. Retrieved evidence, observed examination, synthesis and validated citations are separately attributable when observable. A valid reference establishes a link to known evidence. Semantic support still requires inspection of the excerpt and claim.

## Storage, compatibility and analytics

The selected profile bounds collection and context work. SQLite coordinates workspace IDs, document generations, job and conversation state. Chroma or Qdrant stores scoped vectors. The configured collection identity derives from the base name, provider, model, dimensions and schema. The local ONNX index also incorporates its configured revision. Reindex retained sources after a change of embedding space. [Index migration](deployment.md#local-embedding-setup-and-index-migration)

Analytics reads the authorized source generation or an eligible queued dataset. The pandas and read-only/data-only XLSX paths support bounded, typed inspection, filters, grouping and calculations. Cache keys include generation and sheet identity. Published calculation results include identifiers, row scope, filters and warnings. Data Intelligence can compute during a remote embedding pause. Formula evaluation and model-generated executable code are outside the analytics contract.

## Workspace lifecycle and deletion

A workspace ID identifies scope, with token authentication or an authorized HTTP-only browser session proving access. The registry stores token and recovery hashes and supports revocation. New cloud provisioning is administrator-controlled. Eligible local provisioning is loopback-only. Browser disconnect removes its access grant. Recovery reconnects to existing state. [Provisioning and recovery API](API-Reference.md#workspaces-and-browser-access)

Deleting a document removes retained versions and the document from current retrieval, preview and analytics. Its searchable vector, passage and outline data are removed from the applicable index. Source excerpts for the deleted document are removed from stored history entries. Generated prose and execution metadata may still refer to that document. Conversation deletion is a separate operation. Downloaded exports and earlier backups remain under their holder's control. Evidence from a superseded generation is unavailable for current verification. Bounded embedding cache entries can persist until eviction and are separate from searchable evidence.

## Runtime and deployment boundaries

FastAPI schedules blocking operations in a bounded executor and translates saturation or timeouts into actionable responses. Browser clients also receive sanitized phase or error records for streamed turns. In-process LRU caches and locks support a single backend process. Remote Qdrant does not preserve SQLite metadata or original documents. Production hosting needs HTTPS, persistent storage, restricted administration and separate provider credentials. Optional external feedback has its own configuration and creates a separate retention boundary. [Deployment guide](deployment.md)

The [v1.3 architecture](https://github.com/ArnavLegends/knowledge-intelligence-platform/blob/61c38f1/docs/Architecture.md) records the earlier Streamlit and single-step RAG design.
