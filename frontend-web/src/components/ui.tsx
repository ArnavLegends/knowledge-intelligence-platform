import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { FileCode, FileSpreadsheet, FileText, Presentation } from "lucide-react";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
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

export function Scope({ docs, selected, onChange }: {docs: DocumentItem[]; selected: string[]; onChange: (next: string[]) => void}) {
  return <details className="scope"><summary>Document scope · {selected.length ? `${selected.length} selected` : "All documents"}</summary>
    <div className="scope-list">{docs.length ? docs.map((doc) => <label key={doc.document_id}>
      <input type="checkbox" checked={selected.includes(doc.document_id)} onChange={(event) => onChange(event.target.checked
        ? [...selected, doc.document_id] : selected.filter((id) => id !== doc.document_id))} /> {doc.filename}
    </label>) : <p className="muted">Upload a document to set a scope.</p>}</div>
  </details>;
}

export function Markdown({text, onCitation}: {text: string; onCitation?: (key: string) => void}) {
  const content = onCitation ? text.split(/(```[\s\S]*?```|`[^`\n]+`)/g).map((part, index) => index % 2 ? part : part.replace(/\[(E\d+|Source \d+)\](?!\()/g, (_match, key: string) => `[${key}](#kip-citation-${key.replace(" ", "-")})`)).join("") : text;
  return <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[[rehypeKatex, {trust: false, maxExpand: 100, maxSize: 10}]]} components={{
    a: ({href, children}) => href?.startsWith("#kip-citation-") && onCitation ?
      <button type="button" className="citation" onClick={() => onCitation(href.slice(14).replace("Source-", "Source "))}>{children}</button> :
      <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>,
    img: ({alt}) => <span>{alt}</span>,
  }}>{content}</ReactMarkdown></div>;
}

export function Passage({source, onClose}: {source: SourceItem; onClose: () => void}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  const meta = source.metadata ?? {};
  const locators = [["Page", meta.page ?? meta.page_number], ["Sheet", meta.sheet ?? meta.sheet_name],
    ["Slide", meta.slide ?? meta.slide_number], ["Row", meta.row ?? meta.row_number], ["Chunk", meta.chunk_index]];
  return <dialog ref={ref} onClose={onClose} className="dialog"><div className="stack">
    <h2>{source.filename || "Source passage"}</h2>
    <div className="muted">{locators.filter(([, value]) => value != null).map(([label, value]) => `${label} ${String(value)}`).join(" · ")}</div>
    <pre className="passage">{source.text ?? source.content}</pre>
    <form method="dialog"><button className="button">Close</button></form>
  </div></dialog>;
}

export function formatBytes(bytes = 0) {
  return bytes < 1024 ? `${bytes} B` : bytes < 1024 ** 2 ? `${(bytes / 1024).toFixed(1)} KiB` : `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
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

export function indexedDate(doc: DocumentItem): Date | undefined {
  const value = doc.indexed_at ?? doc.created_at;
  if (!value) return;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date : undefined;
}
