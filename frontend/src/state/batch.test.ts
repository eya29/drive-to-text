/** The batch reducer: each file's latest result in selection order, and how a batch ends. */

import { describe, expect, it } from "vitest";

import { batchExport, done, driveFile, failed, update } from "../test/fixtures";
import { batchReducer, countStatuses, defaultFileId, orderedResults, startBatch } from "./batch";

const FILES = [driveFile("a"), driveFile("b"), driveFile("c")];

describe("startBatch", () => {
  it("lists every file as pending, under its listing name, in selection order", () => {
    const state = startBatch(FILES);

    expect(state.phase).toBe("running");
    expect(orderedResults(state).map((result) => [result.name, result.status])).toEqual([
      ["a.pdf", "pending"],
      ["b.pdf", "pending"],
      ["c.pdf", "pending"],
    ]);
  });
});

describe("batchReducer", () => {
  it("replaces a file's result and keeps its place", () => {
    const state = batchReducer(startBatch(FILES), { type: "file", result: done("b", "Hello") });

    expect(orderedResults(state).map((result) => result.status)).toEqual([
      "pending",
      "done",
      "pending",
    ]);
  });

  it("keeps the listing's name while updates carry none", () => {
    const state = batchReducer(startBatch(FILES), {
      type: "file",
      result: update("a", "processing"),
    });

    expect(state.results.a?.name).toBe("a.pdf");
  });

  it("ignores a result for a file that is not in the batch", () => {
    const state = startBatch(FILES);

    expect(batchReducer(state, { type: "file", result: done("z", "?") })).toBe(state);
  });

  it("takes every file's final result from the export", () => {
    const results = [done("a", "A"), failed("b", "Too large"), done("c", "C")];

    const state = batchReducer(startBatch(FILES), {
      type: "complete",
      export: batchExport(results),
    });

    expect(state.phase).toBe("complete");
    expect(state.export?.done).toBe(2);
    expect(countStatuses(state)).toEqual({ pending: 0, processing: 0, done: 2, failed: 1 });
  });

  it.each([
    [{ type: "stopped" } as const, "stopped"],
    [{ type: "failed", error: "Connection lost" } as const, "failed"],
  ])("ends a running batch: %o", (action, phase) => {
    expect(batchReducer(startBatch(FILES), action).phase).toBe(phase);
  });

  it("does not turn a complete batch into a stopped one", () => {
    const complete = batchReducer(startBatch(FILES), {
      type: "complete",
      export: batchExport([done("a", "A")]),
    });

    expect(batchReducer(complete, { type: "stopped" }).phase).toBe("complete");
  });
});

describe("countStatuses", () => {
  it("counts the files in each status", () => {
    let state = startBatch(FILES);
    state = batchReducer(state, { type: "file", result: update("a", "processing") });
    state = batchReducer(state, { type: "file", result: failed("b", "No") });

    expect(countStatuses(state)).toEqual({ pending: 1, processing: 1, done: 0, failed: 1 });
  });
});

describe("defaultFileId", () => {
  it("opens on the first file read, even if an earlier one failed", () => {
    let state = startBatch(FILES);
    state = batchReducer(state, { type: "file", result: failed("a", "No") });
    state = batchReducer(state, { type: "file", result: done("c", "Text") });

    expect(defaultFileId(state)).toBe("c");
  });

  it("opens on the first file selected while none is read", () => {
    expect(defaultFileId(startBatch(FILES))).toBe("a");
  });

  it("opens on nothing when the batch has no file", () => {
    expect(defaultFileId(startBatch([]))).toBeNull();
  });
});
