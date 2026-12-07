/** Files, listings and results for tests, built in code. */

import type { BatchExport, DriveFile, FileResult, FolderListing, MimeType } from "../api/types";

export function driveFile(
  id: string,
  mimeType: MimeType = "application/pdf",
  size = 1000,
): DriveFile {
  const extension = { "application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg" }[mimeType];
  return {
    id,
    name: `${id}.${extension}`,
    mime_type: mimeType,
    size_bytes: size,
    resource_key: null,
  };
}

export function listing(files: DriveFile[], skipped = 0): FolderListing {
  return { folder: { id: "1Folder", name: "Client documents" }, files, skipped_count: skipped };
}

export function update(fileId: string, status: FileResult["status"]): FileResult {
  return {
    file_id: fileId,
    status,
    name: null,
    kind: null,
    method: null,
    text: null,
    pages: [],
    warnings: [],
    error: null,
  };
}

export function done(fileId: string, text: string): FileResult {
  return {
    ...update(fileId, "done"),
    name: `${fileId}.pdf`,
    kind: "pdf",
    method: "pdf_parser",
    text,
    pages: [{ page: 1, method: "pdf_parser", text }],
  };
}

export function failed(fileId: string, error: string): FileResult {
  return { ...update(fileId, "failed"), name: `${fileId}.pdf`, error };
}

export function batchExport(files: FileResult[]): BatchExport {
  return {
    generated_at: "2026-12-07T10:30:00Z",
    languages: ["ara", "fra", "eng"],
    total: files.length,
    done: files.filter((file) => file.status === "done").length,
    failed: files.filter((file) => file.status === "failed").length,
    files,
  };
}
