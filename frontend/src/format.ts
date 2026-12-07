/** How values are written on the page: sizes, durations, file types and methods. */

import type { ExtractionMethod, MimeType, OcrLanguage } from "./api/types";

const BYTES_PER_KB = 1000;
const UNITS = ["KB", "MB", "GB"] as const;

/** Sizes as people read them: 184 KB, 6.1 MB. Decimal units, as Google Drive shows them. */
export function formatBytes(bytes: number): string {
  if (bytes < BYTES_PER_KB) return `${String(bytes)} B`;
  let value = bytes;
  let unit: (typeof UNITS)[number] = UNITS[0];
  for (const next of UNITS) {
    value /= BYTES_PER_KB;
    unit = next;
    if (value < BYTES_PER_KB) break;
  }
  // One decimal only while it says something: 6.1 MB, but 184 KB rather than 184.3 KB.
  const digits = value < 10 ? 1 : 0;
  return `${value.toFixed(digits)} ${unit}`;
}

/** Elapsed time as m:ss. */
export function formatDuration(milliseconds: number): string {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function formatCount(count: number, singular: string, plural = `${singular}s`): string {
  return `${count.toLocaleString("en")} ${count === 1 ? singular : plural}`;
}

export const FILE_TYPES: Record<MimeType, { label: string; extension: string; isImage: boolean }> =
  {
    "application/pdf": { label: "PDF", extension: "PDF", isImage: false },
    "image/png": { label: "PNG image", extension: "PNG", isImage: true },
    "image/jpeg": { label: "JPEG image", extension: "JPG", isImage: true },
  };

export const METHOD_LABELS: Record<ExtractionMethod, string> = {
  pdf_parser: "PDF parser",
  ocr: "OCR",
  "pdf_parser+ocr": "PDF parser + OCR",
};

/** Each language in its own script, as a reader of it would look for it. */
export const LANGUAGE_LABELS: Record<OcrLanguage, { name: string; lang: string }> = {
  ara: { name: "العربية", lang: "ar" },
  fra: { name: "Français", lang: "fr" },
  eng: { name: "English", lang: "en" },
};
