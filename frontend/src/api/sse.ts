/**
 * Reads a text/event-stream response body, event by event.
 *
 * The browser's EventSource can only send GET requests, and a batch is started with a POST
 * body, so the stream is read from fetch instead. This follows the parsing rules of the
 * HTML standard's server-sent events section, for the fields the API sends.
 */

export interface ServerSentEvent {
  event: string;
  data: string;
}

/** The event name when a block has no `event:` field. */
const DEFAULT_EVENT = "message";
const LINE_BREAK = /\r\n|\r|\n/;

export async function* readServerSentEvents(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<ServerSentEvent> {
  const reader = body.getReader();
  // stream: true keeps a character split across two chunks whole (Arabic letters are 2 bytes).
  const decoder = new TextDecoder();
  const block = new EventBlock();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (!done) buffer += decoder.decode(value, { stream: true });
      for (;;) {
        const match = LINE_BREAK.exec(buffer);
        // A "\r" at the very end may be the first half of "\r\n": wait for the next chunk,
        // unless the stream has ended.
        const maybeHalf = match?.[0] === "\r" && match.index === buffer.length - 1 && !done;
        if (match === null || maybeHalf) break;
        const line = buffer.slice(0, match.index);
        buffer = buffer.slice(match.index + match[0].length);
        const event = block.addLine(line);
        if (event !== null) yield event;
      }
      if (done) return; // an unfinished last event is dropped, as the standard says
    }
  } finally {
    // Stops the download when the caller stops early, as after the last event it needs.
    reader.cancel().catch(() => undefined);
  }
}

/** The fields of the event being read, until the blank line that ends it. */
class EventBlock {
  private event = DEFAULT_EVENT;
  private dataLines: string[] = [];

  /** Adds one line. Returns the finished event when the line is the blank one that ends it. */
  addLine(line: string): ServerSentEvent | null {
    if (line === "") return this.dispatch();
    if (line.startsWith(":")) return null; // a comment: the server's keep-alive
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.event = value;
    else if (field === "data") this.dataLines.push(value);
    return null; // id and retry are not used: a lost batch is started again by the user
  }

  private dispatch(): ServerSentEvent | null {
    const event =
      this.dataLines.length === 0 ? null : { event: this.event, data: this.dataLines.join("\n") };
    this.event = DEFAULT_EVENT;
    this.dataLines = [];
    return event;
  }
}
