import { formatBytes } from "./ui";
import type { CapabilitiesResponse } from "../types/api";

export type BackendState = "available" | "checking" | "reconnecting" | "unavailable" | "degraded";
export const apiStatusLabel: Record<BackendState, string> = {
  available: "API available", checking: "Checking API", reconnecting: "Reconnecting to API",
  unavailable: "API unavailable", degraded: "API degraded",
};

export function SystemStatus({ caps, state, onCheck }: { caps?: CapabilitiesResponse; state: BackendState; onCheck?: () => void }) {
  return <dl className="system-list">
    <div><dt>Backend</dt><dd className="actions"><span className={`api-state is-${state}`}><span className="dot" /> {apiStatusLabel[state]}</span>
      {onCheck && <button className="text-button" disabled={state === "checking" || state === "reconnecting"} onClick={onCheck}>Check API status</button>}
    </dd></div>
    {caps ? <>
      <div><dt>Configured language model</dt><dd>{caps.llm_model}</dd></div>
      <div><dt>Configured embeddings</dt><dd>{caps.embedding_model} · {caps.embedding_dimensions}d</dd></div>
      <div><dt>Deployment</dt><dd><span className="status">{caps.deployment_profile}</span> <span className="muted">v{caps.app_version}</span></dd></div>
      <div><dt>Upload limit</dt><dd>{formatBytes(caps.max_upload_bytes)} per file</dd></div>
      <div><dt>Workspace limit</dt><dd>{formatBytes(caps.max_workspace_bytes)} · {caps.max_documents_per_workspace} documents · {caps.max_chunks_per_workspace.toLocaleString()} chunks</dd></div>
    </> : <div><dt>Configuration</dt><dd>Waiting for backend</dd></div>}
  </dl>;
}
