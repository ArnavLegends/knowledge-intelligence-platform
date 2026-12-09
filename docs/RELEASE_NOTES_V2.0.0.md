# KIP v2.0.0 release notes

**Target version** `v2.0.0` · **Release branch** `release/kip-v2.0`

These notes describe the locally verified release candidate. The release branch passed 552 backend tests and six production Chrome scenarios. Stable publication is a separate maintainer step. [Acceptance evidence](IMPLEMENTATION_TRACKER.md#release-closure) · [Publication checklist](Final-Release-Plan.md#maintainer-publication)

## What changed

- React replaces Streamlit as the reference client, with persistent conversations, Agent Studio, Data Intelligence, a document library and workspace settings. Streamlit remains a legacy client.
- Knowledge Chat recognizes informal corpus requests and tracks ranking coverage, evidence, historical explanations and answer-format constraints. New turns resolve the authorized corpus and keep explicit scope restrictions.
- The library supports persistent multi-file ingestion, quota and restart recovery, and confirmed single or bulk deletion with per-item results. Workspace menus provide access controls, including recovery, renaming and disconnect.
- Document metadata and raw versions remain available through local restart. Staged publication guards replacements. Outlines, lexical passages and citations identify document versions and locations.
- Data Intelligence computes from structured files through typed operations, including available sources awaiting embeddings. Optional local CPU embeddings are available alongside Gemini and OpenAI.
- Effective storage profiles, source limits, deployment requirements and benchmark boundaries are documented in the repository.

## Upgrading

Keep the workspace SQLite database, retained source storage and Chroma directory or compatible remote index. If changing the embedding model or provider, choose an appropriate new collection and reindex retained sources. [Startup and migration instructions](deployment.md)

## Verification and limits

See the [acceptance record](CURRENT_STATUS.md#release-verification) for deterministic, live-provider and container results. The [historical audit](Benchmarking.md#frozen-retrieval-research) preserves all seven v1.2 result artifacts. Full extended-capacity vector ingestion, general-purpose semantic citation validation and independent-corpus generalization remain outside current evidence. The post-release project follows its [maintenance policy](Maintenance-Policy.md).
