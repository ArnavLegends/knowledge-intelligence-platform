import { Markdown } from "../components/Markdown";
import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ChevronDown, CircuitBoard, Copy, Download, History, MessageSquare, Plus, Send, Square } from "lucide-react";
import { DocumentName, download, ErrorMessage, PageTitle, Passage, Scope } from "../components/ui";
import { ApiError, endpointUnavailable, kipApi } from "../services/api";
import type { ChatProfile, Conversation, ConversationPage, ConversationTurn, DocumentItem, FeedbackCategory, RAGResponse, SourceItem, WorkspaceCredentials } from "../types/api";

type Draft = {question: string; scope: string[]; explicitEmpty?: boolean; profile: ChatProfile; replacing?: string};
type HistoryPage = ConversationPage & {supportsConversations: boolean};
type Pending = {conversation: string; controller: AbortController};
const emptyDraft: Draft = {question: "", scope: [], profile: "intelligent"};
const pageSize = 25;
const feedbackChoices: [FeedbackCategory, string][] = [
  ["helpful", "Helpful"], ["not_helpful", "Not helpful"], ["incorrect_answer", "Incorrect answer"],
  ["missing_documents", "Missing documents"], ["incorrect_citation", "Incorrect citation"],
  ["incomplete_analysis", "Incomplete analysis"], ["calculation_concern", "Calculation concern"], ["other", "Other"],
];
const suggestions = ["Summarize all my documents", "Compare the key findings", "Where do the sources disagree?"];
const phaseText: Record<string, string> = {
  classifying: "Understanding the request…",
  retrieving_evidence: "Searching the selected documents…",
  collecting_evidence: "Collecting evidence for the analysis…",
  generating: "Preparing the answer…",
  validating: "Validating the result and citations…",
};

function readDrafts(key: string): Record<string, Draft> {
  try { return JSON.parse(sessionStorage.getItem(key) ?? "{}") as Record<string, Draft>; }
  catch { return {}; }
}

function safeStore(storage: Storage, key: string, value: string) {
  try { storage.setItem(key, value); }
  catch { /* Storage can be disabled in private browser sessions. */ }
}

function matchesConversation(conversation: Conversation, search: string): boolean {
  const query = search.toLowerCase();
  return conversation.title.toLowerCase().includes(query) ||
    conversation.turns.some((turn) => turn.question.toLowerCase().includes(query) || turn.answer.toLowerCase().includes(query));
}

async function loadHistoryPage(credentials: WorkspaceCredentials, search: string, offset: number, signal?: AbortSignal): Promise<HistoryPage> {
  try {
    return {...await kipApi.conversationSummaries(credentials, search, offset, pageSize, signal), supportsConversations: true};
  } catch (reason) {
    if (!endpointUnavailable(reason)) throw reason;
  }
  try {
    const page = await kipApi.conversations(credentials, signal, offset);
    return {
      conversations: page.slice(0, pageSize).filter((entry) => matchesConversation(entry, search)),
      next_offset: page.length > pageSize ? offset + pageSize : null,
      supportsConversations: true,
    };
  } catch (reason) {
    if (!endpointUnavailable(reason)) throw reason;
    return {conversations: [], next_offset: null, supportsConversations: false};
  }
}

async function loadArchives(credentials: WorkspaceCredentials, signal?: AbortSignal): Promise<Conversation[]> {
  const old = await kipApi.history<{turns: {question: string; result: RAGResponse}[]}>(credentials, "chat", signal).catch((reason) => {
    if (!endpointUnavailable(reason)) throw reason;
    return [];
  });
  return old.map(({entry_id, payload, updated_at}) => ({
    conversation_id: entry_id,
    title: payload.turns?.[0]?.question || "Conversation",
    created_at: updated_at,
    updated_at,
    turns: (payload.turns ?? []).map(({question, result}, index) => ({
      turn_id: String(index), created_at: updated_at, question, answer: result.answer, sources: result.sources,
    })),
  }));
}

