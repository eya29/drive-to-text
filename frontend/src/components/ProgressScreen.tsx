/** Step 3: every file's status, live, while the batch runs. */

import type { DriveFile, FileResult, FileStatus } from "../api/types";
import { formatCount, formatDuration } from "../format";
import { type BatchState, countStatuses, orderedResults } from "../state/batch";
import { FileTypeIcon, MethodTag, StatusPill } from "./badges";

/** The order of the progress bar's segments and of its legend. */
const SEGMENTS: readonly FileStatus[] = ["done", "failed", "processing", "pending"];

const DETAILS: Record<"pending" | "processing", string> = {
  pending: "Waiting for a free slot",
  processing: "Downloading and reading…",
};

interface ProgressScreenProps {
  batch: BatchState;
  elapsedMilliseconds: number;
  onStop: () => void;
  onView: (fileId: string) => void;
}

export function ProgressScreen({
  batch,
  elapsedMilliseconds,
  onStop,
  onView,
}: ProgressScreenProps) {
  const results = orderedResults(batch);
  const counts = countStatuses(batch);
  const finished = counts.done + counts.failed;
  const total = results.length;

  return (
    <main className="page">
      <section className="page-head">
        <div className="page-head__text">
          <span className="eyebrow">Step 3 of 3 · Extraction</span>
          <h1 className="title">Reading {formatCount(total, "file")}…</h1>
          <span className="lead">
            Files are read a few at a time. Open a file’s text as soon as it is done.
          </span>
        </div>
        <button type="button" className="button" onClick={onStop}>
          Stop the batch
        </button>
      </section>

      <section className="card progress" aria-label="Progress">
        <div className="progress__count">
          <span className="progress__number">
            {finished}
            <span> / {total}</span>
          </span>
          <span className="lead">finished · {formatDuration(elapsedMilliseconds)} elapsed</span>
        </div>
        <div
          className="progress__bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={finished}
          aria-valuetext={`${String(finished)} of ${String(total)} files finished`}
        >
          {SEGMENTS.filter((status) => counts[status] > 0).map((status) => (
            <span
              key={status}
              className={`segment segment--${status}`}
              style={{ flexGrow: counts[status] }}
            >
              {status === "processing" && <span className="scan" />}
            </span>
          ))}
        </div>
        <ul className="legend">
          {SEGMENTS.map((status) => (
            <li key={status}>
              <span className={`legend__swatch segment--${status}`} />
              {counts[status]} {status}
            </li>
          ))}
        </ul>
      </section>

      <ul className="status-list" aria-label="Files">
        {results.map((result) => (
          <StatusRow
            key={result.file_id}
            file={batch.files[result.file_id]}
            result={result}
            onView={onView}
          />
        ))}
      </ul>
    </main>
  );
}

interface StatusRowProps {
  file: DriveFile | undefined;
  result: FileResult;
  onView: (fileId: string) => void;
}

function StatusRow({ file, result, onView }: StatusRowProps) {
  return (
    <li className={`status-row status-row--${result.status}`}>
      {file !== undefined && <FileTypeIcon mimeType={file.mime_type} />}
      <div className="status-row__text">
        <span className="status-row__name">{result.name ?? result.file_id}</span>
        <span className="status-row__detail">{detailOf(result)}</span>
      </div>
      {result.method !== null && <MethodTag method={result.method} />}
      <StatusPill status={result.status} />
      <span className="status-row__action">
        {result.status === "done" && (
          <button
            type="button"
            onClick={() => {
              onView(result.file_id);
            }}
          >
            View text<span className="visually-hidden"> of {result.name}</span>
          </button>
        )}
      </span>
      {result.status === "processing" && (
        <span className="status-row__scan" aria-hidden="true">
          <span className="scan" />
        </span>
      )}
    </li>
  );
}

function detailOf(result: FileResult): string {
  switch (result.status) {
    case "done":
      return `${formatCount(result.pages.length, "page")} · ${formatCount(
        result.text?.length ?? 0,
        "character",
      )}`;
    case "failed":
      return result.error ?? "This file could not be read.";
    case "pending":
    case "processing":
      return DETAILS[result.status];
  }
}
