/** Saves the batch's JSON export as a file on the user's computer. */

import type { BatchExport } from "./api/types";

const JSON_INDENT = 2;
const MAX_NAME_LENGTH = 60;

/** drive-to-text-client-documents-2026-2026-12-07.json: the folder and the batch's date. */
export function exportFileName(folderName: string, generatedAt: string): string {
  const slug = folderName
    .normalize("NFKD")
    .replace(/\p{M}/gu, "") // é → e once the accent is split off
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, MAX_NAME_LENGTH)
    .replace(/-+$/, "");
  const date = generatedAt.slice(0, "yyyy-mm-dd".length);
  return ["drive-to-text", slug, date].filter(Boolean).join("-") + ".json";
}

export function downloadExport(batchExport: BatchExport, folderName: string): void {
  const json = JSON.stringify(batchExport, null, JSON_INDENT);
  const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = exportFileName(folderName, batchExport.generated_at);
  link.click();
  // Freed on the next tick: some browsers start reading the file only after click() returns.
  setTimeout(() => {
    URL.revokeObjectURL(url);
  });
}
