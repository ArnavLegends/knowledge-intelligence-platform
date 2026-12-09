import { useQuery } from "@tanstack/react-query";
import { Activity, Database, ListChecks } from "lucide-react";
import { ErrorMessage, formatBytes } from "../components/ui";
import { endpointUnavailable, kipApi } from "../services/api";
import type { CapabilitiesResponse, IngestionBatch } from "../types/api";

function label(name: string) {
  return name.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
}

function format(key: string, value?: number) {
  if (value == null) return "—";
  return key.includes("bytes") ? formatBytes(value) : value.toLocaleString();
}

export function CapacitySettings({workspaceId, onViewQueue, batches, caps}: {
  workspaceId: string; onViewQueue: () => void; batches: IngestionBatch[]; caps?: CapabilitiesResponse;
}) {
  const capacity = useQuery({
    queryKey: ["workspace", workspaceId, "storage-capacity"],
    queryFn: async ({signal}) => {
      try {
        return await kipApi.storageCapacity({workspaceId, workspaceToken: ""}, signal);
      } catch (error) {
        if (endpointUnavailable(error)) return null;
        throw error;
      }
    },
  });
  const data = capacity.data;
  const resources = data ? [...new Set([...Object.keys(data.usage), ...Object.keys(data.limits), ...Object.keys(data.reserved)])] : [];
  const paused = batches.flatMap((batch) => batch.files.filter((file) => file.state === "paused_by_quota"));
  const retryAt = paused.map((file) => file.next_attempt_at ?? 0).filter((time) => time > 0).sort((a, b) => a - b)[0];
  return <>
    <section className="panel stack">
      <h2 className="section-title"><Database size={19} /> Storage and capacity</h2>
      <ErrorMessage>{capacity.error?.message}</ErrorMessage>
      {capacity.isPending && <p role="status" className="muted">Reading workspace capacity…</p>}
      {data === null && <p className="muted">Capacity reporting is unavailable on this server.</p>}
      {data && <>
        <p className="muted">{label(data.profile)} profile</p>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Workspace capacity measurements"><table className="capacity-table"><thead><tr><th>Resource</th><th>Used</th><th>Reserved</th><th>Limit</th></tr></thead>
          <tbody>{resources.map((key) => <tr key={key}><th scope="row">{label(key)}</th><td>{format(key, data.usage[key])}</td><td>{format(key, data.reserved[key])}</td><td>{format(key, data.limits[key])}</td></tr>)}</tbody></table></div>
        {data.disk && <dl className="system-list">{Object.entries(data.disk).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{typeof value === "number" ? format(key, value) : value ? "Yes" : "No"}</dd></div>)}</dl>}
        {data.cleanup && Object.keys(data.cleanup).length > 0 && <details><summary>Cleanup opportunities</summary><dl className="system-list">{Object.entries(data.cleanup).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{format(key, value)}</dd></div>)}</dl></details>}
      </>}
    </section>
    <section className="panel stack">
      <h2 className="section-title"><ListChecks size={19} /> Processing queue</h2>
      <p className="muted">Active uploads, provider pauses and scheduled retries appear in Document Library.</p>
      <button type="button" className="button" onClick={onViewQueue}>Open processing queue</button>
    </section>
    <section className="panel stack">
      <h2 className="section-title"><Activity size={19} /> Provider quota</h2>
      <p className="muted">
        {caps?.embedding_provider === "local_onnx"
          ? "Embedding runs on this server. "
          : "Remote embedding receives extracted passages and search queries. "}
        Remote generation receives your question and the selected evidence.
      </p>
      {caps?.embedding_quota && <dl className="system-list">
        {Object.entries(caps.embedding_quota).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{value > 0 ? value.toLocaleString() : "Provider-managed"}</dd></div>)}
      </dl>}
      {paused.length > 0 ? <p className="notice">{paused.length} {paused.length === 1 ? "file paused" : "files paused"} by embedding quota{retryAt ? ` · Next retry ${new Date(retryAt * 1000).toLocaleString()}` : ""}.</p> : <p className="muted">No quota pauses in recent batches.</p>}
      {caps?.embedding_usage ? <dl className="system-list" aria-label="Estimated embedding usage">
        {Object.entries(caps.embedding_usage).map(([key, value]) => <div key={key}><dt>Estimated {key.replaceAll("_", " ")}</dt><dd>{value.toLocaleString()}</dd></div>)}
      </dl> : <p className="muted">Provider usage totals are unavailable.</p>}
    </section>
  </>;
}
