/**
 * Lists a folder and keeps the answer.
 *
 * A new request cancels the one before it, so a slow answer for an old link never replaces
 * the list of the new one.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { type ApiClient, isAbort, userMessage } from "../api/client";
import type { FolderListing } from "../api/types";

export interface FolderListingState {
  /** The last link sent: the start screen shows it again, and the file list shows it. */
  url: string;
  listing: FolderListing | null;
  loading: boolean;
  /** Why the last link could not be listed. */
  error: string | null;
  list: (url: string) => void;
  /** Forgets the listing and cancels a request still running. The link is kept to edit. */
  reset: () => void;
}

export function useFolderListing(api: ApiClient): FolderListingState {
  const [url, setUrl] = useState("");
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);

  const list = useCallback(
    (folderUrl: string) => {
      request.current?.abort();
      const controller = new AbortController();
      request.current = controller;
      setUrl(folderUrl);
      setLoading(true);
      setError(null);
      api.listFolder(folderUrl, controller.signal).then(
        (result) => {
          setListing(result);
          setLoading(false);
        },
        (failure: unknown) => {
          if (isAbort(failure)) return;
          setError(userMessage(failure));
          setLoading(false);
        },
      );
    },
    [api],
  );

  const reset = useCallback(() => {
    request.current?.abort();
    setListing(null);
    setLoading(false);
  }, []);

  useEffect(
    () => () => {
      request.current?.abort();
    },
    [],
  );

  return { url, listing, loading, error, list, reset };
}
