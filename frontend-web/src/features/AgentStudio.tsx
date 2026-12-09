import { Markdown } from "../components/Markdown";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Download, Play } from "lucide-react";
import { ResponseBlockRenderer } from "../components/ResponseBlockRenderer";
import { download, ErrorMessage, PageTitle, Passage, Scope, useRequestSignal } from "../components/ui";
import { kipApi } from "../services/api";
import type { AgentMode, AgentResponse, DocumentItem, ExecutionProfile, SourceItem, WorkspaceCredentials } from "../types/api";

export interface SavedReport { task: string; result: AgentResponse }
const workflows: { id: AgentMode; label: string; description: string; example: string }[] = [
  {id: "document_summary", label: "Summarize documents", description: "Extract key findings for each document or synthesize a combined overview.", example: "Summarize the decisions, outcomes and open questions in each document."},
  {id: "multi_doc_comparison", label: "Compare documents", description: "Compare the same questions across at least two ready documents.", example: "Compare the objectives, assumptions and results across these reports."},
  {id: "agentic_research", label: "Research a question", description: "Investigate a topic with targeted retrieval and cited findings.", example: "What evidence supports the proposed approach, and what gaps remain?"},
  {id: "contradiction_analysis", label: "Find contradictions", description: "Identify conflicting claims and show their original context.", example: "Which claims conflict, and can differences in scope or timing explain them?"},
  {id: "evidence_brief", label: "Write an evidence brief", description: "Summarize findings, uncertainties and source citations.", example: "Prepare a brief on the key risks and the evidence for each one."},
  {id: "corpus_overview", label: "Survey the workspace", description: "Review the selected corpus and report gaps in document coverage.", example: "Give an overview of all documents, including distinct findings from each."},
];
const depths: Record<ExecutionProfile, string> = {quick: "Direct retrieval with a short answer budget.", intelligent: "Multiple retrieval passes with a balanced context budget.", deep_research: "Wider coverage and more time for difficult, multi-source tasks."};
const stopping: Record<string, string> = {
  completed_by_model: "The workflow reached synthesis.", decision_budget_exhausted: "The run used its allotted planning steps.",
  retrieval_budget_exhausted: "The run used its allotted retrieval passes.", llm_call_budget_exhausted: "The run reached its model-call limit.",
  deadline_exceeded: "The run reached its time limit.", duplicate_action_loop: "Corrective retrieval found no additional evidence.",
  insufficient_evidence: "The run could not find enough authorized evidence.", provider_failure: "A provider was unavailable. Try again shortly.",
  invalid_action_limit: "The planner could not produce a valid action within the repair budget.",
};

