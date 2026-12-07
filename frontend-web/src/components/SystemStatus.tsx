import { formatBytes } from "./ui";
import type { CapabilitiesResponse } from "../types/api";

export function SystemStatus({ caps, healthy }: { caps?: CapabilitiesResponse; healthy: boolean }) {
  return <dl className="system-list">
    <div><dt>Backend</dt><dd><span className={`dot ${healthy ? "online" : ""}`} /> {healthy ? "Available" : "Awaiting health check"}</dd></div>
    {caps ? <>
      <div><dt>Language model</dt><dd>{caps.llm_model}</dd></div>
      <div><dt>Embeddings</dt><dd>{caps.embedding_model} · {caps.embedding_dimensions}d</dd></div>
      <div><dt>Deployment</dt><dd><span className="status">{caps.deployment_profile}</span> <span className="muted">v{caps.app_version}</span></dd></div>
      <div><dt>Upload limit</dt><dd>{formatBytes(caps.max_upload_bytes)} per file</dd></div>
      <div><dt>Workspace limit</dt><dd>{formatBytes(caps.max_workspace_bytes)} · {caps.max_documents_per_workspace} documents · {caps.max_chunks_per_workspace.toLocaleString()} chunks</dd></div>
    </> : <div><dt>Configuration</dt><dd>Waiting for backend</dd></div>}
  </dl>;
}
