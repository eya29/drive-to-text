/** Step 2: choose the files to read and the OCR languages, then start the batch. */

import { type Dispatch, useEffect, useMemo, useReducer, useRef, useState } from "react";

import type { DriveFile, FolderListing, OcrLanguage } from "../api/types";
import { OCR_LANGUAGES } from "../api/types";
import { FILE_TYPES, LANGUAGE_LABELS, formatBytes, formatCount } from "../format";
import {
  FILE_FILTERS,
  type FileFilter,
  matchesFilter,
  type SelectionAction,
  selectAllState,
  selectionReducer,
} from "../state/selection";
import { FileTypeIcon } from "./badges";
import { ArrowIcon, ErrorIcon, LinkIcon } from "./icons";

const FILTER_LABELS: Record<FileFilter, string> = { all: "All", pdf: "PDF", image: "Images" };
export const NO_FILE_MESSAGE = "Select at least one file.";
export const NO_LANGUAGE_MESSAGE = "Select at least one OCR language.";

/** What the Extract button sent, so the API's answer can be matched to it. */
interface SentChoice {
  selected: ReadonlySet<string>;
  languages: readonly OcrLanguage[];
}

interface FilesScreenProps {
  url: string;
  listing: FolderListing;
  starting: boolean;
  /** Why the API refused the last batch sent from this screen. */
  error: string | null;
  onChangeFolder: () => void;
  onStart: (files: DriveFile[], languages: OcrLanguage[]) => void;
}

