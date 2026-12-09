import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, endpointUnavailable, kipApi } from "./api";
import type { CapabilitiesResponse, IngestionAction, IngestionBatch } from "../types/api";

export interface UploadTransfer {
  id: string;
  file: File;
  state: "queued" | "uploading" | "indexed" | "failed";
  message?: string;
  target?: string;
  ocr?: boolean;
}

const terminal = new Set(["indexed", "ready", "complete", "completed", "failed", "failed_permanently", "cancelled", "canceled", "partially_extracted"]);
export function batchInProgress(batch: IngestionBatch): boolean {
  return batch.files.some((file) => !terminal.has(file.state));
}

export function useUploadQueue(workspaceId?: string, caps?: CapabilitiesResponse) {
  const qc = useQueryClient();
  const [transfersByWorkspace, setTransfers] = useState<Record<string, UploadTransfer[]>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const activeTransfers = useRef(new Set<string>());
  const credentials = {workspaceId: workspaceId ?? "", workspaceToken: ""};
  const key = ["workspace", workspaceId, "ingestion"];
  const batches = useQuery({
    queryKey: key,
    enabled: Boolean(workspaceId),
    queryFn: async ({signal}) => {
      try {
        return await kipApi.ingestionBatches(credentials, signal);
      } catch (error) {
        if (endpointUnavailable(error)) return [];
        throw error;
      }
    },
    refetchInterval: (query) => query.state.data?.some(batchInProgress) ? 1500 : 15000,
    refetchIntervalInBackground: true,
  });
  const states = batches.data?.flatMap((batch) => batch.files.map((file) => `${file.id}:${file.state}:${file.analytics_ready}`)).join(",");
  useEffect(() => {
    if (!workspaceId || !states) return;
    void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "documents"]});
    void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "analytics-datasets"]});
    void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "storage-capacity"]});
  }, [qc, states, workspaceId]);

  function updateBatch(batch: IngestionBatch) {
    qc.setQueryData<IngestionBatch[]>(key, (items) => [batch, ...((items ?? []).filter((item) => item.id !== batch.id))]);
    void qc.invalidateQueries({queryKey: key});
  }

  async function enqueue(files: File[], target?: string, retried?: string, ocr?: boolean) {
    if (!workspaceId || !files.length || activeTransfers.current.has(workspaceId)) return;
    activeTransfers.current.add(workspaceId);
    const jobs: UploadTransfer[] = files.map((file) => ({id: crypto.randomUUID(), file, state: "queued", target, ocr}));
    const change = (update: (items: UploadTransfer[]) => UploadTransfer[]) => {
      setTransfers((items) => ({...items, [workspaceId]: update(items[workspaceId] ?? [])}));
    };
    change((items) => [...items.filter((job) => job.id !== retried).slice(-30), ...jobs]);
    setErrors((items) => ({...items, [workspaceId]: ""}));
    const setJob = (id: string, update: Partial<UploadTransfer>) => change((items) => items.map((job) => job.id === id ? {...job, ...update} : job));

    try {
      const allowed = jobs.filter(({file, id}) => {
        const extension = file.name.split(".").at(-1)?.toLowerCase();
        if (!file.size) {
          setJob(id, {state: "failed", message: "Uploaded file is empty."});
          return false;
        }
        if (!caps || (file.size <= caps.max_upload_bytes && extension && caps.supported_formats.includes(extension))) return true;
        setJob(id, {state: "failed", message: "Check the file format and upload size limit."});
        return false;
      });
      if (!allowed.length) return;
      if (!target) {
        const capacity = await qc.fetchQuery({
          queryKey: ["workspace", workspaceId, "storage-capacity"], staleTime: 15_000, retry: false,
          queryFn: async ({signal}) => {
            try { return await kipApi.storageCapacity(credentials, signal); }
            catch (reason) { if (endpointUnavailable(reason)) return null; throw reason; }
          },
        }).catch(() => null);
        const size = Math.max(1, capacity?.limits.batch_files ?? 20);
        let legacy = false;
        for (let offset = 0; offset < allowed.length; offset += size) {
          const group = allowed.slice(offset, offset + size);
          try {
            updateBatch(await kipApi.submitIngestion(credentials, group.map((job) => job.file), ocr));
            const accepted = new Set(group.map((job) => job.id));
            change((items) => items.filter((job) => !accepted.has(job.id)));
          } catch (reason) {
            if (offset === 0 && endpointUnavailable(reason)) {
              legacy = true;
              break;
            }
            const message = reason instanceof Error ? reason.message : "Upload failed.";
            const capped = reason instanceof ApiError && reason.status === 429;
            const rejected = capped ? allowed.slice(offset) : group;
            const rejectedIds = new Set(rejected.map((job) => job.id));
            change((items) => items.map((job) => rejectedIds.has(job.id) ? {...job, state: "failed", message} : job));
            if (capped) break;
          }
        }
        if (!legacy) return;
      }
      for (const job of allowed) {
        setJob(job.id, {state: "uploading"});
        try {
          await kipApi.uploadDocument(credentials, job.file, target);
          setJob(job.id, {state: "indexed"});
        } catch (reason) {
          setJob(job.id, {state: "failed", message: reason instanceof Error ? reason.message : "Upload failed."});
        }
      }
    } finally {
      activeTransfers.current.delete(workspaceId);
      void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "documents"]});
      void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "analytics-datasets"]});
      void qc.invalidateQueries({queryKey: ["workspace", workspaceId, "storage-capacity"]});
    }
  }

  async function control(id: string, action: IngestionAction, fileIds?: string[]) {
    if (!workspaceId) return;
    setErrors((items) => ({...items, [workspaceId]: ""}));
    try {
      updateBatch(await kipApi.controlIngestion(credentials, id, action, fileIds));
    } catch (reason) {
      setErrors((items) => ({...items, [workspaceId]: reason instanceof Error ? reason.message : "The queue action could not be completed."}));
    }
  }

  async function supplyPassword(id: string, fileId: string, password: string) {
    if (!workspaceId) return;
    updateBatch(await kipApi.supplyIngestionPassword(credentials, id, fileId, password));
  }

  const transfers = workspaceId ? transfersByWorkspace[workspaceId] ?? [] : [];
  return {
    batches: batches.data ?? [], transfers, submitting: transfers.some((job) => job.state === "queued" || job.state === "uploading"),
    error: (workspaceId ? errors[workspaceId] : undefined) || batches.error?.message,
    enqueue, control, supplyPassword,
  };
}

export type UploadQueue = ReturnType<typeof useUploadQueue>;
