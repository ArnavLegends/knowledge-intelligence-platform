import { useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, BarChart3, Bot, ChevronRight, Cpu, FileText, Layers3, MessageSquare, Upload, Zap } from "lucide-react";
import { DocumentName, DocumentStatus, documentType, ErrorMessage, formatBytes, indexedDate, PageTitle } from "../components/ui";
import { SystemStatus } from "../components/SystemStatus";
import { kipApi } from "../services/api";
import type { CapabilitiesResponse, DocumentItem, WorkspaceCredentials } from "../types/api";
import type { SavedReport } from "./AgentStudio";

const quickActions = [
  { section: "documents", title: "Upload documents", detail: "Add and index source files", icon: Upload },
  { section: "chat", title: "Ask a question", detail: "Get an answer with source passages", icon: MessageSquare },
  { section: "agents", title: "Launch an agent", detail: "Run a research or review workflow", icon: Bot },
  { section: "analytics", title: "Analyze data", detail: "Calculate results from a dataset", icon: BarChart3 },
] as const;

interface OverviewProps {
  docs: DocumentItem[];
  credentials: WorkspaceCredentials;
  caps?: CapabilitiesResponse;
  navigate: (section: typeof quickActions[number]["section"]) => void;
  healthy: boolean;
}

function localDateKey(date: Date): string {
  return `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`;
}

function KnowledgeActivity({ docs }: { docs: DocumentItem[] }) {
  const [days, setDays] = useState(7);
  const counts = new Map<string, number>();
  for (const doc of docs) {
    const timestamp = indexedDate(doc);
    if (!timestamp) continue;
    const key = localDateKey(timestamp);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }

  const now = new Date();
  const points = Array.from({ length: days }, (_, index) => {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + index + 1);
    return {
      label: date.toLocaleDateString(undefined, { month: "short", day: "numeric" }),
      documents: counts.get(localDateKey(date)) ?? 0,
    };
  });
  const total = points.reduce((sum, point) => sum + point.documents, 0);

  return <section className="panel stack activity-panel">
    <div className="spread">
      <div>
        <h2 className="section-title"><Activity size={19} /> Knowledge activity</h2>
        <p className="muted panel-caption">Current documents by their latest index date</p>
      </div>
      <select className="period-select" aria-label="Activity date range" value={days} onChange={(event) => setDays(Number(event.target.value))}>
        <option value={7}>Last 7 days</option>
        <option value={30}>Last 30 days</option>
      </select>
    </div>
    {total ? <figure className="activity-chart" aria-label={`${total} current documents indexed in the last ${days} days`}>
      <ResponsiveContainer width="100%" height={220}>
        <AreaChart data={points} margin={{ top: 12, right: 16, left: 0, bottom: 0 }}>
          <defs><linearGradient id="knowledge-activity-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.28} />
            <stop offset="100%" stopColor="var(--primary)" stopOpacity={0.02} />
          </linearGradient></defs>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} minTickGap={24} />
          <YAxis allowDecimals={false} width={32} axisLine={false} tickLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
          <Tooltip contentStyle={{ background: "var(--surface)", color: "var(--text)", borderColor: "var(--border)", borderRadius: 8 }} />
          <Area type="monotone" name="Documents" dataKey="documents" stroke="var(--primary)" strokeWidth={2.5} fill="url(#knowledge-activity-fill)" activeDot={{ r: 5 }} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
      <details className="activity-data">
        <summary>View daily document counts</summary>
        <table><thead><tr><th scope="col">Date</th><th scope="col">Documents</th></tr></thead><tbody>{points.map((point) => <tr key={point.label}><td>{point.label}</td><td>{point.documents}</td></tr>)}</tbody></table>
      </details>
    </figure> : <div className="dashboard-empty">No index dates in the selected period.</div>}
  </section>;
}

