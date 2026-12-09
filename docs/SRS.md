# KIP v2.0 software requirements

This document defines the shipped application contract and its verification boundaries. The [implementation tracker](IMPLEMENTATION_TRACKER.md) records current evidence and remaining milestones.

| Requirement | Functional behavior | Acceptance evidence |
| --- | --- | --- |
| FR-01 Workspace access | Authenticate bearer credentials or browser grants and authorize current workspace scope at every knowledge operation. Recovery restores existing state. | Negative credential, cross-workspace, refresh and reconnect tests. |
| FR-02 Versioned ingestion | Admit authorized uploads under limits, retain source and generation metadata, stage publication, and support preview, reindex, replacement and deletion. | Lifecycle, resource limits, provenance and persistence tests. |
| FR-03 Queue recovery | Persist job state, quota cooldowns and embedding checkpoints. Allow pausing, cancellation, retry and controlled recovery after restart. | Restart and quota fixtures. |
| FR-04 Evidence-grounded retrieval | Retrieve scoped passages by dense relevance or targeted lexical matching. Return evidence and truthful coverage. | Labeled retrieval checks, citation validation and scope tests. |
| FR-05 Conversation continuity | Persist threads and metadata. Reconcile live inventory, previous evidence and explicit selections for new turns. | Conversation regression and production-frontend browser tests. |
| FR-06 Corpus and agent workflows | Bound execution and report required coverage, evidence and limitations, including resumable incomplete work. | Profile, corpus continuation and agent integration fixtures. |
| FR-07 Deterministic analytics | Read authorized CSV, TSV and XLSX datasets by version, execute typed calculations without executing formulas, and disclose truncation and data scope. | Numeric regressions, quota-pause fixtures and browser charts. |
| FR-08 Operator controls | Report active profile, provider mode and health, and allow workspace disconnect and recovery. | Configuration, startup, browser and capacity tests. |
| FR-09 Export and feedback | Export supported conversation or report data. Forward optional public feedback only when an external destination is configured. | Export interaction and endpoint validation tests. |

## Nonfunctional requirements

Workspace isolation fails closed. Provider errors use sanitized messages. Secrets and private source content stay out of logs and public evidence. Retained source, metadata and index migrations require consistent storage. Apply resource limits to execution and extraction, and maintain a stable local reference configuration. Browser interactions expose meaningful status in both themes and across supported viewport sizes.

## Operational scope

Production readiness is limited to the tested single-host and compatible provider configurations. OCR tooling and local embedding assets are optional. Full extended-capacity vector load, broad accessibility and semantic claim adjudication remain outside the verified release envelope. [Historical v1.3 requirements](https://github.com/ArnavLegends/knowledge-intelligence-platform/blob/61c38f1/docs/SRS.md)
