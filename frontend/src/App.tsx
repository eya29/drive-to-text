/**
 * The three steps: paste a folder link, choose the files, read them. Which screen shows
 * follows from the state: no listing yet, a listing, or a batch.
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
import { ProgressScreen } from "./components/ProgressScreen";
import { ResultsScreen } from "./components/ResultsScreen";
import { StartScreen } from "./components/StartScreen";
import { useBatch } from "./hooks/useBatch";
import { useNow } from "./hooks/useNow";
import { useReadiness } from "./hooks/useReadiness";

const defaultApi = createApiClient();

type BatchView = "progress" | "results";

export function App({ api = defaultApi }: { api?: ApiClient }) {
  const readiness = useReadiness(api);
  const [url, setUrl] = useState("");
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [listingError, setListingError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const listRequest = useRef<AbortController | null>(null);

  const run = useBatch(api);
  const batch = run.batch;
  // The user's choice; until they make one, a running batch shows its progress.
  const [chosenView, setChosenView] = useState<BatchView | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const now = useNow(batch?.phase === "running");
  const elapsed = (run.finishedAt ?? now) - (run.startedAt ?? now);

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
    run.reset();
    setListing(null);
    setLoading(false);
    setChosenView(null);
    setSelectedId(null);
  }

  let screen;
  if (batch !== null && listing !== null) {
    const view = chosenView ?? (batch.phase === "running" ? "progress" : "results");
    screen =
      view === "progress" && batch.phase === "running" ? (
        <ProgressScreen
          batch={batch}
          elapsedMilliseconds={elapsed}
          onStop={run.stop}
          onView={(fileId) => {
            setSelectedId(fileId);
            setChosenView("results");
          }}
        />
      ) : (
        <ResultsScreen
          batch={batch}
          folderName={listing.folder.name}
          selectedId={selectedId ?? firstDone(batch.order, batch.results)}
          elapsedMilliseconds={elapsed}
          onSelect={setSelectedId}
          onBackToProgress={() => {
            setChosenView("progress");
          }}
          onNewFolder={backToStart}
        />
      );
  } else if (listing !== null) {
    screen = (
      <FilesScreen
        key={listing.folder.id}
        url={url}
        listing={listing}
        starting={run.starting}
        error={run.startError}
        onChangeFolder={backToStart}
        onStart={(files, languages) => {
          setChosenView(null);
          setSelectedId(null);
          run.start(files, languages);
        }}
      />
    );
  } else {
    screen = (
      <StartScreen initialUrl={url} loading={loading} error={listingError} onSubmit={listFolder} />
    );
  }

  return (
    <div className="app">
      <Header readiness={readiness} onHome={backToStart} />
      {screen}
    </div>
  );
}

function firstDone(
  order: readonly string[],
  results: Readonly<Record<string, { status: string }>>,
): string | null {
  return order.find((id) => results[id]?.status === "done") ?? order[0] ?? null;
}
