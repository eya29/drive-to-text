/** Each file's text, page by page, and the JSON export. Opens once the batch ends. */

import { useEffect, useState } from "react";

import type { BatchExport, FileResult } from "../api/types";
import { downloadExport } from "../export";
import { METHOD_LABELS, formatCount, formatDuration } from "../format";
import { type BatchState, countStatuses, isFinal, orderedResults } from "../state/batch";
import { MethodTag, STATUS_LABELS } from "./badges";
import { CheckIcon, CopyIcon, DownloadIcon, ErrorIcon, WarningIcon } from "./icons";

const COPY_FEEDBACK_MILLISECONDS = 2500;
export const COPY_REFUSED_MESSAGE = "Can't copy here: select the text instead";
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
  const selected = results.find((result) => result.file_id === selectedId) ?? results[0];
  const batchExport = batch.export;

  return (
    <main className="page page--wide">
      <section className="page-head">
        <Summary batch={batch} elapsedMilliseconds={elapsedMilliseconds} />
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

function Summary({
  batch,
  elapsedMilliseconds,
}: {
  batch: BatchState;
  elapsedMilliseconds: number;
}) {
  const results = orderedResults(batch);
  const counts = countStatuses(batch);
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
  }[batch.phase];

  const lead =
    batch.phase === "complete"
      ? `Text from ${formatCount(pages, "page")} is ready to read and export.${failedNote}`
      : batch.phase === "running"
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

function Reader({ result, batchRunning }: { result: FileResult; batchRunning: boolean }) {
  return (
    <article className="card reader" aria-label={`Text of ${result.name ?? result.file_id}`}>
      <div className="reader__head">
        <div>
          <h2 className="reader__title">{result.name ?? result.file_id}</h2>
          {result.status === "done" && (
            <div className="reader__meta">
              {result.method !== null && <MethodTag method={result.method} />}
              <span>{formatCount(result.pages.length, "page")}</span>
            </div>
          )}
        </div>
        {result.status === "done" && <CopyButton text={result.text ?? ""} />}
      </div>

      {(result.error !== null || result.warnings.length > 0) && (
        <div className="reader__notes">
          {result.error !== null && (
            <div className="alert" role="alert">
              <ErrorIcon />
              <span>{result.error}</span>
            </div>
          )}
          {result.warnings.map((warning, index) => (
            // Two pages can give the same warning: the text alone is not a unique key.
            <div key={`${String(index)}-${warning}`} className="note" role="note">
              <WarningIcon />
              <span>{warning}</span>
            </div>
          ))}
        </div>
      )}

      {result.status === "done" ? (
        <div className="reader__body">
          {result.pages.map((page) => (
            <section
              key={page.page}
              className="reader__page"
              aria-label={`Page ${String(page.page)}`}
            >
              <div className="reader__page-head">
                <span>PAGE {page.page}</span>
                <MethodTag method={page.method} />
              </div>
              {page.text === "" ? (
                <p className="reader__empty">No text on this page.</p>
              ) : (
                <p className="reader__text" dir="auto">
                  {page.text}
                </p>
              )}
            </section>
          ))}
        </div>
      ) : (
        result.status !== "failed" && (
          <p className="reader__waiting">
            {batchRunning ? "This file is still being read…" : "This file was not read."}
          </p>
        )
      )}
    </article>
  );
}

type CopyState = "idle" | "copied" | "refused";

const COPY_LABELS: Record<CopyState, string> = {
  idle: "Copy text",
  copied: "Copied",
  refused: COPY_REFUSED_MESSAGE,
};

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<CopyState>("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => {
      setState("idle");
    }, COPY_FEEDBACK_MILLISECONDS);
    return () => {
      clearTimeout(timer);
    };
  }, [state]);

  async function copy() {
    // Browsers offer the clipboard only on HTTPS and localhost: elsewhere it is undefined.
    const clipboard = navigator.clipboard as Clipboard | undefined;
    try {
      if (clipboard === undefined) throw new Error("No clipboard on this page");
      await clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("refused");
    }
  }

  return (
    <button
      type="button"
      className="button button--small"
      onClick={() => {
        void copy();
      }}
    >
      {state === "copied" ? <CheckIcon size={16} /> : <CopyIcon size={16} />}
      <span aria-live="polite">{COPY_LABELS[state]}</span>
    </button>
  );
}
