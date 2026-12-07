/** The event stream reader: the standard's parsing rules, chunk boundaries and long lines. */

import { describe, expect, it } from "vitest";

import { streamOf } from "../test/streams";
import { type ServerSentEvent, readServerSentEvents } from "./sse";

async function readAll(chunks: (string | Uint8Array)[]): Promise<ServerSentEvent[]> {
  const events: ServerSentEvent[] = [];
  for await (const event of readServerSentEvents(streamOf(chunks))) events.push(event);
  return events;
}

describe("readServerSentEvents", () => {
  it("reads each event's name and data", async () => {
    const events = await readAll(['event: file\ndata: {"a":1}\n\nevent: complete\ndata: {}\n\n']);

    expect(events).toEqual([
      { event: "file", data: '{"a":1}' },
      { event: "complete", data: "{}" },
    ]);
  });

  it("skips the server's keep-alive comments", async () => {
    const events = await readAll([": ping\n\nevent: file\ndata: 1\n\n: ping\n\n"]);

    expect(events).toEqual([{ event: "file", data: "1" }]);
  });

  it("joins several data lines with a line break", async () => {
    const events = await readAll(["data: first\ndata: second\n\n"]);

    expect(events).toEqual([{ event: "message", data: "first\nsecond" }]);
  });

  it.each([
    ["CRLF", "event: file\r\ndata: 1\r\n\r\n"],
    ["CR", "event: file\rdata: 1\r\r"],
  ])("accepts %s line endings", async (_name, stream) => {
    expect(await readAll([stream])).toEqual([{ event: "file", data: "1" }]);
  });

  it("reassembles an event split across chunks, even inside a CRLF", async () => {
    const events = await readAll(["eve", "nt: file\r", "\ndata: 1", "2\r\n", "\r\n"]);

    expect(events).toEqual([{ event: "file", data: "12" }]);
  });

  it("keeps a CRLF whole when an empty chunk comes between its two characters", async () => {
    const events = await readAll(["event: complete\r", "", "\ndata: {}\r\n\r\n"]);

    expect(events).toEqual([{ event: "complete", data: "{}" }]);
  });

  it("keeps a character whose bytes are split across chunks", async () => {
    const bytes = new TextEncoder().encode("data: نص\n\n");
    const split = bytes.indexOf(0xd9) + 1; // inside the first Arabic letter

    const events = await readAll([bytes.slice(0, split), bytes.slice(split)]);

    expect(events).toEqual([{ event: "message", data: "نص" }]);
  });

  it("reads a line of megabytes sent in many small chunks without slowing down", async () => {
    // The final export arrives so: every file's text on one line. Appended to one string
    // searched again on every chunk, these 8 MB in 1 KB chunks would take about half a
    // minute and time out.
    const text = "x".repeat(8_000_000);
    const stream = `event: complete\ndata: ${text}\n\n`;
    const chunks = Array.from({ length: Math.ceil(stream.length / 1024) }, (_, index) =>
      stream.slice(index * 1024, (index + 1) * 1024),
    );

    const events = await readAll(chunks);

    expect(events).toHaveLength(1);
    expect(events[0]?.data).toHaveLength(text.length);
  });

  it("drops an event the stream ends before finishing", async () => {
    expect(await readAll(["event: file\ndata: 1\n\nevent: complete\ndata: {"])).toHaveLength(1);
  });

  it("takes the value after one optional space, as the standard says", async () => {
    expect(await readAll(["data:no-space\n\ndata:  two-spaces\n\n"])).toEqual([
      { event: "message", data: "no-space" },
      { event: "message", data: " two-spaces" },
    ]);
  });
});
