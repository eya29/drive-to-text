/**
 * What the API sends and receives. Mirrors the backend's schemas (backend/app/api/schemas.py
 * and the Drive and batch models), field for field.
 */

/** Tesseract's language pack names, in the order the API uses by default. */
export const OCR_LANGUAGES = ["ara", "fra", "eng"] as const;
export type OcrLanguage = (typeof OCR_LANGUAGES)[number];

export type MimeType = "application/pdf" | "image/png" | "image/jpeg";

export interface DriveFile {
  id: string;
  name: string;
  mime_type: MimeType;
  size_bytes: number;
  /** Needed to read files from links shared before 2021; null for most files. */
  resource_key: string | null;
}

export interface FolderListing {
  folder: { id: string; name: string };
  files: DriveFile[];
  /** Items in the folder that are not a PDF or an image: subfolders, Google Docs and so on. */
  skipped_count: number;
}

export type FileStatus = "pending" | "processing" | "done" | "failed";

export type ExtractionMethod = "pdf_parser" | "ocr" | "pdf_parser+ocr";

/** The file's type as read from its content, which may differ from its name. */
export type FileKind = "pdf" | "png" | "jpeg";

export interface PageResult {
  /** 1-based, as people count pages. */
  page: number;
  method: ExtractionMethod;
  text: string;
}

/** A file's state: sent on each status change, and kept as it ends in the export. */
export interface FileResult {
  file_id: string;
  status: FileStatus;
  name: string | null;
  kind: FileKind | null;
  method: ExtractionMethod | null;
  text: string | null;
  pages: PageResult[];
  warnings: string[];
  /** Set when failed, written for the user. */
  error: string | null;
}

/** The whole batch as it ended: the JSON export. */
export interface BatchExport {
  generated_at: string;
  languages: OcrLanguage[];
  total: number;
  done: number;
  failed: number;
  files: FileResult[];
}

export interface BatchRequest {
  files: { id: string; resource_key: string | null }[];
  languages: OcrLanguage[];
}

export interface Readiness {
  status: "ready" | "unavailable";
  detail: string | null;
}