export function Overview({ docs, credentials, caps, navigate, healthy }: OverviewProps) {
  const history = useQuery({
    queryKey: ["workspace", credentials.workspaceId, "agent"],
    queryFn: ({ signal }) => kipApi.history<SavedReport>(credentials, "agent", signal),
  });
  const chunks = docs.reduce((sum, doc) => sum + (doc.chunks_indexed ?? doc.chunk_count ?? 0), 0);
  const storage = docs.reduce((sum, doc) => sum + (doc.size_bytes ?? 0), 0);
  const recent = [...docs].sort((a, b) => (indexedDate(b)?.getTime() ?? 0) - (indexedDate(a)?.getTime() ?? 0)).slice(0, 4);
  const metrics = [
    { label: "Documents", value: docs.length.toLocaleString(), detail: `${formatBytes(storage)} in active sources`, icon: FileText, tone: "teal" },
    { label: "Indexed chunks", value: chunks.toLocaleString(), detail: caps && `Limit ${caps.max_chunks_per_workspace.toLocaleString()}`, icon: Layers3, tone: "violet" },
    { label: "Saved reports", value: history.data?.length.toLocaleString() ?? "—", detail: history.isError ? "History unavailable" : undefined, icon: Zap, tone: "amber" },
    { label: "AI provider", value: caps?.llm_provider ?? "—", detail: caps?.llm_model, icon: Cpu, tone: "blue" },
  ];

  return <section className="stack overview-page">
    <PageTitle title="Workspace overview" description="Browse your sources, indexing activity and saved reports." />
    <div className="metrics overview-metrics">{metrics.map(({ label, value, detail, icon: Icon, tone }) => (
      <div className="metric overview-metric" key={label}>
        <span className={`metric-icon tone-${tone}`}><Icon size={20} /></span>
        <div className="metric-copy"><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</div>
      </div>
    ))}</div>
    <div className="overview-grid">
      <KnowledgeActivity docs={docs} />
      <section className="panel stack overview-quick">
        <h2 className="section-title"><Zap size={19} /> Quick actions</h2>
        <div className="quick-list">{quickActions.map(({ section, title, detail, icon: Icon }, index) => (
          <button key={section} className={`dashboard-action ${index === 0 ? "dashboard-action-primary" : ""}`} onClick={() => navigate(section)}>
            <Icon size={19} /><span><strong>{title}</strong><small>{detail}</small></span><ChevronRight size={16} />
          </button>
        ))}</div>
      </section>
      <section className="panel stack overview-recent">
        <div className="spread"><h2 className="section-title"><FileText size={19} /> Recent documents</h2><button className="text-button" onClick={() => navigate("documents")}>Open library <ArrowRight size={15} /></button></div>
        {recent.length ? <div className="table-wrap"><table className="recent-documents">
          <thead><tr><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Size</th><th scope="col">Status</th><th scope="col">Indexed</th></tr></thead>
          <tbody>{recent.map((doc) => {
            const date = indexedDate(doc);
            return <tr key={doc.document_id}>
              <td><DocumentName filename={doc.filename} /></td><td>{documentType(doc.filename)}</td><td>{formatBytes(doc.size_bytes)}</td>
              <td><DocumentStatus status={doc.status} /></td><td>{date ? date.toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "—"}</td>
            </tr>;
          })}</tbody>
        </table></div> : <div className="dashboard-empty">Upload a file to start your library.</div>}
      </section>
      <section className="panel stack overview-system"><h2 className="section-title"><Cpu size={19} /> System &amp; models</h2><SystemStatus caps={caps} healthy={healthy} /></section>
    </div>
    <section className="panel stack">
      <div className="spread"><h2 className="section-title"><Bot size={19} /> Recent workflow activity</h2><button className="text-button" onClick={() => navigate("agents")}>Open Agent Studio <ArrowRight size={15} /></button></div>
      {history.data?.slice(0, 3).map((entry) => <div key={entry.entry_id} className="list-row"><Bot size={17} /><span>{entry.payload.task}</span><small className="status">{entry.payload.result.status}</small></div>)}
      {history.isError ? <ErrorMessage>{history.error.message}</ErrorMessage> : !history.data?.length && <p className="muted">Saved agent reports will appear here.</p>}
    </section>
  </section>;
}
