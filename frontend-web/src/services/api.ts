import type {
  AgentMode,
  AgentResponse,
  AnalyticsRequest,
  AnalyticsResult,
  CapabilitiesResponse,
  DocumentItem,
  ExecutionProfile,
  HistoryEntry,
  RecoveryFile,
  RAGResponse,
  WorkspaceCredentials,
  WorkspaceInfo,
} from "../types/api";

function authHeaders(creds: WorkspaceCredentials): Record<string, string> {
  const h: Record<string, string> = {
    "X-KIP-Workspace-ID": creds.workspaceId,
  };
  if (creds.workspaceToken) {
    h["X-KIP-Workspace-Token"] = creds.workspaceToken;
  }
  return h;
}

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

export function credentialsInvalid(error: unknown): boolean {
  return error instanceof ApiError && error.code === "workspace_credentials_invalid";
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let payload: { error?: { code?: string; message?: string }; detail?: unknown } = {};
    try {
      payload = await res.json();
    } catch {
      // Reverse proxies may return an HTML error page.
    }
    const messages: Record<number, string> = {
      401: "Reconnect to your workspace to continue.",
      403: "This workspace does not grant access to that action.",
      413: "Choose a smaller file or split it into smaller documents.",
      429: "A request limit was reached. Check workspace capacity or try again shortly.",
      503: "KIP is temporarily unavailable. Try again shortly.",
      504: "The request timed out. Try a smaller document scope or retry shortly.",
    };
    const detail = typeof payload?.detail === "string" ? payload.detail : undefined;
    throw new ApiError(res.status, payload?.error?.code ?? "request_failed",
      payload?.error?.message || detail || messages[res.status] ||
      `KIP could not complete the request (HTTP ${res.status}). Try again.`);
  }
  return (await res.json()) as T;
}

export const kipApi = {
  async workspaces(signal?: AbortSignal): Promise<WorkspaceInfo[]> {
    return handleJson(await fetch("/api/v1/workspaces/session", { signal, cache: "no-store" }));
  },

  async connect(creds: WorkspaceCredentials): Promise<WorkspaceInfo> {
    return handleJson(await fetch("/api/v1/workspaces/session", { method: "POST", headers: authHeaders(creds) }));
  },

  async disconnect(creds: WorkspaceCredentials): Promise<void> {
    const res = await fetch("/api/v1/workspaces/session", { method: "DELETE", headers: authHeaders(creds) });
    if (!res.ok) await handleJson(res);
  },

  async recovery(creds: WorkspaceCredentials): Promise<RecoveryFile> {
    return handleJson(await fetch("/api/v1/workspaces/recovery", { method: "POST", headers: authHeaders(creds) }));
  },

  async history<T>(creds: WorkspaceCredentials, kind: "chat" | "agent", signal?: AbortSignal): Promise<HistoryEntry<T>[]> {
    return handleJson(await fetch(`/api/v1/workspaces/history/${kind}`, { headers: authHeaders(creds), signal, cache: "no-store" }));
  },

  async saveHistory(creds: WorkspaceCredentials, kind: "chat" | "agent", entryId: string, payload: unknown, signal?: AbortSignal) {
    const response = await fetch(`/api/v1/workspaces/history/${kind}/${encodeURIComponent(entryId)}`, {
      method: "PUT", headers: { ...authHeaders(creds), "Content-Type": "application/json" },
      body: JSON.stringify(payload), signal,
    });
    if (!response.ok) await handleJson(response);
  },
  async health(): Promise<{ status: string }> {
    const res = await fetch("/health");
    return handleJson(res);
  },

  async capabilities(): Promise<CapabilitiesResponse> {
    const res = await fetch("/api/v1/capabilities");
    return handleJson(res);
  },

  async createLocalWorkspace(name: string): Promise<{
    workspace_id: string;
    name: string;
    token: string;
  }> {
    const res = await fetch("/api/v1/workspaces/local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    return handleJson(res);
  },

  async listDocuments(creds: WorkspaceCredentials, signal?: AbortSignal): Promise<DocumentItem[]> {
    const res = await fetch("/api/v1/documents", {
      headers: authHeaders(creds),
      signal,
    });
    const data = await handleJson<{ documents?: DocumentItem[] } | DocumentItem[]>(res);
    return Array.isArray(data) ? data : data.documents ?? [];
  },

  async uploadDocument(
    creds: WorkspaceCredentials,
    file: File,
    documentId?: string,
    signal?: AbortSignal,
  ): Promise<Record<string, unknown>> {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(documentId ? `/api/v1/documents/${encodeURIComponent(documentId)}/replace` : "/api/v1/documents", {
      method: "POST",
      headers: authHeaders(creds),
      body: form,
      signal,
    });
    return handleJson(res);
  },

  async reindex(creds: WorkspaceCredentials, id: string) {
    return handleJson(await fetch(`/api/v1/documents/${encodeURIComponent(id)}/reindex`, { method: "POST", headers: authHeaders(creds) }));
  },

  async preview(creds: WorkspaceCredentials, id: string, signal?: AbortSignal): Promise<{ filename: string; text: string; truncated: boolean }> {
    return handleJson(await fetch(`/api/v1/documents/${encodeURIComponent(id)}/preview`, { headers: authHeaders(creds), signal }));
  },

  async deleteDocument(creds: WorkspaceCredentials, docId: string): Promise<void> {
    const res = await fetch(`/api/v1/documents/${encodeURIComponent(docId)}`, {
      method: "DELETE",
      headers: authHeaders(creds),
    });
    await handleJson(res);
  },

  async askRag(
    creds: WorkspaceCredentials,
    query: string,
    documentIds?: string[],
    signal?: AbortSignal,
  ): Promise<RAGResponse> {
    const res = await fetch("/api/v1/rag/answer", {
      method: "POST",
      headers: {
        ...authHeaders(creds),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ query, document_ids: documentIds }),
      signal,
    });
    return handleJson(res);
  },

  async runAgent(
    creds: WorkspaceCredentials,
    payload: {
      task: string;
      mode: AgentMode;
      profile: ExecutionProfile;
      document_ids?: string[];
      summary_style?: "individual" | "combined";
      analytics_only?: boolean;
    },
    signal?: AbortSignal,
  ): Promise<AgentResponse> {
    const res = await fetch("/api/v1/agents/run", {
      method: "POST",
      headers: {
        ...authHeaders(creds),
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      signal,
    });
    return handleJson(res);
  },

  async runAnalytics(
    creds: WorkspaceCredentials,
    payload: AnalyticsRequest,
    signal?: AbortSignal,
  ): Promise<AnalyticsResult> {
    const res = await fetch("/api/v1/analytics/run", {
      method: "POST",
      headers: {
        ...authHeaders(creds),
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      signal,
    });
    return handleJson(res);
  },
};
