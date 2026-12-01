import type { DemoAccount, Health, SessionState } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class RateLimitedError extends Error {
  constructor(public retryAfter: number) {
    super(`Too many messages. Try again in ${retryAfter}s.`);
  }
}

export async function getHealth(): Promise<Health> {
  const r = await fetch(`${API_URL}/api/health`);
  if (!r.ok) throw new Error(`health ${r.status}`);
  return r.json();
}

export async function createSession(): Promise<SessionState> {
  const r = await fetch(`${API_URL}/api/sessions`, { method: "POST" });
  if (!r.ok) throw new Error(`session ${r.status}`);
  return r.json();
}

export async function getSessionHistory(sid: string): Promise<{ state: SessionState; messages: any[]; traces: any[] } | null> {
  const r = await fetch(`${API_URL}/api/sessions/${sid}`);
  return r.ok ? r.json() : null;
}

export async function getDemoAccounts(): Promise<DemoAccount[]> {
  const r = await fetch(`${API_URL}/api/demo-accounts`);
  return r.ok ? r.json() : [];
}

export async function cancelTurn(turnId: string): Promise<void> {
  try {
    await fetch(`${API_URL}/api/turns/${turnId}/cancel`, { method: "POST", keepalive: true });
  } catch {
    /* best effort: aborting the stream also cancels server-side */
  }
}

/** POST + Server-Sent Events. EventSource only supports GET, so we parse the stream ourselves. */
export async function streamChat(
  body: Record<string, unknown>,
  signal: AbortSignal,
  onEvent: (event: string, data: any) => void,
): Promise<void> {
  const r = await fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });
  if (r.status === 429) {
    const j = await r.json().catch(() => ({}));
    throw new RateLimitedError(Math.ceil(j.retry_after ?? Number(r.headers.get("Retry-After") ?? 5)));
  }
  if (!r.ok || !r.body) throw new Error(`Server error ${r.status}`);
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith(":")) continue; // keep-alive comment
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data.push(line.slice(6));
      }
      if (data.length) onEvent(event, JSON.parse(data.join("\n")));
    }
  }
}

export function stripCitations(text: string): string {
  return text.replace(/\s*\[[a-z0-9-]+#\d+\]/g, "").replace(/\s{2,}/g, " ");
}
