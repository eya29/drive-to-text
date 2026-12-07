/**
 * Runs a batch and keeps its state.
 *
 * The page stays on the file list until the first event arrives, so a batch the API refuses
 * (no file, too many files) shows its message there, next to the button that started it.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type ApiClient, NETWORK_ERROR_MESSAGE, isAbort } from "../api/client";
import type { DriveFile, OcrLanguage } from "../api/types";
import { type BatchAction, type BatchState, batchReducer, startBatch } from "../state/batch";

export interface BatchRun {
  batch: BatchState | null;
  /** Waiting for the API to accept the batch. */
  starting: boolean;
  /** Why the API refused to start the batch. */
  startError: string | null;
  startedAt: number | null;
  finishedAt: number | null;
  start: (files: DriveFile[], languages: OcrLanguage[]) => void;
  /** Stops the batch: closing the stream tells the server to stop reading the files. */
  stop: () => void;
  reset: () => void;
}

export function useBatch(api: ApiClient, now: () => number = Date.now): BatchRun {
  const [batch, setBatch] = useState<BatchState | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [finishedAt, setFinishedAt] = useState<number | null>(null);
  const controller = useRef<AbortController | null>(null);

  const apply = useCallback(
    (action: BatchAction) => {
      setBatch((current) => (current === null ? null : batchReducer(current, action)));
      if (action.type !== "file") setFinishedAt(now());
    },
    [now],
  );

  const start = useCallback(
    (files: DriveFile[], languages: OcrLanguage[]) => {
      controller.current?.abort();
      const run = new AbortController();
      controller.current = run;
      setStarting(true);
      setStartError(null);
      let accepted = false;

      api
        .runBatch(
          files,
          languages,
          (result) => {
            if (!accepted) {
              accepted = true;
              setBatch(startBatch(files));
              setStarting(false);
              setStartedAt(now());
              setFinishedAt(null);
            }
            apply({ type: "file", result });
          },
          run.signal,
        )
        .then(
          (batchExport) => {
            apply({ type: "complete", export: batchExport });
          },
          (error: unknown) => {
            if (isAbort(error)) {
              if (accepted) apply({ type: "stopped" });
              else setStarting(false);
              return;
            }
            const message = error instanceof ApiError ? error.message : NETWORK_ERROR_MESSAGE;
            if (accepted) {
              apply({ type: "failed", error: message });
            } else {
              setStarting(false);
              setStartError(message);
            }
          },
        );
    },
    [api, apply, now],
  );

  const stop = useCallback(() => {
    controller.current?.abort();
  }, []);

  const reset = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    setBatch(null);
    setStarting(false);
    setStartError(null);
  }, []);

  // Leaving the page stops the batch, as closing the tab would.
  useEffect(
    () => () => {
      controller.current?.abort();
    },
    [],
  );

  return { batch, starting, startError, startedAt, finishedAt, start, stop, reset };
}