export function KnowledgeChat({docs, inventory, inventoryReady, credentials, conversationId, selectConversation}: {
  docs: DocumentItem[]; inventory: DocumentItem[]; inventoryReady: boolean; credentials: WorkspaceCredentials;
  conversationId?: string; selectConversation: (value?: string, replace?: boolean) => void;
}) {
  const qc = useQueryClient();
  const activeKey = `kip_chat_active:${credentials.workspaceId}`;
  const draftKey = `kip_chat_drafts:${credentials.workspaceId}`;
  const historyKey = ["workspace", credentials.workspaceId, "conversation-summaries"];
  const archiveKey = ["workspace", credentials.workspaceId, "archived-chat"];
  const activeId = conversationId ?? localStorage.getItem(activeKey) ?? "new";
  const [drafts, setDrafts] = useState(() => readDrafts(draftKey));
  const [passage, setPassage] = useState<{conversation: string; source: SourceItem}>();
  const [pending, setPending] = useState<Pending>();
  const [phase, setPhase] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [showJump, setShowJump] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [historyPage, setHistoryPage] = useState({search: "", offset: 0});
  const [rename, setRename] = useState<{id: string; title: string}>();
  const [deleting, setDeleting] = useState<string>();
  const running = useRef<Pending>();
  const mounted = useRef(false);
  const visibleConversation = useRef(activeId);
  const draftsRef = useRef(drafts);
  const composer = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const nearEnd = useRef(true);
  const previousScrollId = useRef<string>();
  const history = useQuery({
    queryKey: [...historyKey, historyPage.search, historyPage.offset],
    queryFn: ({signal}) => loadHistoryPage(credentials, historyPage.search, historyPage.offset, signal),
    placeholderData: keepPreviousData,
  });
  const archives = useQuery({queryKey: archiveKey, queryFn: ({signal}) => loadArchives(credentials, signal)});
  const draft = drafts[activeId] ?? emptyDraft;
  const archive = archives.data?.find((entry) => entry.conversation_id === activeId);
  const detail = useQuery({
    queryKey: ["workspace", credentials.workspaceId, "conversation", activeId],
    enabled: activeId !== "new" && history.data?.supportsConversations !== false,
    queryFn: ({signal}) => kipApi.conversation(credentials, activeId, signal),
    retry: (count, error) => !endpointUnavailable(error) && count < 2,
  });
  const supportsConversations = history.data?.supportsConversations ?? (detail.data ? true : undefined);
  const archived = Boolean(supportsConversations && archive && !detail.data);
  const conversation = detail.data ?? archive;
  const turns = conversation?.turns ?? [];
  const onlyAvailableScope = draft.scope.filter((id) => docs.some((document) => document.document_id === id));
  const signedOut = [history.error, archives.error, detail.error].some((reason) => reason instanceof ApiError && [401, 403].includes(reason.status));
  const missingScope = inventoryReady && onlyAvailableScope.length !== draft.scope.length;
  const loadingHistory = search.trim() !== historyPage.search || history.isPending || history.isPlaceholderData;
  const summaries = history.data?.conversations ?? [];
  const archivedSummaries = historyPage.offset === 0 ? (archives.data ?? [])
    .filter((entry) => matchesConversation(entry, historyPage.search) && !summaries.some((item) => item.conversation_id === entry.conversation_id)) : [];
  const entries = [...summaries, ...archivedSummaries];
  const busy = Boolean(pending);
  const canCompose = !archived && (activeId === "new" || Boolean(conversation) || pending?.conversation === activeId);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    visibleConversation.current = activeId;
    safeStore(localStorage, activeKey, activeId);
    nearEnd.current = true;
  }, [activeId, activeKey]);
  useEffect(() => {
    if (!conversationId && activeId !== "new" && conversation) selectConversation(activeId, true);
  }, [activeId, conversationId, conversation, selectConversation]);
  useEffect(() => {
    const changed = previousScrollId.current !== activeId;
    previousScrollId.current = activeId;
    if (changed) setShowJump(false);
    if (scroll.current && nearEnd.current) {
      const smooth = !changed && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      scroll.current.scrollTo({top: scroll.current.scrollHeight, behavior: smooth ? "smooth" : "instant"});
    }
  }, [activeId, turns.length, conversation?.updated_at, pending?.conversation]);
  useEffect(() => {
    const phrase = search.trim();
    const timer = window.setTimeout(() => setHistoryPage((page) => page.search === phrase ? page : {search: phrase, offset: 0}), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  function setDraft(id: string, value: Draft) {
    let saved = draftsRef.current;
    try { saved = JSON.parse(sessionStorage.getItem(draftKey) ?? JSON.stringify(saved)) as Record<string, Draft>; }
    catch { /* Keep the in-memory draft if browser storage is unavailable. */ }
    const next = {...saved, [id]: value};
    if (!value.question && !value.scope.length && !value.explicitEmpty && !value.replacing && value.profile === "intelligent") delete next[id];
    draftsRef.current = next;
    safeStore(sessionStorage, draftKey, JSON.stringify(next));
    if (mounted.current) setDrafts(next);
  }

  function choose(id: string, replace = false) {
    visibleConversation.current = id;
    safeStore(localStorage, activeKey, id);
    setError(""); setNotice(""); setPassage(undefined); setRename(undefined); setDeleting(undefined);
    setShowHistory(false);
    selectConversation(id, replace);
  }

  function updateConversation(updated: Conversation) {
    qc.setQueryData(["workspace", credentials.workspaceId, "conversation", updated.conversation_id], updated);
    void qc.invalidateQueries({queryKey: historyKey});
  }

  async function ask(request: Draft = draft) {
    const query = request.question.trim();
    if (!query || running.current || supportsConversations === undefined || signedOut || !canCompose) return;
    const controller = new AbortController();
    const job = {conversation: activeId, controller};
    running.current = job;
    setPending(job); setPhase(""); setError(""); setNotice("");
    const signal = controller.signal;
    let id = activeId;
    const documentIds = request.scope.length || request.explicitEmpty ? request.scope : undefined;
    let completedDraft = request;
    try {
      if (supportsConversations) {
        if (id === "new") {
          const created = await kipApi.createConversation(credentials, "New conversation", signal);
          id = created.conversation_id;
          updateConversation(created);
          setDraft(id, request);
          setDraft("new", emptyDraft);
          safeStore(localStorage, activeKey, id);
          if (mounted.current && visibleConversation.current === "new") choose(id, true);
          setPending({...job, conversation: id});
        }
        const updated = await kipApi.askConversation(credentials, id, {
          message: query, document_ids: documentIds, profile: request.profile, replace_turn_id: request.replacing,
        }, signal, (nextPhase) => {
          if (mounted.current) setPhase(nextPhase);
        });
        const reconciled = updated.turns.at(-1)?.reconciled_document_ids;
        if (documentIds && reconciled) completedDraft = {...request, scope: reconciled, explicitEmpty: !reconciled.length};
        updateConversation(updated);
      } else {
        if (documentIds && (!documentIds.length || missingScope)) {
          throw new Error("Update the document scope before using this server.");
        }
        if (id === "new") {
          id = crypto.randomUUID();
          setDraft(id, request);
          setDraft("new", emptyDraft);
          safeStore(localStorage, activeKey, id);
          if (mounted.current && visibleConversation.current === "new") choose(id, true);
          setPending({...job, conversation: id});
        }
        const result = await kipApi.askRag(credentials, query, documentIds, signal);
        const preceding = request.replacing ? turns.slice(0, turns.findIndex((turn) => turn.turn_id === request.replacing)) : turns;
        await kipApi.saveHistory(credentials, "chat", id, {
          turns: [...preceding.map((turn) => ({question: turn.question, result: {answer: turn.answer, sources: turn.sources}})), {question: query, result}],
        }, signal);
        await qc.invalidateQueries({queryKey: archiveKey});
      }
      setDraft(id, {...completedDraft, question: "", replacing: undefined});
    } catch (reason) {
      if (signal.aborted) {
        if (mounted.current) setNotice("Response interrupted. You can retry from the composer.");
        void qc.invalidateQueries({queryKey: historyKey});
        if (id !== "new") void qc.invalidateQueries({queryKey: ["workspace", credentials.workspaceId, "conversation", id]});
      } else {
        if (mounted.current) setError(reason instanceof Error ? reason.message : "The question could not be answered.");
        if (reason instanceof ApiError && reason.code === "response_interrupted") {
          void qc.invalidateQueries({queryKey: historyKey});
          void qc.invalidateQueries({queryKey: ["workspace", credentials.workspaceId, "conversation", id]});
        }
      }
    } finally {
      running.current = undefined;
      if (mounted.current) setPending(undefined);
    }
  }

  async function saveName() {
    if (!rename?.title.trim() || busy) return;
    try {
      updateConversation(await kipApi.renameConversation(credentials, rename.id, rename.title.trim()));
      setRename(undefined);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not rename the conversation."); }
  }

  async function deleteCurrent() {
    if (!deleting || busy) return;
    try {
      await kipApi.deleteConversation(credentials, deleting);
      if (historyPage.offset && summaries.length === 1 && summaries[0].conversation_id === deleting) {
        setHistoryPage((page) => ({...page, offset: Math.max(0, page.offset - pageSize)}));
      }
      qc.removeQueries({queryKey: ["workspace", credentials.workspaceId, "conversation", deleting]});
      void qc.invalidateQueries({queryKey: historyKey});
      setDraft(deleting, emptyDraft);
      choose("new", true);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not delete the conversation."); }
  }

  async function feed(turn: ConversationTurn, category: FeedbackCategory, comment: string) {
    if (busy) return;
    setError("");
    try {
      updateConversation(await kipApi.submitFeedback(credentials, activeId, turn.turn_id, category, comment));
      setNotice("Feedback saved to this conversation.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save feedback."); }
  }

  function edit(turn: ConversationTurn) {
    setDraft(activeId, {...draft, question: turn.question, replacing: turn.turn_id});
    composer.current?.focus();
  }

  function corrective(turn: ConversationTurn) {
    const action = turn.corrective_action;
    if (!action) return;
    setDraft(activeId, {...draft, question: action,
      profile: turn.feedback?.category === "incomplete_analysis" ? "deep" : draft.profile, replacing: undefined});
    composer.current?.focus();
  }

  function scrollToLatest() {
    nearEnd.current = true;
    scroll.current?.scrollTo({top: scroll.current.scrollHeight, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
  }

  return <section className="stack chat-page">
    <PageTitle title="Knowledge Chat" description="Ask questions and inspect the passages behind each answer.">
      <button className="button" onClick={() => choose("new")}><Plus size={16} /> New conversation</button>
    </PageTitle>
    <div className="chat-layout">
      <aside className="panel stack history" aria-label="Conversation history">
        <h2 className="section-title history-heading"><History size={18} /> Conversations</h2>
        <button className="mobile-only history-toggle" type="button" aria-expanded={showHistory} aria-controls="conversation-list" onClick={() => setShowHistory(!showHistory)}><History size={18} /> Conversations <ChevronDown size={16} /></button>
        <div id="conversation-list" className={`stack history-list ${showHistory ? "is-expanded" : ""}`}>
          <label>Search conversations<input type="search" maxLength={200} value={search} onChange={(event) => setSearch(event.target.value)} /></label>
          <ErrorMessage>{history.error?.message ?? archives.error?.message}</ErrorMessage>
          {loadingHistory && <p role="status" className="muted">Loading conversations…</p>}
          {!signedOut && !loadingHistory && <>
            {(historyPage.offset > 0 || history.data?.next_offset != null) && <nav className="actions conversation-pages" aria-label="Conversation pages">
              <button className="button compact" disabled={!historyPage.offset} onClick={() => setHistoryPage({...historyPage, offset: Math.max(0, historyPage.offset - pageSize)})}>Previous</button>
              <span className="muted">Page {1 + historyPage.offset / pageSize}</span>
              <button className="button compact" disabled={history.data?.next_offset == null} onClick={() => {
                if (history.data?.next_offset != null) setHistoryPage({...historyPage, offset: history.data.next_offset});
              }}>Next</button>
            </nav>}
            {entries.map((entry) => <button title={entry.title} aria-current={entry.conversation_id === activeId ? "true" : undefined} className={entry.conversation_id === activeId ? "button selected history-entry" : "button history-entry"} key={entry.conversation_id} onClick={() => choose(entry.conversation_id)}>
              <MessageSquare size={15} aria-hidden="true" /><span>{entry.title}</span>
            </button>)}
            {history.isSuccess && !archives.isPending && !entries.length && <p className="muted">{historyPage.search ? "No matching conversations." : "Your saved conversations appear here."}</p>}
          </>}
        </div>
      </aside>
      {!signedOut && <div className="panel stack chat-thread">
        <div className="chat-scroll stack" ref={scroll} tabIndex={0} aria-label="Messages" onScroll={(event) => {
          const el = event.currentTarget;
          nearEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
          setShowJump(!nearEnd.current);
        }}>
        {conversation && <h2 className="conversation-title">{conversation.title}</h2>}
        {conversation && !archived && supportsConversations && <div className="actions conversation-tools">
          <button className="text-button" disabled={busy} onClick={() => setRename({id: activeId, title: conversation.title})}>Rename</button>
          <button className="text-button danger" disabled={busy} onClick={() => setDeleting(activeId)}>Delete conversation</button>
          {turns.length > 0 && <button className="text-button" onClick={() => download(JSON.stringify(conversation, null, 2), "kip-conversation.json", "application/json")}>Export conversation</button>}
        </div>}
        {rename?.id === activeId && <form className="form-row" onSubmit={(event) => {event.preventDefault(); void saveName();}}>
          <label>Conversation name<input maxLength={120} value={rename.title} onChange={(event) => setRename({...rename, title: event.target.value})} /></label>
          <button className="button" disabled={!rename.title.trim() || busy}>Save name</button>
          <button className="button" type="button" onClick={() => setRename(undefined)}>Cancel</button>
        </form>}
        {deleting === activeId && <div className="notice stack" role="alertdialog" aria-label="Confirm conversation deletion"><p>Delete this conversation and its feedback?</p><div className="actions"><button className="button danger" onClick={() => void deleteCurrent()}>Delete permanently</button><button className="button" onClick={() => setDeleting(undefined)}>Cancel</button></div></div>}
        {activeId !== "new" && !conversation && detail.isFetching && <p role="status" className="muted">Loading conversation…</p>}
        {!conversation && !archives.isPending && detail.isError && <ErrorMessage>{endpointUnavailable(detail.error) ? "This conversation is unavailable in the current workspace." : detail.error.message}</ErrorMessage>}
        {archived && <p className="notice">This conversation was saved by an earlier version of KIP. Open a new conversation to use follow-ups and feedback.</p>}
        {canCompose && !turns.length && !pending && <div className="actions suggestions" aria-label="Suggested questions">{suggestions.map((item) => <button className="button compact" key={item} onClick={() => {setDraft(activeId, {...draft, question: item}); composer.current?.focus();}}>{item}</button>)}</div>}
        {turns.length > 0 && <div className="chat-messages stack">
          {turns.map((turn, index) => <ChatTurn key={turn.turn_id} turn={turn} inventory={inventory} busy={busy}
            onPassage={(source) => setPassage({conversation: activeId, source})}
            onCopy={async () => {
              try {await navigator.clipboard.writeText(turn.answer); setNotice("Answer copied.");}
              catch {setError("Clipboard access is unavailable.");}
            }}
            canEdit={!archived} canFeedback={Boolean(supportsConversations && !archived)}
            onEdit={() => edit(turn)}
            onRegenerate={index === turns.length - 1 ? () => void ask({...draft, question: turn.question, replacing: turn.turn_id}) : undefined}
            onFeedback={(category, comment) => feed(turn, category, comment)} onCorrective={() => corrective(turn)} />)}
        </div>}
        </div>
        {showJump && turns.length > 0 && <button className="button compact jump-latest" onClick={scrollToLatest}><ArrowDown size={15} /> Jump to latest message</button>}
        {canCompose && <form className="stack chat-composer" onSubmit={(event) => {event.preventDefault(); void ask();}}>
          <Scope docs={docs} selected={draft.scope} disabled={busy} explicitEmpty={draft.explicitEmpty} onChange={(scope) => setDraft(activeId, {...draft, scope, explicitEmpty: false})} />
          {missingScope && <div className="actions scope-notice">
            <p className="muted">Some documents in this scope are no longer searchable.</p>
            <button type="button" className="button compact" disabled={busy} onClick={() => setDraft(activeId, {...draft, scope: onlyAvailableScope, explicitEmpty: !onlyAvailableScope.length})}>Update scope</button>
          </div>}
          {draft.replacing && <div className="actions"><p className="muted">Resubmitting will replace this answer and any later messages.</p><button className="text-button" type="button" onClick={() => setDraft(activeId, {...draft, replacing: undefined})}>Cancel edit</button></div>}
          <label>{turns.length ? "Ask a follow-up" : "Your question"}
            <textarea ref={composer} rows={2} maxLength={4000} value={draft.question} disabled={pending?.conversation === activeId} onChange={(event) => setDraft(activeId, {...draft, question: event.target.value})} placeholder="What does the source say about…?" />
          </label>
          <div className="form-row">
            {supportsConversations && <label>Analysis depth<select disabled={busy} value={draft.profile} onChange={(event) => setDraft(activeId, {...draft, profile: event.target.value as ChatProfile})}><option value="quick">Quick</option><option value="intelligent">Intelligent</option><option value="deep">Deep</option></select></label>}
            <div className="actions">
              {pending && <button className="button" type="button" onClick={() => pending.controller.abort()}><Square size={15} /> Stop response</button>}
              <button className="button primary" disabled={busy || !draft.question.trim() || supportsConversations === undefined}><Send size={16} /> {draft.replacing ? "Resubmit" : "Ask KIP"}</button>
            </div>
          </div>
        </form>}
        {pending && <p className="muted" role="status">{phaseText[phase] ?? "KIP is preparing the response…"} You can keep using the workspace.</p>}
        <ErrorMessage>{error}</ErrorMessage>
        {notice && <p role="status" className="notice toast">{notice}</p>}
      </div>}
    </div>
    {passage?.conversation === activeId && !signedOut && <Passage source={passage.source} onClose={() => setPassage(undefined)} />}
  </section>;
}

function ChatTurn({turn, inventory, busy, canEdit, canFeedback, onEdit, onRegenerate, onPassage, onCopy, onFeedback, onCorrective}: {
  turn: ConversationTurn; inventory: DocumentItem[]; busy: boolean; canEdit: boolean; canFeedback: boolean;
  onEdit: () => void; onRegenerate?: () => void; onPassage: (source: SourceItem) => void; onCopy: () => void;
  onFeedback: (category: FeedbackCategory, comment: string) => Promise<void>; onCorrective: () => void;
}) {
  const [category, setCategory] = useState<FeedbackCategory>(turn.feedback?.category ?? "helpful");
  const [comment, setComment] = useState(turn.feedback?.comment ?? "");
  const [saving, setSaving] = useState(false);
  const [showExcluded, setShowExcluded] = useState(false);
  const groups = new Map<string, {source: SourceItem; index: number}[]>();
  const execution = turn.execution;
  const excluded = execution?.excluded_documents ?? [];
  const providers = Object.entries(execution?.provider_status ?? {});
  turn.sources.forEach((source, index) => {
    const key = source.document_id ?? source.filename ?? String(index);
    groups.set(key, [...(groups.get(key) ?? []), {source, index}]);
  });
  function citationKey(source: SourceItem, index: number) {
    return typeof source.metadata?.citation === "string" ? source.metadata.citation : `Source ${source.rank || index + 1}`;
  }
  const scope = execution ? [
    ["Available", execution.available_document_ids], ["Selected", execution.selected_document_ids],
    ["Searchable in scope", execution.ready_document_ids], ["Searched", execution.attempted_document_ids],
    ["Retrieved", execution.retrieved_document_ids], ["Represented", execution.represented_document_ids], ["Cited", execution.cited_document_ids],
  ] as const : [];

  return <article className="stack message">
    {turn.question.length > 240 ? <details className="question"><summary>{turn.question.slice(0, 220)}… <span className="muted">Show full question</span></summary><p>{turn.question}</p></details> : <p className="question">{turn.question}</p>}
    {canEdit && <button type="button" className="text-button edit-question" disabled={busy} onClick={onEdit}>Edit question</button>}
    <div className="answer-layout">
      <span className="brand-mark answer-avatar" aria-hidden="true"><CircuitBoard size={17} /></span>
      <div className="answer-card stack">
        <Markdown text={turn.answer} onCitation={(key) => {
          const source = turn.sources.find((item, index) => citationKey(item, index) === key);
          if (source) onPassage(source);
        }} />
        {turn.sources.length > 0 && <div className="source-tray">
          <h3>Sources <span className="muted">({groups.size} {groups.size === 1 ? "document" : "documents"} · {turn.sources.length} {turn.sources.length === 1 ? "passage" : "passages"})</span></h3>
          <div className="actions">{[...groups.entries()].map(([key, items]) => {
            const first = items[0];
            return items.length === 1
              ? <button key={key} className="button source-link" aria-label={citationKey(first.source, first.index)} onClick={() => onPassage(first.source)}>{first.source.filename ? <DocumentName filename={first.source.filename} /> : citationKey(first.source, first.index)}</button>
              : <details key={key} className="source-group"><summary>{first.source.filename ?? "Document"} · {items.length} passages</summary><div className="actions">{items.map(({source, index}) => <button key={index} className="button source-link" onClick={() => onPassage(source)}>{citationKey(source, index)}</button>)}</div></details>;
          })}</div>
        </div>}
        {execution && <details className="execution-details">
          <summary>Execution and coverage · {execution.status.replaceAll("_", " ")}</summary>
          <div className="stack">
            <p className="muted">{execution.strategy.replaceAll("_", " ")} · {execution.intent.replaceAll("_", " ")}</p>
            <dl className="coverage-counts">{scope.map(([label, items]) => <div key={label}><dt>{label}</dt><dd>{items.length}</dd></div>)}</dl>
            {Boolean(execution.workspace_ready_document_ids?.length) && <p className="muted">{execution.workspace_ready_document_ids?.length} searchable documents in the workspace at execution</p>}
            {execution.selected_document_ids.length > 0 && <div><strong>Document scope at execution</strong><ul>{execution.selected_document_ids.map((id) => {
              const current = inventory.find((doc) => doc.document_id === id);
              const source = turn.sources.find((item) => item.document_id === id);
              const excluded = execution.uncovered_documents.find((item) => item.document_id === id);
              return <li key={id}>{source?.filename ?? excluded?.filename ?? current?.filename ?? id}{!current ? " · Unavailable in the current workspace" : ""}</li>;
            })}</ul></div>}
            {execution.uncovered_documents.length > 0 && <div><strong>Uncovered documents</strong><ul>{execution.uncovered_documents.map((item) => <li key={item.document_id}>{item.filename ?? item.document_id} · {item.reason ?? "Reason unavailable"}</li>)}</ul></div>}
            {excluded.length > 0 && <details onToggle={(event) => setShowExcluded(event.currentTarget.open)}><summary>Outside the selected scope ({excluded.length})</summary>
              {showExcluded && <ul>{excluded.map((item) => <li key={item.document_id}>{item.filename ?? item.document_id} · {item.reason ?? "Reason unavailable"}</li>)}</ul>}
            </details>}
            {providers.length > 0 && <dl className="system-list">{providers.map(([provider, status]) => <div key={provider}><dt>{provider.replaceAll("_", " ")}</dt><dd>{status}</dd></div>)}</dl>}
            {execution.limitations.map((limitation, index) => <p className="notice" key={index}>{limitation}</p>)}
            <small className="muted">Execution ID {execution.execution_id}</small>
          </div>
        </details>}
        {Boolean(turn.calculations?.length) && <details className="execution-details"><summary>Calculation provenance</summary>
          <ul>{turn.calculations?.map((result) => <li key={result.calculation_id}>{result.operation.replaceAll("_", " ")} · {result.row_count.toLocaleString()} rows {result.is_complete ? "" : "· partial"} · {result.calculation_id}</li>)}</ul>
        </details>}
        <div className="actions answer-actions">
          <button className="text-button" onClick={onCopy}><Copy size={14} /> Copy</button>
          <button className="text-button" onClick={() => download(turn.answer, "kip-answer.md")}><Download size={14} /> Export</button>
          {canEdit && onRegenerate && <button className="text-button" disabled={busy} onClick={onRegenerate}>Regenerate</button>}
        </div>
        {canFeedback && <details className="execution-details"><summary>{turn.feedback ? "Response feedback saved" : "Give response feedback"}</summary>
          <form className="stack" onSubmit={(event) => {
            event.preventDefault();
            setSaving(true);
            void onFeedback(category, comment).finally(() => setSaving(false));
          }}>
            <label>Response feedback<select aria-label="Response feedback" value={category} onChange={(event) => setCategory(event.target.value as FeedbackCategory)}>{feedbackChoices.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label>Comment (optional)<textarea rows={2} maxLength={1200} value={comment} onChange={(event) => setComment(event.target.value)} /></label>
            <div className="actions"><button className="button" disabled={busy || saving}>Save feedback</button>{turn.corrective_action && <button className="button" type="button" disabled={busy} onClick={onCorrective}>{turn.corrective_action}</button>}</div>
          </form>
        </details>}
      </div>
    </div>
  </article>;
}
