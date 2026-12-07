/** Builds response bodies for tests, sent in the chunks a test chooses. */

const encoder = new TextEncoder();

export function streamOf(chunks: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks)
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      controller.close();
    },
  });
}

/** One server-sent event as the API writes it. */
export function sseEvent(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

export function eventStreamResponse(chunks: string[]): Response {
  return new Response(streamOf(chunks), {
    headers: { "content-type": "text/event-stream" },
  });
}
