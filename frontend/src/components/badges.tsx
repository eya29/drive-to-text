/** Small labels shared by the screens: a file's type, its status and how its text was read. */

import type { ExtractionMethod, FileStatus, MimeType } from "../api/types";
import { FILE_TYPES, METHOD_LABELS } from "../format";

export const STATUS_LABELS: Record<FileStatus, string> = {
  pending: "Pending",
  processing: "Processing",
  done: "Done",
  failed: "Failed",
};

export function FileTypeIcon({ mimeType }: { mimeType: MimeType }) {
  const type = FILE_TYPES[mimeType];
  return (
    <span className={type.isImage ? "file-icon file-icon--image" : "file-icon"} aria-hidden="true">
      {type.extension}
    </span>
  );
}

export function StatusPill({ status, label }: { status: FileStatus; label?: string }) {
  return (
    <span className={`pill pill--${status}`}>
      <span className="dot" />
      {label ?? STATUS_LABELS[status]}
    </span>
  );
}

export function MethodTag({ method }: { method: ExtractionMethod }) {
  return <span className={`tag tag--${method}`}>{METHOD_LABELS[method]}</span>;
}
