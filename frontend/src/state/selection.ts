/** Which files of a folder listing are selected, and the filters shown above them. */

import type { DriveFile } from "../api/types";

export type SelectionAction =
  | { type: "toggle"; id: string }
  /** Select or clear several files at once: "Select all" acts on the files shown. */
  | { type: "set"; ids: readonly string[]; selected: boolean };

export function selectionReducer(
  selected: ReadonlySet<string>,
  action: SelectionAction,
): ReadonlySet<string> {
  const next = new Set(selected);
  switch (action.type) {
    case "toggle":
      if (next.has(action.id)) next.delete(action.id);
      else next.add(action.id);
      return next;
    case "set":
      for (const id of action.ids) {
        if (action.selected) next.add(id);
        else next.delete(id);
      }
      return next;
  }
}

/** The state of a "Select all" checkbox over these files. */
export type SelectAllState = "all" | "some" | "none";

export function selectAllState(
  files: readonly DriveFile[],
  selected: ReadonlySet<string>,
): SelectAllState {
  const count = files.filter((file) => selected.has(file.id)).length;
  if (count === 0) return "none";
  return count === files.length ? "all" : "some";
}

export const FILE_FILTERS = ["all", "pdf", "image"] as const;
export type FileFilter = (typeof FILE_FILTERS)[number];

export function matchesFilter(file: DriveFile, filter: FileFilter): boolean {
  switch (filter) {
    case "all":
      return true;
    case "pdf":
      return file.mime_type === "application/pdf";
    case "image":
      return file.mime_type !== "application/pdf";
  }
}