export function FilesScreen({
  url,
  listing,
  starting,
  error,
  onChangeFolder,
  onStart,
}: FilesScreenProps) {
  // Every file starts selected: reading the whole folder is the common case.
  const [selected, dispatch] = useReducer(
    selectionReducer,
    listing.files,
    (files): ReadonlySet<string> => new Set(files.map((file) => file.id)),
  );
  const [filter, setFilter] = useState<FileFilter>("all");
  const [languages, setLanguages] = useState<readonly OcrLanguage[]>(OCR_LANGUAGES);
  const [sentChoice, setSentChoice] = useState<SentChoice | null>(null);

  const shown = useMemo(
    () => listing.files.filter((file) => matchesFilter(file, filter)),
    [listing.files, filter],
  );
  const chosen = listing.files.filter((file) => selected.has(file.id));
  const totalBytes = chosen.reduce((sum, file) => sum + file.size_bytes, 0);
  // The filter only changes what is shown: files it hides stay selected and are read too,
  // so the summary says how many of those there are.
  const hiddenCount = chosen.filter((file) => !matchesFilter(file, filter)).length;
  const blocker =
    chosen.length === 0 ? NO_FILE_MESSAGE : languages.length === 0 ? NO_LANGUAGE_MESSAGE : null;
  // The refusal is about the choice that was sent: once the user changes it, for instance to
  // fix what the message asked, it no longer applies. Every change makes a new set or array.
  const unchanged = sentChoice?.selected === selected && sentChoice.languages === languages;
  const message = (unchanged ? error : null) ?? blocker;

  function toggleLanguage(language: OcrLanguage) {
    // Kept in the API's order whatever the order of the clicks: Arabic first reads best.
    setLanguages((current) =>
      OCR_LANGUAGES.filter((item) => (item === language) !== current.includes(item)),
    );
  }

  return (
    <>
      <main className="page">
        <div className="card folder-bar">
          <LinkIcon />
          <span className="folder-bar__url" title={url}>
            {url}
          </span>
          <button type="button" className="button button--small" onClick={onChangeFolder}>
            Change folder
          </button>
        </div>

        <section className="page-head">
          <div className="page-head__text">
            <span className="eyebrow">Step 2 of 3 · Files</span>
            <h1 className="title">{listing.folder.name}</h1>
            <span className="lead">
              {formatCount(listing.files.length, "file")} ready to read
              {listing.skipped_count > 0 &&
                ` · ${String(listing.skipped_count)} set aside (not a PDF or an image)`}
            </span>
          </div>
          {listing.files.length > 0 && (
            <div className="filters" role="group" aria-label="Show">
              {FILE_FILTERS.map((option) => (
                <button
                  key={option}
                  type="button"
                  className="chip"
                  aria-pressed={filter === option}
                  onClick={() => {
                    setFilter(option);
                  }}
                >
                  {FILTER_LABELS[option]} ·{" "}
                  {listing.files.filter((file) => matchesFilter(file, option)).length}
                </button>
              ))}
            </div>
          )}
        </section>

        {listing.files.length === 0 ? (
          <div className="card empty">
            <strong>No PDF or image in this folder</strong>
            Only PDFs, PNGs and JPEGs directly inside the folder can be read. Subfolders are not
            opened.
          </div>
        ) : (
          <FileTable files={shown} selected={selected} dispatch={dispatch} />
        )}
      </main>

      {listing.files.length > 0 && (
        <div className="selection-bar">
          <div className="selection-bar__inner">
            <div className="selection-bar__count" aria-live="polite">
              <strong>{formatCount(chosen.length, "file")} selected</strong>
              <span>
                {formatBytes(totalBytes)} in total
                {hiddenCount > 0 && ` · ${String(hiddenCount)} not shown by the filter`}
              </span>
            </div>
            <div className="selection-bar__end">
              <fieldset className="languages">
                <legend>OCR languages</legend>
                {OCR_LANGUAGES.map((language) => (
                  <button
                    key={language}
                    type="button"
                    className="language"
                    lang={LANGUAGE_LABELS[language].lang}
                    aria-pressed={languages.includes(language)}
                    onClick={() => {
                      toggleLanguage(language);
                    }}
                  >
                    {LANGUAGE_LABELS[language].name}
                  </button>
                ))}
              </fieldset>
              <button
                type="button"
                className="button button--amber"
                disabled={blocker !== null || starting}
                title={blocker ?? undefined}
                onClick={() => {
                  setSentChoice({ selected, languages });
                  onStart(chosen, [...languages]);
                }}
              >
                {starting ? "Starting…" : "Extract text"}
                <ArrowIcon />
              </button>
            </div>
            {message !== null && (
              <div className="alert" role="alert">
                <ErrorIcon />
                <span>{message}</span>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

interface FileTableProps {
  files: readonly DriveFile[];
  selected: ReadonlySet<string>;
  dispatch: Dispatch<SelectionAction>;
}

function FileTable({ files, selected, dispatch }: FileTableProps) {
  const allState = selectAllState(files, selected);
  const selectAll = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // "Some selected" has no HTML attribute: it is set on the element.
    if (selectAll.current !== null) selectAll.current.indeterminate = allState === "some";
  }, [allState]);

  return (
    <div className="card table-box">
      <table className="files-table">
        <thead>
          <tr>
            <th scope="col">
              <input
                ref={selectAll}
                type="checkbox"
                aria-label="Select all files shown"
                checked={allState === "all"}
                onChange={() => {
                  dispatch({
                    type: "set",
                    ids: files.map((file) => file.id),
                    selected: allState !== "all",
                  });
                }}
              />
            </th>
            <th scope="col">Name</th>
            <th scope="col">Type</th>
            <th scope="col">Size</th>
          </tr>
        </thead>
        <tbody>
          {files.map((file) => (
            <tr
              key={file.id}
              onClick={(event) => {
                // The checkbox handles its own clicks; the rest of the row toggles it too.
                if (!(event.target instanceof HTMLInputElement))
                  dispatch({ type: "toggle", id: file.id });
              }}
            >
              <td>
                <input
                  type="checkbox"
                  aria-label={`Select ${file.name}`}
                  checked={selected.has(file.id)}
                  onChange={() => {
                    dispatch({ type: "toggle", id: file.id });
                  }}
                />
              </td>
              <td>
                <span className="file-name">
                  <FileTypeIcon mimeType={file.mime_type} />
                  {file.name}
                </span>
              </td>
              <td className="cell-muted">{FILE_TYPES[file.mime_type].label}</td>
              <td className="cell-mono">{formatBytes(file.size_bytes)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
