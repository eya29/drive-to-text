/** The name of the downloaded export file. */

import { describe, expect, it } from "vitest";

import { exportFileName } from "./export";

const GENERATED_AT = "2026-12-07T10:30:00Z";

describe("exportFileName", () => {
  it.each([
    ["Client documents 2026", "drive-to-text-client-documents-2026-2026-12-07.json"],
    ["Factures   été / 2026", "drive-to-text-factures-ete-2026-2026-12-07.json"],
    ["مستندات", "drive-to-text-2026-12-07.json"], // nothing left to spell in ASCII
    ["--Notes--", "drive-to-text-notes-2026-12-07.json"],
  ])("names the export of %s as %s", (folder, name) => {
    expect(exportFileName(folder, GENERATED_AT)).toBe(name);
  });

  it("dates the export with the user's day, not the day in UTC", () => {
    // The tests run in Tunis time, UTC+1: 23:30 UTC is already the next day there.
    expect(exportFileName("Notes", "2026-12-07T23:30:00Z")).toBe(
      "drive-to-text-notes-2026-12-08.json",
    );
  });

  it("keeps a long folder name short, without a trailing dash", () => {
    const name = exportFileName(`${"a".repeat(59)} long folder name`, GENERATED_AT);

    expect(name).toBe(`drive-to-text-${"a".repeat(59)}-2026-12-07.json`);
  });
});
