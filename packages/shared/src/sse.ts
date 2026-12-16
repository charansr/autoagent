// Minimal SSE reader for fetch() bodies. EventSource only supports GET, our chat is POST (CLAUDE.md rule 10).

export interface SseMessage {
  event: string;
  data: unknown;
}

function parseMessage(raw: string): SseMessage | null {
  let event = "message";
  const data: string[] = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    // lines starting with ":" are heartbeats/comments: ignored
  }
  if (!data.length) return null;
  try {
    return { event, data: JSON.parse(data.join("\n")) };
  } catch {
    return null; // malformed event: skip it rather than kill the stream
  }
}

export async function* parseSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let sep: number;
      // A message ends at a blank line; chunks can split anywhere, so only consume complete ones.
      while ((sep = buffer.indexOf("\n\n")) !== -1) {
        const m = parseMessage(buffer.slice(0, sep));
        buffer = buffer.slice(sep + 2);
        if (m) yield m;
      }
    }
    const last = parseMessage(buffer); // stream ended without a trailing blank line
    if (last) yield last;
  } finally {
    reader.releaseLock();
  }
}