export function AgentStudio({credentials, docs, dark, reportId, selectReport}: {
  credentials: WorkspaceCredentials; docs: DocumentItem[]; dark: boolean;
  reportId?: string; selectReport: (id?: string, replace?: boolean) => void;
}) {
  const qc = useQueryClient();
  const signalForRequest = useRequestSignal();
  const historyKey = ["workspace", credentials.workspaceId, "agent"];
  const history = useQuery({queryKey: historyKey, queryFn: ({signal}) => kipApi.history<SavedReport>(credentials, "agent", signal)});
  const [mode, setMode] = useState<AgentMode>("document_summary");
  const [profile, setProfile] = useState<ExecutionProfile>("intelligent");
  const [scope, setScope] = useState<string[]>([]);
  const [summaryStyle, setSummaryStyle] = useState<"individual" | "combined">("individual");
  const [task, setTask] = useState("");
  const [completed, setCompleted] = useState<AgentResponse>();
  const [source, setSource] = useState<SourceItem>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [panel, setPanel] = useState<"report" | "evidence" | "trace">("report");
  const workflow = workflows.find((item) => item.id === mode)!;
  const selected = scope.filter((id) => docs.some((doc) => doc.document_id === id));
  const available = scope.length ? selected.length : docs.length;
  const needsTwo = mode === "multi_doc_comparison" || mode === "contradiction_analysis";
  const saved = history.data?.find((entry) => entry.payload.result.run_id === reportId);
  const result = !busy && reportId ? saved?.payload.result ?? (completed?.run_id === reportId ? completed : undefined) : undefined;

  async function run() {
    if (busy || !task.trim() || available < (needsTwo ? 2 : 1)) return;
    const signal = signalForRequest();
    setBusy(true); setError(""); setCompleted(undefined); setPanel("report");
    try {
      const report = await kipApi.runAgent(credentials, {
        task: task.trim(), mode, profile, summary_style: summaryStyle,
        document_ids: scope.length ? selected : undefined,
      }, signal);
      await kipApi.saveHistory(credentials, "agent", report.run_id.replace("_", "-"), {task, result: report}, signal);
      setCompleted(report);
      selectReport(report.run_id);
      void qc.invalidateQueries({queryKey: historyKey});
    } catch (reason) { if (!signal?.aborted) setError(reason instanceof Error ? reason.message : "The workflow did not complete."); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <PageTitle title="Agent Studio" description="Run evidence-grounded workflows over your indexed documents." />
    <div className="workflow-grid" aria-label="Workflows">
      {workflows.map((item) => <button key={item.id} aria-pressed={mode === item.id} className={`panel workflow ${mode === item.id ? "selected" : ""}`} onClick={() => setMode(item.id)}>
        <Bot size={20} /><strong>{item.label}</strong><span className="muted">{item.description}</span>
      </button>)}
    </div>
    <form className="panel stack" onSubmit={(event) => {event.preventDefault(); void run();}}>
      <Scope docs={docs} selected={scope} onChange={setScope} />
      {scope.length !== selected.length && <p className="notice">Some selected documents are no longer searchable.</p>}
      <div className="form-row">
        <label>Execution depth<select value={profile} onChange={(event) => setProfile(event.target.value as ExecutionProfile)}>
          <option value="quick">Quick</option><option value="intelligent">Intelligent</option><option value="deep_research">Deep</option>
        </select></label>
        {mode === "document_summary" && <label>Summary format<select value={summaryStyle} onChange={(event) => setSummaryStyle(event.target.value as typeof summaryStyle)}><option value="individual">Individual summaries</option><option value="combined">Combined summary</option></select></label>}
        <p className="muted">{depths[profile]}</p>
      </div>
      <label>Task<textarea aria-label="Workflow task" rows={3} maxLength={2000} value={task} onChange={(event) => setTask(event.target.value)} placeholder={workflow.example} /></label>
      <div className="actions">
        <button className="button primary" disabled={busy || !task.trim() || available < (needsTwo ? 2 : 1)}><Play size={16} /> {busy ? "Executing workflow…" : "Run workflow"}</button>
        <button type="button" className="button" onClick={() => setTask(workflow.example)}>Use example</button>
        {available < (needsTwo ? 2 : 1) && <span className="muted">{needsTwo ? "Choose at least two ready documents." : "Upload an indexable document to run a workflow."}</span>}
      </div>
      <ErrorMessage>{error}</ErrorMessage>
    </form>
    {reportId && history.isSuccess && !busy && !result && <ErrorMessage>This report is unavailable in the current workspace.</ErrorMessage>}
    {reportId && history.isError && <ErrorMessage>{history.error.message}</ErrorMessage>}
    {history.data && history.data.length > 0 && <div className="panel"><label>Recent reports<select value={result?.run_id ?? ""} onChange={(event) => {
      const entry = history.data.find((item) => item.payload.result.run_id === event.target.value);
      if (entry) {selectReport(entry.payload.result.run_id); setTask(entry.payload.task); setPanel("report"); setSource(undefined);}
    }}><option value="" disabled>Open a saved report</option>{history.data.map((entry) => <option key={entry.entry_id} value={entry.payload.result.run_id}>{entry.payload.task}</option>)}</select></label></div>}
    {result && <div className="panel stack">
      <div className="spread"><h2>Workflow report <span className="status">{result.status}</span></h2><button className="button" onClick={() => download(JSON.stringify(result, null, 2), "kip-agent-report.json", "application/json")}><Download size={16} /> Export report</button></div>
      <p className="muted">{stopping[result.stopping_reason] ?? result.stopping_reason}</p>
      {result.selected_document_ids.length > 0 && <p className="muted">{result.selected_document_ids.length} selected · {result.examined_document_ids.length} represented in synthesis · {result.uncovered_document_ids.length} uncovered</p>}
      {result.uncovered_document_ids.length > 0 && <p className="notice">Uncovered documents: {result.uncovered_document_ids.map((id) => docs.find((doc) => doc.document_id === id)?.filename ?? id).join(", ")}</p>}
      {result.warnings.map((warning) => <p key={warning} className="notice">{warning}</p>)}
      <div className="actions" aria-label="Report view">{(["report", "evidence", "trace"] as const).map((section) => <button key={section} className={`button ${panel === section ? "selected" : ""}`} aria-pressed={panel === section} onClick={() => setPanel(section)}>{section}</button>)}</div>
      {panel === "report" && <>
        <Markdown text={result.report} onCitation={(id) => setSource(result.evidence.find((item) => item.evidence_id === id))} />
        <ResponseBlockRenderer blocks={result.blocks.filter((block) => !["heading", "paragraph"].includes(block.type))} dark={dark} />
      </>}
      {panel === "evidence" && <div className="stack"><p className="muted">A valid citation links to a passage. Check the passage to assess whether it supports the claim.</p>{result.evidence.map((item) => <button key={item.evidence_id} className="button" onClick={() => setSource(item)}>{item.evidence_id} · {item.filename}</button>)}</div>}
      {panel === "trace" && <ol className="trace">{result.trace.map((item, index) => <li key={index}>{item.event.replaceAll("_", " ")} {item.result_count != null && <span className="muted"> · {item.result_count} results</span>}</li>)}</ol>}
    </div>}
    {source && <Passage source={source} onClose={() => setSource(undefined)} />}
  </section>;
}
