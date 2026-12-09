# Tests

This directory contains the full automated test suite for the Knowledge Intelligence Platform.

## v2.0 acceptance

The final backend acceptance run recorded **552 passing tests** and three non-fatal dependency or Qdrant warnings. Ruff lint and format checks passed. Production Chrome scenarios, the live Gemini smoke test and the historical benchmark audit are recorded separately. [Acceptance history](../docs/CURRENT_STATUS.md)

## Test Coverage by Subsystem

| Subsystem | Examples |
|-----------|---------|
| Scaffold / infrastructure | Project structure, imports, configuration loading |
| Document parsers | Text, PDF, Office, delimited and JSON extraction, validation and resource limits |
| Chunking | Fixed-size character chunker, overlap, idempotency, sentence chunker evaluations |
| Embedding providers | Gemini (1:1 Content/Part batching), OpenAI mock, cached embedding lookups |
| Vector stores | ChromaDB insert/search/delete, Qdrant Cloud integration, deterministic UUID5 points |
| In-Memory Caching | Thread-safe LRU search cache, embedding cache, TTL expiry, workspace invalidation |
| Concurrency & Offloading | Thread-pool offloading (`run_blocking`), non-blocking FastAPI async handlers |
| Timeouts & Error Mapping | Per-provider timeout enforcement, HTTP 504 Gateway Timeout mappings |
| Backend API endpoints | `/health`, `/ready`, `/documents` (POST + GET), `/retrieval/search`, `/rag/answer`, `/llm/generate`, `/feedback` |
| Multi-tenancy | Scoped workspace authorization, cross-workspace isolation and quota enforcement |
| Evaluation harness | `BenchmarkCase`, `BenchmarkDataset`, `evaluation/runner.py` hit rate, MRR, keyword coverage |
| Benchmark integrity | 50-document expanded corpus consistency, SHA-256 ID validation, 80-case uniqueness |
| Feedback API | Schema validation, 30-word limit, category enforcement and transport compatibility |
| Durable storage and intelligence | Resume, generations, derived-index recovery, deletion safety, conversation continuity and evidence coverage |

## Running Tests

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m pytest -q
```

With coverage:

```bash
pytest --cov --cov-report=term-missing
```

Targeted (example — single module):

```bash
pytest tests/test_cache.py -v
```

## Development Milestone

- **v0.1:** Testing framework established with scaffold validation tests.
- **v0.2:** Backend service unit tests added.
- **v0.3:** RAG pipeline integration tests (chunking, embeddings, retrieval) added.
- **v1.0:** Evaluation harness tests, multi-format parser tests, and API endpoint tests added. Test count reached ~116.
- **v1.1:** Multi-tenancy isolation tests, Qdrant integration tests, workspace quota tests, feedback API tests added (245 tests).
- **v1.2:** Retrieval research tests: expanded corpus integrity, 80-case benchmark validation, candidate algorithm tests (285+ tests).
- **v1.3:** 397 passing tests at the performance-engineering checkpoint, covering in-memory caches, thread-pool offloading, timeouts, telemetry and concurrency.
- **v1.4 to v2.0:** The recorded checkpoints progressed through 457, 483, 529 and 552 passing tests. [Checkpoint definitions](../docs/CURRENT_STATUS.md)

## Related Documentation

- [Development Workflow](../docs/Development-Workflow.md)
- [Software Requirements Specification](../docs/SRS.md)
- [Benchmarking & Evaluation](../docs/Benchmarking.md)

