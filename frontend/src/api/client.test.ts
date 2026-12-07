/** The API client against a fake fetch: requests sent, answers read, every failure's message. */

import { describe, expect, it, vi } from "vitest";

import { eventStreamResponse, jsonResponse, sseEvent } from "../test/streams";
import {
  ApiError,
  CONNECTION_LOST_MESSAGE,
  NETWORK_ERROR_MESSAGE,
  createApiClient,
} from "./client";
import type { BatchExport, DriveFile, FileResult, FolderListing } from "./types";

const LISTING: FolderListing = {
  folder: { id: "1Folder", name: "Invoices" },
  files: [],
  skipped_count: 0,
};

const FILE: DriveFile = {
  id: "1File",
  name: "invoice.pdf",
  mime_type: "application/pdf",
  size_bytes: 2048,
  resource_key: "0-key",
};

const PENDING: FileResult = {
  file_id: "1File",
  status: "pending",
  name: null,
  kind: null,
  method: null,
  text: null,
  pages: [],
  warnings: [],
  error: null,
};

const EXPORT: BatchExport = {
  generated_at: "2026-12-07T10:30:00Z",
  languages: ["fra"],
  total: 1,
  done: 0,
  failed: 1,
  files: [{ ...PENDING, status: "failed", error: "Too large" }],
};

/** A client whose fetch answers with this response, or fails with this error. */
function clientAnswering(response: Response | Error | DOMException) {
  const fetchMock = vi.fn<typeof fetch>(() =>
    response instanceof Response ? Promise.resolve(response) : Promise.reject(response),
  );
  return { api: createApiClient(fetchMock), fetchMock };
}

describe("listFolder", () => {
  it("posts the link and returns the listing", async () => {
    const { api, fetchMock } = clientAnswering(jsonResponse(LISTING));

    await expect(api.listFolder("https://drive.google.com/drive/folders/1Folder")).resolves.toEqual(
      LISTING,
    );
    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe("/api/folders");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(
      JSON.stringify({ url: "https://drive.google.com/drive/folders/1Folder" }),
    );
  });

  it("passes the API's message for the user on", async () => {
    const { api } = clientAnswering(jsonResponse({ detail: "This folder isn't public." }, 404));

    await expect(api.listFolder("x")).rejects.toEqual(
      new ApiError("This folder isn't public.", 404),
    );
  });

  it("explains an error answer that is not the API's JSON", async () => {
    const { api } = clientAnswering(new Response("<html>Bad gateway</html>", { status: 502 }));

    await expect(api.listFolder("x")).rejects.toThrow("The server answered with an error (502)");
  });

  it("says the server could not be reached when the request fails", async () => {
    const { api } = clientAnswering(new TypeError("Failed to fetch"));

    await expect(api.listFolder("x")).rejects.toThrow(NETWORK_ERROR_MESSAGE);
  });

  it("lets a cancelled request end as cancelled, not as an error to show", async () => {
    const { api } = clientAnswering(new DOMException("aborted", "AbortError"));

    await expect(api.listFolder("x")).rejects.toHaveProperty("name", "AbortError");
  });
});

describe("checkReadiness", () => {
  it("reads a 503 as OCR being unavailable", async () => {
    const { api } = clientAnswering(
      jsonResponse({ status: "unavailable", detail: "Check the server log." }, 503),
    );

    await expect(api.checkReadiness()).resolves.toEqual({
      status: "unavailable",
      detail: "Check the server log.",
    });
  });
});

describe("runBatch", () => {
  it("sends the selection and streams each file's status, then returns the export", async () => {
    const { api, fetchMock } = clientAnswering(
      eventStreamResponse([sseEvent("file", PENDING), ": ping\n\n", sseEvent("complete", EXPORT)]),
    );
    const seen: FileResult[] = [];

    const result = await api.runBatch([FILE], ["fra"], (file) => seen.push(file));

    expect(result).toEqual(EXPORT);
    expect(seen).toEqual([PENDING]);
    const body = fetchMock.mock.calls[0]?.[1]?.body;
    expect(typeof body === "string" && JSON.parse(body)).toEqual({
      files: [{ id: "1File", resource_key: "0-key" }],
      languages: ["fra"],
    });
  });

  it("rejects with the API's message when the batch can't start", async () => {
    const { api } = clientAnswering(jsonResponse({ detail: "No file was selected." }, 400));

    await expect(api.runBatch([], ["fra"], vi.fn())).rejects.toEqual(
      new ApiError("No file was selected.", 400),
    );
  });

  it("says the connection was lost when the stream ends before the export", async () => {
    const { api } = clientAnswering(eventStreamResponse([sseEvent("file", PENDING)]));

    await expect(api.runBatch([FILE], ["fra"], vi.fn())).rejects.toThrow(CONNECTION_LOST_MESSAGE);
  });
});
