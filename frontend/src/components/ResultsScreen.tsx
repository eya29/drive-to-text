/** Each file's text, page by page, and the JSON export. Opens once the batch ends. */

import type { BatchExport, FileResult } from "../api/types";
import { downloadExport } from "../export";
import { METHOD_LABELS, formatCount, formatDuration } from "../format";
import {
  type BatchPhase,
  type BatchState,
  type StatusCounts,
  countStatuses,
  isFinal,
  orderedResults,
} from "../state/batch";
import { STATUS_LABELS } from "./badges";
import { DownloadIcon, ErrorIcon } from "./icons";
import { Reader } from "./Reader";
export const NO_EXPORT_HINT = "The JSON export is made once every file has been read.";

interface ResultsScreenProps {
  batch: BatchState;
  folderName: string;
  selectedId: string | null;
  elapsedMilliseconds: number;
  onSelect: (fileId: string) => void;
  onBackToProgress: () => void;
  onNewFolder: () => void;
}

export function ResultsScreen({
  batch,
  folderName,
  selectedId,
  elapsedMilliseconds,
  onSelect,
  onBackToProgress,
  onNewFolder,
}: ResultsScreenProps) {
  const results = orderedResults(batch);
  const counts = countStatuses(batch);
  const selected = results.find((result) => result.file_id === selectedId);
  const batchExport = batch.export;

  return (
    <main className="page page--wide">
      <section className="page-head">
        <Summary
          phase={batch.phase}
          results={results}
          counts={counts}
          elapsedMilliseconds={elapsedMilliseconds}
        />
        <div className="page-head__actions">
          {batch.phase === "running" ? (
            <button type="button" className="button" onClick={onBackToProgress}>
              Back to progress
            </button>
          ) : (
            <button type="button" className="button" onClick={onNewFolder}>
              New folder
            </button>
          )}
          <button
            type="button"
            className="button button--ink"
            disabled={batchExport === null}
            title={batchExport === null ? NO_EXPORT_HINT : undefined}
            onClick={() => {
              if (batchExport !== null) downloadExport(batchExport, folderName);
            }}
          >
            <DownloadIcon />
            Download JSON
          </button>
        </div>
      </section>

      {batch.phase === "failed" && batch.error !== null && (
        <div className="alert" role="alert">
          <ErrorIcon />
          <span>{batch.error}</span>
        </div>
      )}

      <div className="results">
        <div className="results__side">
          <nav aria-label="Files" className="card">
            <ul className="file-nav">
              {results.map((result) => (
                <li key={result.file_id}>
                  <button
                    type="button"
                    aria-current={result === selected}
                    onClick={() => {
                      onSelect(result.file_id);
                    }}
                  >
                    <span className={`file-nav__dot file-nav__dot--${result.status}`} />
                    <span className="file-nav__text">
                      <span className="file-nav__name">{result.name ?? result.file_id}</span>
                      <span
                        className={
                          result.status === "failed"
                            ? "file-nav__sub file-nav__sub--failed"
                            : "file-nav__sub"
                        }
                      >
                        {navDetail(result, batch.phase === "running")}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          {batchExport !== null && <ExportPreview batchExport={batchExport} />}
        </div>
        {selected !== undefined && (
          <Reader
            key={selected.file_id}
            result={selected}
            batchRunning={batch.phase === "running"}
          />
        )}
      </div>
      <span className="visually-hidden" aria-live="polite">
        {formatCount(counts.done, "file")} read, {counts.failed} failed
      </span>
    </main>
  );
}

interface SummaryProps {
  phase: BatchPhase;
  results: readonly FileResult[];
  counts: StatusCounts;
  elapsedMilliseconds: number;
}

function Summary({ phase, results, counts, elapsedMilliseconds }: SummaryProps) {
  const pages = results.reduce((sum, result) => sum + result.pages.length, 0);
  const duration = formatDuration(elapsedMilliseconds);
  const failedNote =
    counts.failed === 0
      ? ""
      : counts.failed === 1
        ? " One file could not be read."
        : ` ${String(counts.failed)} files could not be read.`;

  const eyebrow = {
    running: { text: `Reading · ${duration}`, className: "eyebrow" },
    complete: { text: `Batch complete · ${duration}`, className: "eyebrow eyebrow--done" },
    stopped: { text: `Batch stopped · ${duration}`, className: "eyebrow eyebrow--warning" },
    failed: { text: `Batch interrupted · ${duration}`, className: "eyebrow eyebrow--warning" },
  }[phase];

  const lead =
    phase === "complete"
      ? `Text from ${formatCount(pages, "page")} is ready to read and export.${failedNote}`
      : phase === "running"
        ? "The other files are still being read. Their text appears here as they finish."
        : `Some files were not read.${failedNote} ${NO_EXPORT_HINT}`;

  return (
    <div className="page-head__text">
      <span className={eyebrow.className}>{eyebrow.text}</span>
      <h1 className="title">
        {counts.done} of {formatCount(results.length, "file")} read
      </h1>
      <span className="lead">{lead}</span>
    </div>
  );
}

function navDetail(result: FileResult, batchRunning: boolean): string {
  if (result.status === "done" && result.method !== null)
    return `${METHOD_LABELS[result.method]} · ${formatCount(result.pages.length, "page")}`;
  if (!isFinal(result.status) && !batchRunning) return "Not read";
  return STATUS_LABELS[result.status];
}

function ExportPreview({ batchExport }: { batchExport: BatchExport }) {
  const preview = [
    "{",
    `  "total": ${String(batchExport.total)}, "done": ${String(batchExport.done)}, "failed": ${String(batchExport.failed)},`,
    `  "languages": ${JSON.stringify(batchExport.languages)},`,
    `  "files": [ ${formatCount(batchExport.files.length, "file")}, with their text ]`,
    "}",
  ].join("\n");
  return (
    <div className="export-preview">
      <span>The export, ready to download</span>
      <pre>{preview}</pre>
    </div>
  );
}
