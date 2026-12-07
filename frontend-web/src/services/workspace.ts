import { useCallback, useEffect, useRef, useState } from "react";
import { credentialsInvalid, kipApi } from "./api";
import type { WorkspaceCredentials, WorkspaceInfo } from "../types/api";

const activeKey = "kip_active_workspace";
const legacyKey = "kip_workspace_session";

export function useWorkspace() {
  const attempt = useRef(0);
  const [active, setActive] = useState<WorkspaceInfo>();
  const [available, setAvailable] = useState<WorkspaceInfo[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);

  const restore = useCallback(async () => {
    const current = ++attempt.current;
    setBusy(true);
    setError("");
    try {
      let workspaces = await kipApi.workspaces();
      const legacy = localStorage.getItem(legacyKey);
      if (legacy) {
        try {
          const parsed = JSON.parse(legacy) as WorkspaceCredentials;
          const connected = await kipApi.connect(parsed);
          if (current !== attempt.current) return;
          localStorage.setItem(activeKey, connected.workspace_id);
          localStorage.removeItem(legacyKey);
          workspaces = await kipApi.workspaces();
        } catch (reason) {
          if (credentialsInvalid(reason) || reason instanceof SyntaxError) localStorage.removeItem(legacyKey);
          else throw reason;
        }
      }
      if (current !== attempt.current) return;
      setAvailable(workspaces);
      const remembered = localStorage.getItem(activeKey);
      setActive(workspaces.find((item) => item.workspace_id === remembered));
      setRevision(current);
    } catch (reason) {
      if (current === attempt.current) setError(reason instanceof Error ? reason.message : "Could not restore your workspace. Try again.");
    } finally {
      if (current === attempt.current) setBusy(false);
    }
  }, []);

  useEffect(() => {
    void restore();
    return () => { attempt.current += 1; };
  }, [restore]);

  async function activate(request: () => Promise<WorkspaceInfo>) {
    const current = ++attempt.current;
    setActive(undefined);
    setBusy(true);
    setError("");
    try {
      const next = await request();
      const workspaces = await kipApi.workspaces();
      if (current !== attempt.current) return;
      setAvailable(workspaces);
      if (!workspaces.some((item) => item.workspace_id === next.workspace_id)) {
        throw new Error("Your browser did not retain the session. Check cookie settings and reconnect.");
      }
      localStorage.setItem(activeKey, next.workspace_id);
      setActive(next);
      setRevision(current);
    } catch (reason) {
      if (current === attempt.current) setError(reason instanceof Error ? reason.message : "Workspace connection failed.");
    } finally {
      if (current === attempt.current) setBusy(false);
    }
  }

  async function disconnect() {
    if (!active) return;
    setBusy(true);
    setError("");
    try {
      await kipApi.disconnect({ workspaceId: active.workspace_id, workspaceToken: "" });
      localStorage.removeItem(activeKey);
      setAvailable((prior) => prior.filter((item) => item.workspace_id !== active.workspace_id));
      setActive(undefined);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not disconnect. Try again.");
    } finally { setBusy(false); }
  }

  return {
    active, available, busy, error, revision, restore, disconnect,
    create: (name: string) => activate(() => kipApi.createLocalWorkspace(name)),
    connect: (credentials: WorkspaceCredentials) => activate(() => kipApi.connect(credentials)),
    select: (item: WorkspaceInfo) => activate(async () => item),
  };
}
