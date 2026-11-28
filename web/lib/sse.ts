// Server-sent events over fetch. EventSource cannot POST or send an Authorization header, so the live workflow
// stream (POST /api/v2/cases?stream=true) is read from the response body and parsed here.
export interface SseEvent {
  id?: string;
  event: string;
  data: unknown;
}

/** Incremental parser: feed text chunks as they arrive; complete events are returned, partial ones kept. */
export class SseParser {
  private buf = "";

  push(chunk: string): SseEvent[] {
    this.buf += chunk.replace(/\r\n/g, "\n");
    const out: SseEvent[] = [];
    let idx: number;
    while ((idx = this.buf.indexOf("\n\n")) >= 0) {
      const block = this.buf.slice(0, idx);
      this.buf = this.buf.slice(idx + 2);
      const ev = parseBlock(block);
      if (ev) out.push(ev);
    }
    return out;
  }
}

export function parseBlock(block: string): SseEvent | null {
  let id: string | undefined;
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue; // comment (heartbeat)
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "id") id = value;
    else if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (!data.length) return null;
  const raw = data.join("\n");
  let parsed: unknown = raw;
  try {
    parsed = JSON.parse(raw);
  } catch {
    /* plain text data stays a string */
  }
  return { id, event, data: parsed };
}

/** POST a JSON body and yield the server-sent events of the response as they arrive. */
export async function* postEventStream(url: string, body: unknown, headers: Record<string, string>,
                                       signal?: AbortSignal): AsyncGenerator<SseEvent> {
  const res = await fetch(url, {
    method: "POST", body: JSON.stringify(body), signal,
    headers: { "content-type": "application/json", accept: "text/event-stream", ...headers },
  });
  if (!res.ok || !res.body) {
    let msg = `${res.status} ${res.statusText}`;
    try { msg = (await res.json()).error ?? msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (const ev of parser.push(decoder.decode(value, { stream: true }))) yield ev;
  }
}
