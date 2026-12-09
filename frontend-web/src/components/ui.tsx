import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { FileCode, FileSpreadsheet, FileText, Presentation } from "lucide-react";
import type { DocumentItem, SourceItem } from "../types/api";

export function download(text: string, name: string, mime = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 500);
}

export function useRequestSignal() {
  const controller = useRef<AbortController>();
  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    return () => current.abort();
  }, []);
  return () => controller.current?.signal;
}

export function ErrorMessage({children}: {children?: ReactNode}) {
  return children ? <p role="alert" className="notice error">{children}</p> : null;
}

export function Empty({ title, children }: {title: string; children?: ReactNode}) {
  return <div className="panel empty"><h2>{title}</h2>{children && <div className="muted">{children}</div>}</div>;
}

export function PageTitle({ title, description, children }: {title: string; description?: string; children?: ReactNode}) {
  return <div className="page-title"><div><h1>{title}</h1>{description && <p className="muted">{description}</p>}</div>{children}</div>;
}

export function Scope({ docs, selected, onChange, explicitEmpty, disabled }: {
  docs: DocumentItem[]; selected: string[]; onChange: (next: string[]) => void; explicitEmpty?: boolean; disabled?: boolean;
}) {
  const [search, setSearch] = useState("");
  const matches = docs.filter((doc) => doc.filename.toLowerCase().includes(search.trim().toLowerCase()));
  return <details className="scope"><summary>Document scope · {selected.length ? `${selected.length} selected` : explicitEmpty ? "No documents selected" : "All documents"}</summary>
    {(docs.length > 12 || selected.length > 0 || explicitEmpty) && <div className="actions scope-tools">
      {docs.length > 12 && <input type="search" aria-label="Find a document for the scope" placeholder="Find a document" value={search} onChange={(event) => setSearch(event.currentTarget.value)} />}
      {(selected.length > 0 || explicitEmpty) && <button type="button" className="button compact" disabled={disabled} onClick={() => onChange([])}>Use all documents</button>}
    </div>}
    <div className="scope-list">{matches.length ? matches.map((doc) => <label key={doc.document_id}>
      <input type="checkbox" disabled={disabled} checked={selected.includes(doc.document_id)} onChange={(event) => onChange(event.target.checked
        ? [...selected, doc.document_id] : selected.filter((id) => id !== doc.document_id))} /> <span>{doc.filename}</span>
    </label>) : <p className="muted">{docs.length ? "No matching documents." : "No searchable documents are available."}</p>}</div>
  </details>;
}

export function Modal({title, onClose, children, pending, className}: {
  title: string; onClose: () => void; children: ReactNode; pending?: boolean; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const trigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
    return () => {
      dialog.close();
      if (trigger?.isConnected) trigger.focus();
    };
  }, []);
  return <dialog ref={ref} onCancel={(event) => {
    event.preventDefault();
    if (!pending) onClose();
  }} className={`dialog ${className ?? ""}`} aria-labelledby={titleId}><div className="stack">
    <h2 id={titleId}>{title}</h2>
    {children}
  </div></dialog>;
}

export function PassageContent({source}: {source: SourceItem}) {
  const meta = source.metadata ?? {};
  const locators = [["Page", meta.page ?? meta.page_number], ["Sheet", meta.sheet ?? meta.sheet_name],
    ["Slide", meta.slide ?? meta.slide_number], ["Row", meta.row ?? meta.row_number], ["Chunk", meta.chunk_index]];
  const location = locators.filter(([, value]) => value != null).map(([label, value]) => `${label} ${String(value)}`).join(" · ");
  return <>
    {location && <p className="muted">{location}</p>}
    <pre className="passage">{source.text ?? source.content}</pre>
  </>;
}

export function Passage({source, onClose}: {source: SourceItem; onClose: () => void}) {
  return <Modal title={source.filename || "Source passage"} onClose={onClose}>
    <PassageContent source={source} />
    <div className="actions"><button className="button" onClick={onClose}>Close</button></div>
  </Modal>;
}

export function formatBytes(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  const power = Math.min(units.length, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** power).toFixed(1)} ${units[power - 1]}`;
}

export function documentType(filename: string) {
  return filename.includes(".") ? filename.slice(filename.lastIndexOf(".") + 1).toUpperCase() : "File";
}

export function DocumentName({ filename }: { filename: string }) {
  const type = documentType(filename);
  const spreadsheet = ["CSV", "TSV", "XLSX"].includes(type);
  const Icon = spreadsheet ? FileSpreadsheet : type === "PPTX" ? Presentation : type === "JSON" ? FileCode : FileText;
  const tone = spreadsheet ? "teal" : type === "PPTX" ? "amber" : type === "PDF" ? "rose" : "blue";
  return <span className="file-label"><span className={`file-icon tone-${tone}`}><Icon size={15} aria-hidden="true" /></span><span>{filename}</span></span>;
}

export function DocumentStatus({ status }: { status?: string }) {
  const label = documentStatusLabel(status);
  const ready = label === "Indexed";
  const busy = label === "Processing";
  return <span className={`status document-status ${ready ? "is-ready" : busy ? "is-processing" : ""}`}>
    <span className="status-dot" />{label}
  </span>;
}

export function documentStatusLabel(status?: string) {
  if (!status || ["active", "indexed", "ready"].includes(status)) return "Indexed";
  if (status === "indexing" || status === "processing") return "Processing";
  return status;
}

export function documentDate(value?: string | null): Date | undefined {
  if (!value) return;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date : undefined;
}

export function indexedDate(doc: DocumentItem): Date | undefined {
  return documentDate(doc.indexed_at);
}
