import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Eye, RefreshCw, Trash2, Upload } from "lucide-react";
import { DocumentName, DocumentStatus, documentStatusLabel, documentType, Empty, ErrorMessage, formatBytes, indexedDate, PageTitle, Passage, useRequestSignal } from "../components/ui";
import { kipApi } from "../services/api";
import type { CapabilitiesResponse, DocumentItem, WorkspaceCredentials } from "../types/api";

type UploadStatus = {id: string; file: File; state: "queued" | "uploading" | "indexed" | "failed"; message?: string; target?: string};

export function DocumentLibrary({docs, credentials, caps, refresh}: {docs: DocumentItem[]; credentials: WorkspaceCredentials; caps?: CapabilitiesResponse; refresh: () => void}) {
  const [queue, setQueue] = useState<UploadStatus[]>([]);
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [format, setFormat] = useState("");
  const [status, setStatus] = useState("");
  const [preview, setPreview] = useState<string>();
  const [deleting, setDeleting] = useState<DocumentItem>();
  const [error, setError] = useState("");
  const signalForRequest = useRequestSignal();
  const uploadInput = useRef<HTMLInputElement>(null);
  const accepted = caps?.supported_formats ?? [];
  const previewRequest = useQuery({queryKey: ["workspace", credentials.workspaceId, "document-preview", preview], enabled: Boolean(preview),
    queryFn: ({signal}) => kipApi.preview(credentials, preview!, signal)});
  const statuses = [...new Set(docs.map((doc) => documentStatusLabel(doc.status)))];
  const sourceBytes = docs.reduce((sum, doc) => sum + (doc.size_bytes ?? 0), 0);
  const shown = docs.filter((doc) => doc.filename.toLowerCase().includes(search.trim().toLowerCase())
    && (!format || doc.filename.toLowerCase().endsWith(`.${format}`))
    && (!status || documentStatusLabel(doc.status) === status));

  async function enqueue(files: File[], target?: string, retried?: string) {
    if (busy || files.length === 0) return;
    const signal = signalForRequest();
    const jobs: UploadStatus[] = files.map((file) => ({file, id: crypto.randomUUID(), state: "queued", target}));
    setQueue((items) => [...items.filter((item) => item.id !== retried).slice(-30), ...jobs]);
    const update = (id: string, changes: Partial<UploadStatus>) => setQueue((items) => items.map((item) => item.id === id ? {...item, ...changes} : item));
    setBusy(true); setError("");
    try {
      for (const job of jobs) {
        if (signal?.aborted) return;
        const ext = job.file.name.split(".").at(-1)?.toLowerCase();
        if (caps && (job.file.size > caps.max_upload_bytes || !ext || !accepted.includes(ext))) {
          update(job.id, {state: "failed", message: "Check the file format and upload size limit."});
          continue;
        }
        update(job.id, {state: "uploading"});
        try {
          await kipApi.uploadDocument(credentials, job.file, target, signal);
          update(job.id, {state: "indexed"});
        } catch (reason) { if (!signal?.aborted) update(job.id, {state: "failed", message: reason instanceof Error ? reason.message : "Upload failed."}); }
      }
    } finally { setBusy(false); if (!signal?.aborted) refresh(); }
  }

  async function maintain(action: () => Promise<unknown>) {
    setError(""); setBusy(true);
    try {await action(); refresh();}
    catch (reason) {setError(reason instanceof Error ? reason.message : "Document action failed.");}
    finally {setBusy(false);}
  }

  return <section className="stack">
    <PageTitle title="Document Library" description="Upload, inspect and maintain the source files in this workspace.">
      <button className="button primary" disabled={busy} onClick={() => uploadInput.current?.click()}><Upload size={17} /> Upload files</button>
    </PageTitle>
    <div className="panel dropzone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => {event.preventDefault(); void enqueue(Array.from(event.dataTransfer.files));}}>
      <Upload size={25} /><h2>Drop files here to index them</h2>
      <p className="muted">{accepted.map((type) => type.toUpperCase()).join(", ")}{caps ? ` · Up to ${formatBytes(caps.max_upload_bytes)} per file` : ""}</p>
      <label className="button">Choose files<input ref={uploadInput} className="sr-only" type="file" multiple disabled={busy} accept={accepted.map((type) => `.${type}`).join(",")} onChange={(event) => {void enqueue(Array.from(event.target.files ?? [])); event.target.value = "";}} /></label>
    </div>
    <ErrorMessage>{error}</ErrorMessage>
    {queue.length > 0 && <div className="panel stack" aria-live="polite"><h2>Uploads</h2>{queue.map((job) => <div className="spread" key={job.id}>
      <div><strong>{job.file.name}</strong><p className="muted">{job.state === "uploading" ? "Uploading and indexing…" : job.state}{job.message ? ` · ${job.message}` : ""}</p></div>
      {job.state === "failed" && <button className="button" disabled={busy} onClick={() => void enqueue([job.file], job.target, job.id)}>Retry</button>}
    </div>)}</div>}
    <div className="panel stack"><div className="form-row library-toolbar"><label>Search documents<input placeholder="Search by filename" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
      <label>File type<select value={format} onChange={(event) => setFormat(event.target.value)}><option value="">All files</option>{accepted.map((type) => <option key={type} value={type}>{type.toUpperCase()}</option>)}</select></label>
      <label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option>{statuses.map((label) => <option key={label}>{label}</option>)}</select></label>
      <p className="muted library-usage">{shown.length === docs.length ? docs.length : `${shown.length} of ${docs.length}`} {docs.length === 1 ? "document" : "documents"} · {formatBytes(sourceBytes)} in active sources</p></div>
      {!shown.length ? <Empty title={docs.length ? "No matching documents" : "Your library is empty"}>{docs.length ? "Change the search or filters." : "Upload a file to start building your knowledge base."}</Empty> : <div className="table-wrap"><table className="document-table"><thead><tr><th>File</th><th className="library-extra">Type</th><th>Size</th><th>Status</th><th>Chunks</th><th className="library-extra">Indexed</th><th>Actions</th></tr></thead><tbody>{shown.map((doc) => {
        const date = indexedDate(doc);
        return <tr key={doc.document_id}><td><DocumentName filename={doc.filename} /></td><td className="library-extra">{documentType(doc.filename)}</td><td>{formatBytes(doc.size_bytes)}</td><td><DocumentStatus status={doc.status} /></td><td>{doc.chunks_indexed ?? doc.chunk_count ?? 0}<span className="mobile-only">&nbsp;chunks</span></td><td className="library-extra">{date ? date.toLocaleDateString() : "—"}</td><td><div className="actions nowrap">
          <button className="icon-button" aria-label={`Preview ${doc.filename}`} title="Preview" onClick={() => setPreview(doc.document_id)}><Eye size={17} /></button>
          <label className="icon-button" title="Replace"><Upload size={17} /><input type="file" className="sr-only" aria-label={`Replace ${doc.filename}`} disabled={busy} onChange={(event) => {void enqueue(Array.from(event.target.files ?? []), doc.document_id); event.target.value = "";}} /></label>
          <button className="icon-button" disabled={busy} aria-label={`Reindex ${doc.filename}`} title="Reindex" onClick={() => void maintain(() => kipApi.reindex(credentials, doc.document_id))}><RefreshCw size={17} /></button>
          <button className="icon-button danger" disabled={busy} aria-label={`Delete ${doc.filename}`} title="Delete" onClick={() => setDeleting(doc)}><Trash2 size={17} /></button>
        </div></td></tr>;
      })}</tbody></table></div>}
    </div>
    {deleting && <div className="panel stack" role="alertdialog" aria-label="Confirm deletion"><h2>Delete {deleting.filename}?</h2><p className="muted">This removes the stored source and all versions from the workspace.</p><div className="actions"><button className="button danger" onClick={() => {void maintain(() => kipApi.deleteDocument(credentials, deleting.document_id)); setDeleting(undefined);}}>Delete document</button><button className="button" onClick={() => setDeleting(undefined)}>Cancel</button></div></div>}
    {preview && previewRequest.isPending && <p role="status">Loading preview…</p>}
    {preview && previewRequest.isError && <ErrorMessage>{previewRequest.error.message}</ErrorMessage>}
    {preview && previewRequest.data && <Passage source={{document_id: preview, filename: previewRequest.data.filename, text: previewRequest.data.text + (previewRequest.data.truncated ? "\n\nPreview truncated." : "")}} onClose={() => setPreview(undefined)} />}
  </section>;
}
