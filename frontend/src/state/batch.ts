/**
 * A running or finished batch, as the page shows it: every file's latest result, in the order
 * the files were selected, and how the batch ended.
 */

import type { BatchExport, DriveFile, FileResult, FileStatus } from "../api/types";

export type BatchPhase = "running" | "complete" | "stopped" | "failed";

export interface BatchState {
  phase: BatchPhase;
  /** File IDs in selection order. */
  order: readonly string[];
  /** Each file as the folder listing gave it: its type and size are known before any result. */
  files: Readonly<Record<string, DriveFile>>;
  results: Readonly<Record<string, FileResult>>;
  /** The API's export, once the batch is complete. */
  export: BatchExport | null;
  /** Why the batch could not finish, when it failed. */
  error: string | null;
}

export type BatchAction =
  | { type: "file"; result: FileResult }
  | { type: "complete"; export: BatchExport }
  | { type: "stopped" }
  | { type: "failed"; error: string };

/** Every selected file starts as pending, under the name the folder listing gave it. */
export function startBatch(files: readonly DriveFile[]): BatchState {
  const results: Record<string, FileResult> = {};
  for (const file of files) results[file.id] = pendingResult(file);
  return {
    phase: "running",
    order: files.map((file) => file.id),
    files: Object.fromEntries(files.map((file) => [file.id, file])),
    results,
    export: null,
    error: null,
  };
}

export function batchReducer(state: BatchState, action: BatchAction): BatchState {
  switch (action.type) {
    case "file": {
      const previous = state.results[action.result.file_id];
      if (previous === undefined) return state; // not a file of this batch
      // Updates sent before Drive answered carry no name: keep the listing's.
      const result = { ...action.result, name: action.result.name ?? previous.name };
      return { ...state, results: { ...state.results, [result.file_id]: result } };
    }
    case "complete": {
      const results = { ...state.results };
      for (const result of action.export.files) {
        const previous = results[result.file_id];
        results[result.file_id] = { ...result, name: result.name ?? previous?.name ?? null };
      }
      return { ...state, phase: "complete", results, export: action.export };
    }
    case "stopped":
      return state.phase === "running" ? { ...state, phase: "stopped" } : state;
    case "failed":
      return state.phase === "running" ? { ...state, phase: "failed", error: action.error } : state;
  }
}

export function orderedResults(state: BatchState): FileResult[] {
  return state.order.flatMap((id) => state.results[id] ?? []);
}

/** The file the results open on: the first one read, else the first one selected. */
export function defaultFileId(state: BatchState): string | null {
  return state.order.find((id) => state.results[id]?.status === "done") ?? state.order[0] ?? null;
}

export type StatusCounts = Record<FileStatus, number>;

export function countStatuses(state: BatchState): StatusCounts {
  const counts: StatusCounts = { pending: 0, processing: 0, done: 0, failed: 0 };
  for (const result of orderedResults(state)) counts[result.status] += 1;
  return counts;
}

export function isFinal(status: FileStatus): boolean {
  return status === "done" || status === "failed";
}

function pendingResult(file: DriveFile): FileResult {
  return {
    file_id: file.id,
    status: "pending",
    name: file.name,
    kind: null,
    method: null,
    text: null,
    pages: [],
    warnings: [],
    error: null,
  };
}
