/** How values are written on the page: sizes, durations, file types and methods. */

import type { ExtractionMethod, MimeType, OcrLanguage } from "./api/types";

const BYTES_PER_KB = 1000;
const UNITS = ["KB", "MB", "GB"] as const;

/**
 * Sizes as people read them: 184 KB, 6.1 MB. Decimal units, the ones the API's size limit and
 * its "file too large" message use, so a size reads the same on the page and in an error.
 */
export function formatBytes(bytes: number): string {
  if (bytes < BYTES_PER_KB) return `${String(bytes)} B`;
  let value = bytes / BYTES_PER_KB;
  let unitIndex = 0;
  // Compared once rounded: 999.8 KB would otherwise print as "1000 KB".
  while (Number(roundSize(value)) >= BYTES_PER_KB && unitIndex < UNITS.length - 1) {
    value /= BYTES_PER_KB;
    unitIndex += 1;
  }
  return `${roundSize(value)} ${UNITS[unitIndex] ?? UNITS[0]}`;
}

/** One decimal only while it says something: 6.1 MB, but 184 KB rather than 184.3 KB. */
function roundSize(value: number): string {
  const oneDecimal = value.toFixed(1);
  return Number(oneDecimal) < 10 ? oneDecimal : value.toFixed(0);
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
