import { useState } from "react";
import { Download, Upload } from "lucide-react";
import { kipApi } from "../services/api";
import type { useWorkspace } from "../services/workspace";
import { download, ErrorMessage } from "./ui";

export function WorkspaceControls({ workspace, canCreate }: { workspace: ReturnType<typeof useWorkspace>; canCreate: boolean }) {
  const [name, setName] = useState("");
  const [id, setId] = useState("");
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);

  async function recover(file?: File) {
    if (!file) return;
    setError("");
    try {
      if (file.size > 16384) throw new Error("Invalid recovery file size.");
      const credential: {workspace_id?: unknown; token?: unknown} = JSON.parse(await file.text());
      if (typeof credential.workspace_id !== "string" || typeof credential.token !== "string") {
        throw new Error("Choose a KIP recovery JSON file with a workspace ID and token.");
      }
      await workspace.connect({ workspaceId: credential.workspace_id, workspaceToken: credential.token });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not read the file."); }
  }

  async function exportRecovery() {
    if (!workspace.active) return;
    setExporting(true);
    setError("");
    try {
      const result = await kipApi.recovery({workspaceId: workspace.active.workspace_id, workspaceToken: ""});
      download(JSON.stringify(result, null, 2), "kip-workspace-recovery.json", "application/json");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not export recovery file."); }
    finally { setExporting(false); }
  }

  return <div className="stack">
    <ErrorMessage>{workspace.error || error}</ErrorMessage>
    {workspace.error && <button className="button" onClick={() => void workspace.restore()} disabled={workspace.busy}>Retry saved session</button>}
    {workspace.available.length > 0 && <label>Authorized workspaces
      <select disabled={workspace.busy} value={workspace.active?.workspace_id ?? ""} onChange={(event) => {
        const selected = workspace.available.find((item) => item.workspace_id === event.target.value);
        if (selected) void workspace.select(selected);
      }}>
        <option value="" disabled>Select a workspace</option>
        {workspace.available.map((item) => <option key={item.workspace_id} value={item.workspace_id}>{item.name}</option>)}
      </select></label>}
    {canCreate && <form className="form-row" onSubmit={(event) => { event.preventDefault(); void workspace.create(name.trim()); }}>
      <label>Workspace name<input required maxLength={128} placeholder="My knowledge workspace" value={name} onChange={(event) => setName(event.target.value)} /></label>
      <button className="button primary" disabled={workspace.busy || !name.trim()}>Create workspace</button>
    </form>}
    <details open={!canCreate && !workspace.active}>
      <summary>Connect with an access token</summary>
      <form className="form-row mt-3" onSubmit={(event) => {
        event.preventDefault(); void workspace.connect({workspaceId: id.trim(), workspaceToken: token.trim()}); setToken("");
      }}>
        <label>Workspace ID<input value={id} required minLength={8} onChange={(event) => setId(event.target.value)} /></label>
        <label>Access token<input value={token} required type="password" autoComplete="off" onChange={(event) => setToken(event.target.value)} /></label>
        <button disabled={workspace.busy} className="button">Connect</button>
      </form>
    </details>
    <div className="actions">
      <label className="button"><Upload size={16} /> Import recovery JSON
        <input type="file" className="sr-only" accept=".json,application/json" disabled={workspace.busy} onChange={(event) => {
          void recover(event.currentTarget.files?.[0]); event.currentTarget.value = "";
        }} />
      </label>
      {workspace.active && <>
        <button className="button" disabled={exporting} onClick={() => void exportRecovery()}><Download size={16} /> Export recovery JSON</button>
        <button className="button danger" disabled={workspace.busy} onClick={() => void workspace.disconnect()}>Disconnect</button>
      </>}
    </div>
  </div>;
}
