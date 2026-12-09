# KIP v2.0 agent and chat execution

Chat and Agent Studio share evidence and execution infrastructure. Chat can route directly to retrieval, deterministic analytics, a local explanation, a bounded transformation or a scoped document workflow. Agent Studio exposes explicit workflow and profile selection.

| Agent workflow | Intended task |
| --- | --- |
| `agentic_research`, `evidence_brief` | Gather bounded evidence and synthesize a traceable report. |
| `multi_doc_comparison`, `contradiction_analysis` | Compare at least two ready documents and cite the sources for the comparison. |
| `document_summary`, `corpus_overview` | Summarize individual documents and cover a requested corpus or batch. |
| `document_assessment` | Assess or rank the requested documents against a shared criterion and disclose incomplete coverage. |
| `factual_qa` | Ground an answer in retrieved sources. |

The [orchestrator](../backend/app/services/agents/orchestrator.py) applies an explicit state machine, validates structured actions and executes registered tools. Tools cover workspace inventory, lexical or vector evidence, evidence inspection and typed analytics. Execution profiles constrain actions, retrieval, evidence, context, output and wall time. Quick prioritizes fewer operations, Intelligent balances coverage and generation, and Deep allocates evidence across documents before adding depth. Action and deployment budgets both apply. The executor does not control an upstream SDK call already on the wire.

Chat dispatch considers requested format independently of task intent. For example, a request for the most and least interesting file in two lines routes to corpus assessment and carries the two-line constraint into synthesis. A question about why only two documents were searched instead reads an earlier execution record. Classification may consult a bounded model call for a materially ambiguous request. [Intent rules](../backend/app/services/intelligence/intent.py)

## Assessment and coverage

An all-document ranking looks at authorized document representations before choosing and explaining candidates. It uses criteria suited to the task and supporting excerpts where available. All-document scope is resolved anew for new corpus requests. Explicit selections remain a restriction as documents are replaced, added or removed. A workflow cut short by a limit discloses provisional coverage. Continuation can use prior evidence within its valid generation.

Execution records track the selected scope, searchability, search candidates, observed examination, retrieval, synthesis and citations where meaningful. The frontend can show why a document was excluded or pending without adding long lists to ordinary chat. Diagnostic turns explain prior execution. Subsequent discussion can still refer to the last relevant substantive answer.

## Evidence and calculation records

Evidence records are scoped to the workspace and carry source labels and locators. Citation normalization checks whether references resolve to supplied evidence. The ledger can also refer to calculations computed through typed operations, with dataset and version recorded. Citation-reference validation alone cannot judge the semantic correctness of every sentence. The [API reference](API-Reference.md#retrieval-agents-and-analytics) documents request profiles and response records.

See [benchmarks](Benchmarking.md) for scripted coverage and continuation results and [the current status](CURRENT_STATUS.md) for live-provider acceptance.
