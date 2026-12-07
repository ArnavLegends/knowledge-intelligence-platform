import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircuitBoard, Copy, Download, History, MessageSquare, Plus, Send } from "lucide-react";
import { DocumentName, download, Empty, ErrorMessage, Markdown, PageTitle, Passage, Scope, useRequestSignal } from "../components/ui";
import { kipApi } from "../services/api";
import type { DocumentItem, RAGResponse, SourceItem, WorkspaceCredentials } from "../types/api";

interface Turn { question: string; result: RAGResponse }
export interface Conversation { turns: Turn[] }

export function KnowledgeChat({docs, credentials}: {docs: DocumentItem[]; credentials: WorkspaceCredentials}) {
  const qc = useQueryClient();
  const signalForRequest = useRequestSignal();
  const historyKey = ["workspace", credentials.workspaceId, "chat"];
  const history = useQuery({ queryKey: historyKey, queryFn: ({signal}) => kipApi.history<Conversation>(credentials, "chat", signal) });
  const [conversationId, setConversationId] = useState<string>(() => crypto.randomUUID());
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [scope, setScope] = useState<string[]>([]);
  const [passage, setPassage] = useState<SourceItem>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function ask() {
    const query = question.trim();
    if (!query || busy) return;
    const signal = signalForRequest();
    setBusy(true);
    setError("");
    try {
      const context = turns.slice(-2).map((turn) => turn.question.slice(0, 300)).join("\n");
      const prompt = context ? `Previous questions for context:\n${context}\nCurrent question:\n${query}` : query;
      const result = await kipApi.askRag(credentials, prompt, scope.length ? scope : undefined, signal);
      const next = [...turns.slice(-11), {question: query, result}];
      setTurns(next);
      setQuestion("");
      await kipApi.saveHistory(credentials, "chat", conversationId, {turns: next}, signal);
      void qc.invalidateQueries({queryKey: historyKey});
    } catch (reason) { if (!signal?.aborted) setError(reason instanceof Error ? reason.message : "The question could not be answered."); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <PageTitle title="Knowledge Chat" description="Ask questions and inspect the passages behind each answer.">
      <button className="button" disabled={busy} onClick={() => {setTurns([]); setQuestion(""); setError(""); setConversationId(crypto.randomUUID());}}><Plus size={16} /> New conversation</button>
    </PageTitle>
    {!docs.length && <Empty title="Add a document to ask a question">Upload a file in Document Library to start grounding answers.</Empty>}
    <div className="chat-layout">
      <aside className="panel stack history"><h2 className="section-title"><History size={18} /> Conversations</h2>
        {history.isError && <ErrorMessage>{history.error.message}</ErrorMessage>}
        {history.data?.map((entry) => <button className={entry.entry_id === conversationId ? "button selected" : "button"} key={entry.entry_id} disabled={busy} onClick={() => {
          setConversationId(entry.entry_id); setTurns(entry.payload.turns); setQuestion(""); setError("");
        }}><MessageSquare size={15} aria-hidden="true" /><span>{entry.payload.turns?.[0]?.question || "Conversation"}</span></button>)}
        {!history.data?.length && <p className="muted">Your saved conversations appear here.</p>}
      </aside>
      <div className="panel stack chat-thread">
        <Scope docs={docs} selected={scope} onChange={setScope} />
        {turns.map((turn, turnIndex) => <article key={turnIndex} className="stack message">
          <p className="question">{turn.question}</p>
          <div className="answer-layout">
            <span className="brand-mark answer-avatar" aria-hidden="true"><CircuitBoard size={17} /></span>
            <div className="answer-card stack">
              <Markdown text={turn.result.answer} onCitation={(key) => setPassage(turn.result.sources[Number(key.split(" ").at(-1)) - 1])} />
              {turn.result.sources.length > 0 && <div className="source-tray">
                <h3>Sources <span className="muted">({turn.result.sources.length})</span></h3>
                <div className="actions">{turn.result.sources.map((source, index) => <button key={source.chunk_id ?? index} className="button source-link" aria-label={`Source ${index + 1}`} onClick={() => setPassage(source)} title={source.filename ?? undefined}>
                  {source.filename ? <DocumentName filename={source.filename} /> : `Source ${index + 1}`}
                </button>)}</div>
              </div>}
              <div className="actions answer-actions">
                <button className="text-button" title="Copy answer" onClick={() => void navigator.clipboard.writeText(turn.result.answer)}><Copy size={14} /> Copy</button>
                <button className="text-button" onClick={() => download(turn.result.answer, "kip-answer.md")}><Download size={14} /> Export</button>
              </div>
            </div>
          </div>
        </article>)}
        <form className="stack chat-composer" onSubmit={(event) => {event.preventDefault(); void ask();}}>
          <label>{turns.length ? "Ask a follow-up" : "Your question"}
            <textarea rows={3} maxLength={2000} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What does the source say about…?" />
          </label>
          <ErrorMessage>{error}</ErrorMessage>
          <div className="actions"><button className="button primary" disabled={busy || !question.trim() || !docs.length}><Send size={16} /> {busy ? "Finding relevant passages…" : "Ask KIP"}</button></div>
        </form>
      </div>
    </div>
    {passage && <Passage source={passage} onClose={() => setPassage(undefined)} />}
  </section>;
}
