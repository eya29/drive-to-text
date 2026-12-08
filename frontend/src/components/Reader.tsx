/** One file's text, page by page, with its method, its warnings or why it failed. */

import type { FileResult } from "../api/types";
import { formatCount } from "../format";
import { MethodTag } from "./badges";
import { CopyButton } from "./CopyButton";
import { ErrorIcon, WarningIcon } from "./icons";

export function Reader({ result, batchRunning }: { result: FileResult; batchRunning: boolean }) {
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
