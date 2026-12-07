/**
 * The steps: paste a folder link, then choose the files. Which screen shows follows from the
 * state: no listing yet, or a listing.
 */

import { useEffect, useRef, useState } from "react";

import {
  ApiError,
  type ApiClient,
  NETWORK_ERROR_MESSAGE,
  createApiClient,
  isAbort,
} from "./api/client";
import type { FolderListing } from "./api/types";
import { FilesScreen } from "./components/FilesScreen";
import { Header } from "./components/Header";
import { StartScreen } from "./components/StartScreen";
import { useReadiness } from "./hooks/useReadiness";

const defaultApi = createApiClient();

export function App({ api = defaultApi }: { api?: ApiClient }) {
  const readiness = useReadiness(api);
  const [url, setUrl] = useState("");
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [listingError, setListingError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const listRequest = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      listRequest.current?.abort();
    },
    [],
  );

  function listFolder(folderUrl: string) {
    listRequest.current?.abort();
    const request = new AbortController();
    listRequest.current = request;
    setUrl(folderUrl);
    setLoading(true);
    setListingError(null);
    api.listFolder(folderUrl, request.signal).then(
      (result) => {
        setListing(result);
        setLoading(false);
      },
      (error: unknown) => {
        if (isAbort(error)) return;
        setListingError(error instanceof ApiError ? error.message : NETWORK_ERROR_MESSAGE);
        setLoading(false);
      },
    );
  }

  function backToStart() {
    listRequest.current?.abort();
    setListing(null);
    setLoading(false);
  }

  return (
    <div className="app">
      <Header readiness={readiness} onHome={backToStart} />
      {listing === null ? (
        <StartScreen
          initialUrl={url}
          loading={loading}
          error={listingError}
          onSubmit={listFolder}
        />
      ) : (
        <FilesScreen
          key={listing.folder.id}
          url={url}
          listing={listing}
          // Starting the batch comes with the batch screens.
          starting={false}
          error={null}
          onChangeFolder={backToStart}
          onStart={() => undefined}
        />
      )}
    </div>
  );
}
