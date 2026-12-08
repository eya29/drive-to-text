/**
 * Calls the API. fetch is injected, so tests answer requests without a server.
 *
 * Every failure becomes an ApiError whose message can be shown to the user as it is: the API
 * already writes its error messages for them, and the failures it can't describe (no network,
 * a lost connection) get messages written here.
 */

import { readServerSentEvents } from "./sse";
import type {
  BatchExport,
  BatchRequest,
  DriveFile,
  FileResult,
  FolderListing,
  OcrLanguage,
  Readiness,
} from "./types";

export const NETWORK_ERROR_MESSAGE =
  "The server could not be reached. Check your connection, then try again.";
export const CONNECTION_LOST_MESSAGE =
  "The connection to the server was lost before the batch finished. Start the batch again.";
const BATCH_EVENT = { file: "file", complete: "complete" } as const;
const API_PATHS = {
  folders: "/api/folders",
  readiness: "/api/health/ready",
  batches: "/api/batches",
} as const;
const HTTP_SERVICE_UNAVAILABLE = 503;

export class ApiError extends Error {
  /** The HTTP status, or 0 when no answer came back. */
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface ApiClient {
  listFolder(url: string, signal?: AbortSignal): Promise<FolderListing>;
  checkReadiness(signal?: AbortSignal): Promise<Readiness>;
  /** Streams each file's status to onFile, and resolves with the export once all are final. */
  runBatch(
    files: DriveFile[],
    languages: OcrLanguage[],
    onFile: (result: FileResult) => void,
    signal?: AbortSignal,
  ): Promise<BatchExport>;
}

export function createApiClient(fetchImpl: typeof fetch = fetch.bind(globalThis)): ApiClient {
  async function send(path: string, init: RequestInit): Promise<Response> {
    try {
      return await fetchImpl(path, init);
    } catch (error) {
      if (isAbort(error)) throw error;
      throw new ApiError(NETWORK_ERROR_MESSAGE, 0);
    }
  }

  async function postJson(
    path: string,
    body: unknown,
    signal: AbortSignal | undefined,
    accept = "application/json",
  ) {
    return send(path, {
      method: "POST",
      headers: { "content-type": "application/json", accept },
      body: JSON.stringify(body),
      signal,
    });
  }

  return {
    async listFolder(url, signal) {
      const response = await postJson(API_PATHS.folders, { url }, signal);
      if (!response.ok) throw await errorFrom(response);
      return (await response.json()) as FolderListing;
    },

    async checkReadiness(signal) {
      const response = await send(API_PATHS.readiness, { signal });
      // 503 is an answer too: OCR is unavailable, and the body says so.
      if (!response.ok && response.status !== HTTP_SERVICE_UNAVAILABLE)
        throw await errorFrom(response);
      return (await response.json()) as Readiness;
    },

    async runBatch(files, languages, onFile, signal) {
      const request: BatchRequest = {
        files: files.map((file) => ({ id: file.id, resource_key: file.resource_key })),
        languages,
      };
      const response = await postJson(API_PATHS.batches, request, signal, "text/event-stream");
      if (!response.ok) throw await errorFrom(response);
      if (response.body === null) throw new ApiError(CONNECTION_LOST_MESSAGE, 0);
      try {
        for await (const event of readServerSentEvents(response.body)) {
          if (event.event === BATCH_EVENT.file) onFile(JSON.parse(event.data) as FileResult);
          else if (event.event === BATCH_EVENT.complete)
            return JSON.parse(event.data) as BatchExport;
        }
      } catch (error) {
        if (isAbort(error)) throw error;
        throw new ApiError(CONNECTION_LOST_MESSAGE, 0);
      }
      throw new ApiError(CONNECTION_LOST_MESSAGE, 0);
    },
  };
}

/** What to tell the user about a failed call: the API's own message, or the network one. */
export function userMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : NETWORK_ERROR_MESSAGE;
}

/** True for the error fetch and stream reads raise when their AbortSignal fires. */
export function isAbort(error: unknown): boolean {
  // Checked by name: the DOMException class differs between realms (a test's DOM and Node).
  return (
    typeof error === "object" && error !== null && "name" in error && error.name === "AbortError"
  );
}

async function errorFrom(response: Response): Promise<ApiError> {
  return new ApiError(await detailOf(response), response.status);
}

/** The API's own message, `{"detail": "..."}`, or a generic one if the body isn't that. */
async function detailOf(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (isDetail(body)) return body.detail;
  } catch {
    // Not JSON: a proxy's error page, for example. The generic message below says enough.
  }
  return `The server answered with an error (${String(response.status)}). Try again in a moment.`;
}

function isDetail(body: unknown): body is { detail: string } {
  return (
    typeof body === "object" && body !== null && "detail" in body && typeof body.detail === "string"
  );
}
