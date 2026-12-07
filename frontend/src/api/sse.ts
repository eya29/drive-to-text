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

export async function* readServerSentEvents(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<ServerSentEvent> {
  const reader = body.getReader();
  // stream: true keeps a character split across two chunks whole (Arabic letters are 2 bytes).
  const decoder = new TextDecoder();
  const lines = new LineSplitter();
  const block = new EventBlock();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      // An unfinished last line, or event, is dropped, as the standard says.
      if (done) return;
      for (const line of lines.push(decoder.decode(value, { stream: true }))) {
        const event = block.addLine(line);
        if (event !== null) yield event;
      }
    }
  } finally {
    // Stops the download when the caller stops early, as after the last event it needs.
    reader.cancel().catch(() => undefined);
  }
}

/**
 * Cuts text that arrives in chunks into lines ending in CRLF, LF or CR.
 *
 * The final event holds every file's text on one line, megabytes long, sent in many chunks.
 * Each chunk is searched alone, and the unfinished line is kept as a list of pieces joined
 * once it ends: appending to one string and searching it again would copy it whole on every
 * chunk, which takes seconds on a large batch.
 */
class LineSplitter {
  private readonly lineBreak = /\r\n|\r|\n/g;
  private pieces: string[] = [];
  /** The last chunk ended with "\r": a "\n" starting the next one belongs to that break. */
  private afterCarriageReturn = false;

  push(text: string): string[] {
    // An empty chunk says nothing about the line break: the "\n" of a CRLF may still come.
    if (text === "") return [];
    const lines: string[] = [];
    let start = this.afterCarriageReturn && text.startsWith("\n") ? 1 : 0;
    this.afterCarriageReturn = false;
    this.lineBreak.lastIndex = start;
    for (let match = this.lineBreak.exec(text); match !== null; match = this.lineBreak.exec(text)) {
      this.pieces.push(text.slice(start, match.index));
      lines.push(this.pieces.join(""));
      this.pieces = [];
      start = match.index + match[0].length;
      if (match[0] === "\r" && start === text.length) this.afterCarriageReturn = true;
    }
    if (start < text.length) this.pieces.push(text.slice(start));
    return lines;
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
