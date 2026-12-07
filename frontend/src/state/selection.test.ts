/** The file selection reducer, the Select all box's state and the type filters. */

import { describe, expect, it } from "vitest";

import { driveFile } from "../test/fixtures";
import { matchesFilter, selectAllState, selectionReducer } from "./selection";

describe("selectionReducer", () => {
  it("toggles one file on and off", () => {
    const once = selectionReducer(new Set(), { type: "toggle", id: "a" });
    const twice = selectionReducer(once, { type: "toggle", id: "a" });

    expect([...once]).toEqual(["a"]);
    expect([...twice]).toEqual([]);
  });

  it("selects several files without touching the others", () => {
    const next = selectionReducer(new Set(["c"]), { type: "set", ids: ["a", "b"], selected: true });

    expect([...next].sort()).toEqual(["a", "b", "c"]);
  });

  it("clears several files without touching the others", () => {
    const next = selectionReducer(new Set(["a", "b", "c"]), {
      type: "set",
      ids: ["a", "b"],
      selected: false,
    });

    expect([...next]).toEqual(["c"]);
  });

  it("returns a new set, so React sees the change", () => {
    const selected = new Set(["a"]);

    expect(selectionReducer(selected, { type: "toggle", id: "b" })).not.toBe(selected);
  });
});

describe("selectAllState", () => {
  const files = [driveFile("a"), driveFile("b")];

  it.each([
    [[], "none"],
    [["a"], "some"],
    [["a", "b"], "all"],
    [["a", "b", "elsewhere"], "all"],
  ] as const)("is %s → %s", (selected, state) => {
    expect(selectAllState(files, new Set(selected))).toBe(state);
  });
});

describe("matchesFilter", () => {
  it.each([
    ["application/pdf", "pdf", true],
    ["application/pdf", "image", false],
    ["image/png", "image", true],
    ["image/jpeg", "image", true],
    ["image/jpeg", "pdf", false],
    ["image/png", "all", true],
  ] as const)("%s under %s: %s", (mimeType, filter, expected) => {
    expect(matchesFilter(driveFile("a", mimeType), filter)).toBe(expected);
  });
});
