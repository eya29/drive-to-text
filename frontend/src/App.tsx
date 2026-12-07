/**
 * The three steps: paste a folder link, choose the files, read them. Which screen shows
 * follows from the state: no listing yet, a listing, or a batch.
 */

import { useState } from "react";

import { type ApiClient, createApiClient } from "./api/client";
import { FilesScreen } from "./components/FilesScreen";
import { Header } from "./components/Header";
import { ProgressScreen } from "./components/ProgressScreen";
import { ResultsScreen } from "./components/ResultsScreen";
import { StartScreen } from "./components/StartScreen";
import { useBatch } from "./hooks/useBatch";
import { useFolderListing } from "./hooks/useFolderListing";
import { useNow } from "./hooks/useNow";
import { useReadiness } from "./hooks/useReadiness";
import { defaultFileId } from "./state/batch";

const defaultApi = createApiClient();

type BatchView = "progress" | "results";

export const LEAVE_RUNNING_BATCH_MESSAGE =
  "A batch is still running. Leave anyway? It will stop, and the text read so far will be lost.";

export function App({ api = defaultApi }: { api?: ApiClient }) {
  const readiness = useReadiness(api);
  const folder = useFolderListing(api);
  const listing = folder.listing;

  const run = useBatch(api);
  const batch = run.batch;
  // The user's choice; until they make one, a running batch shows its progress.
  const [chosenView, setChosenView] = useState<BatchView | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const now = useNow(batch?.phase === "running");
  const elapsed = (run.finishedAt ?? now) - (run.startedAt ?? now);

  function backToStart() {
    folder.reset();
    run.reset();
    setChosenView(null);
    setSelectedId(null);
  }

  function goHome() {
    // The logo stays clickable while a batch runs, unlike "New folder": leaving would stop
    // the batch and lose what it has read, so it asks first.
    if (batch?.phase === "running" && !window.confirm(LEAVE_RUNNING_BATCH_MESSAGE)) return;
    backToStart();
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
          selectedId={selectedId ?? defaultFileId(batch)}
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
        url={folder.url}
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
      <StartScreen
        initialUrl={folder.url}
        loading={folder.loading}
        error={folder.error}
        onSubmit={folder.list}
      />
    );
  }

  return (
    <div className="app">
      <Header readiness={readiness} onHome={goHome} />
      {screen}
    </div>
  );
}
