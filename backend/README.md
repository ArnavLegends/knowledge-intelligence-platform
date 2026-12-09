# Backend

This directory contains the FastAPI backend and AI service layer for the Knowledge Intelligence Platform (KIP).

## v2.0 responsibilities

- `app/api/` exposes versioned routes under `/api/v1`. The process health and readiness probes are `/health` and `/ready`.
- `app/core/` owns typed configuration, authentication dependencies, bounded provider offloading, timeouts and error handling. The workspace ID identifies the scope. A workspace credential or an authorized browser session proves access.
- `app/services/` handles durable ingestion and source generations, embeddings, workspace-scoped vector retrieval, grounded generation, conversation continuity and deterministic analytics. Provider and vector-store options are documented in the [deployment guide](../docs/deployment.md).
- The optional feedback adapter forwards validated feedback over HTTPS. The configuration template uses authenticated POST, with legacy GET available for compatible deployments.

The current acceptance checkpoint records 552 backend tests. The 397-test checkpoint covered v1.3 performance engineering, including bounded caches, provider offloading and timeout handling. [Acceptance history](../docs/CURRENT_STATUS.md)

## Related Documentation

- [Architecture](../docs/Architecture.md)
- [API Reference](../docs/API-Reference.md)
- [Deployment Guide](../docs/deployment.md)
- [Product Roadmap](../docs/Product-Roadmap.md)
- [Project History](../docs/PROJECT_HISTORY.md)
- [Current Status](../docs/CURRENT_STATUS.md)

## Persistent document intake

Submit files to `/api/v1/ingestion/batches` as repeated multipart `files` fields.
The backend streams each source into workspace-scoped storage and records the
accepted batch in SQLite before responding. Keep the workspace database, source
directory, and local vector directory on persistent storage. Use one backend
worker per local deployment. Processing runs while the backend is awake. Jobs
stay queued while it is stopped or a hosted instance is suspended. After it
restarts, it can reclaim expired worker leases after 90 seconds and resume from
saved embedding batches. Passwords for restricted PDFs stay in memory for a
single parsing attempt and may need to be entered again after a restart.

`DEPLOYMENT_PROFILE=cloud` is the default. `local` enables 100 MiB uploads and up
to 1 GiB of retained workspace sources. `local_extended` opts into configurable
engineering targets of 250 MiB per file, 10 GiB of sources, 2,000 documents and
200,000 indexed chunks. Large-file limits also depend on format-specific parser
budgets, available disk space, and the vector store. Use `/api/v1/storage/capacity`
to inspect source accounting, indexed chunks, queued reservations and disk space.
Explicit cleanup removes only abandoned staging artifacts and cancelled sources.
Use a historical version's delete endpoint to free retained version space.

CSV and TSV parsing reads bounded ranges from the retained file. Other semantic
parsers process one source at a time with format-specific limits. Deterministic
analytics opens source files directly and can run on validated datasets while
semantic indexing is queued or quota-paused. Calculations disclose row or column
limits and include the source generation used.

### Embedding quotas

Set `EMBEDDING_QUOTA_PROJECT` to the same deployment label for processes that
share a provider project. A blank label shares one default scope per provider.
The label is separate from provider credentials. Processes using the same
SQLite file share rolling minute and day budgets per model, project-level
concurrency slots, and provider-reported retry deadlines. Limits account for
requests made through KIP. Set request and token budgets using the allowance
for the deployment. Zero leaves that quota to the provider. Background work
reserves headroom for interactive queries when the configured limits allow it.
Token reservations use a UTF-8 byte estimate and reconcile to provider counts
when supplied. Retry responses release workers so queued files can resume later.
