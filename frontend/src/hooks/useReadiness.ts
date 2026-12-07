/** Asks the API once whether OCR can run, for the badge in the header. */

import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import { isAbort } from "../api/client";

export type ReadinessState = "checking" | "ready" | "unavailable" | "unknown";

export function useReadiness(api: ApiClient): ReadinessState {
  const [state, setState] = useState<ReadinessState>("checking");

  useEffect(() => {
    const controller = new AbortController();
    api.checkReadiness(controller.signal).then(
      (readiness) => {
        setState(readiness.status);
      },
      (error: unknown) => {
        if (!isAbort(error)) setState("unknown");
      },
    );
    return () => {
      controller.abort();
    };
  }, [api]);

  return state;
}
