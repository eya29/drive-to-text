/** How sizes, durations and counts are written on the page. */

import { describe, expect, it } from "vitest";

import { formatBytes, formatCount, formatDuration } from "./format";

describe("formatBytes", () => {
  it.each([
    [0, "0 B"],
    [999, "999 B"],
    [1000, "1.0 KB"],
    [184_300, "184 KB"],
    [6_100_000, "6.1 MB"],
    [25_000_000, "25 MB"],
    [1_500_000_000, "1.5 GB"],
    [999_800, "1.0 MB"], // rounds to 1000 KB: shown in the next unit
    [9_960, "10 KB"], // rounds to 10.0: no decimal past 10
  ])("%i bytes → %s", (bytes, text) => {
    expect(formatBytes(bytes)).toBe(text);
  });
});

describe("formatDuration", () => {
  it.each([
    [0, "0:00"],
    [9_400, "0:09"],
    [61_000, "1:01"],
    [-5, "0:00"],
  ])("%i ms → %s", (milliseconds, text) => {
    expect(formatDuration(milliseconds)).toBe(text);
  });
});

describe("formatCount", () => {
  it.each([
    [1, "1 file"],
    [2, "2 files"],
    [1200, "1,200 files"],
  ])("%i → %s", (count, text) => {
    expect(formatCount(count, "file")).toBe(text);
  });
});
