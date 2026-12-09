# KIP v2.0 technical case study

KIP grew from a retrieved-passage answer pipeline into a workspace-aware system for questions, comparisons and calculations. The central challenge was making the scope of each answer visible and actionable when source availability changes.

## From top-k relevance to corpus coverage

A top-k search can answer a question with one good source. Ranking a library requires evidence for every candidate or an explicit provisional result. KIP now routes these tasks along distinct execution paths. Corpus workflows use prepared outlines with source locators and allocate retrieval work to gaps. On a 20-document deterministic fixture, this changed six unique cited documents with six vector searches to twenty with none. Wall time increased from 1.85 to 2.89 ms while the fixture performed broader coverage work. The test exercises scheduling, evidence assembly and citation linkage. [Benchmark details](Benchmarking.md)

## Durable sources and independent analytics

The original search index alone could not support replacement, recovery or reproducible calculations. SQLite now records job and generation state and documents retain source bytes. An upload can publish a new index generation only after staging succeeds. Job leases, provider quota reservations and embedding checkpoints reduce repeated work after recoverable interruptions. Analytics reads the retained source with typed operations, so a dataset can be useful while its vectors wait for quota.

## Scope, generations and conversation history

Persistent conversation references coexist with a live inventory. Follow-ups can use valid prior findings, reopen current evidence, or explain a historical decision without broadening an explicit scope. Source deletion changes what can be verified today. Earlier generated text remains in the history under the retention policy. [Deletion and retention](Architecture.md#workspace-lifecycle-and-deletion)

## Deployment and research boundaries

The application retains FastAPI, SQLite and bounded in-process execution. Its React client exposes state that used to be implicit, including citations, ingestion progress and coverage. A single-host installation provides durable storage without requiring separate orchestration services. A two-thousand-document lexical test and small labeled local-versus-remote embedding study quantify specific trade-offs. Full vector ingestion at that corpus size and generalization to a new benchmark remain open.

The retained v1.2 research contains five neutral or negative adoption results. The current product uses targeted lexical evidence to solve exact identifier lookup. That design decision does not convert the earlier generic fusion experiment into a positive result. [Historical research synthesis](evaluation/v1.2_research_synthesis.md)

## What the final acceptance establishes

The scripted Chrome suite demonstrates that persisted scope, browser access, document changes and typed calculations work together through the production UI. A separate live Gemini call selected and represented six synthetic documents and returned the requested two starred lines with two citations. That checks one end-to-end model behavior. Repeated provider trials and independent-corpus claim evaluation remain open. [Verification record](IMPLEMENTATION_TRACKER.md#release-closure)
