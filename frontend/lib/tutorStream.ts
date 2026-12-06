/**
 * Phase 4: recoverable tutor streaming client.
 *
 * - `startTutorStream` POSTs the question and receives a `stream_id`.
 * - `consumeTutorStream` reads `chunk` / `end` SSE events with `fetch` (so the
 *   auth headers are sent, which `EventSource` cannot do). If the connection
 *   drops, it reconnects with `cursor` = chunks already received, so no text
 *   is duplicated or lost.
 * - `stopTutorStream` asks the server to cancel; the stream then ends with
 *   status `stopped`, and nothing from that turn is persisted.
 */

import type { AnswerVerificationSummary, Source, TutorMode } from "@/lib/types";

export type AuthFetch = (input: string, init?: RequestInit) => Promise<Response>;

export type TutorStreamRequest = {
  query: string;
  grade_number?: number | null;
  major_code?: string | null;
  branch_code?: string | null;
  book_id?: number | null;
  mode: TutorMode;
  auto_mode: boolean;
  top_k?: number;
  chat_session_id?: string | null;
  regenerate_of?: string | null;
};

export type TutorStreamFinal = {
  sources?: Source[];
  mode?: TutorMode;
  router?: { mode: TutorMode; confidence: number; reason: string; source: "llm" | "heuristic" };
  retrieved_count?: number;
  scope_count?: number;
  expanded_count?: number;
  memory_used?: boolean;
  /** Phase 09: honest no-source / refused-delivery answers are flagged. */
  no_answer?: boolean;
  no_answer_reason?: string;
  /** ai_audit_logs id for this answer (used by answer feedback). */
  audit_id?: string | null;
  /** Phase 8: 5-layer answer verification summary badge payload. */
  verification?: AnswerVerificationSummary | null;
  blocks?: unknown[];
  usage?: {
    total_tokens: number;
    tokens_remaining: number;
  };
};

export type TutorStreamOutcome = {
  status: "done" | "stopped" | "error";
  text: string;
  final: TutorStreamFinal | null;
};

export type StartResult =
  | { ok: true; streamId: string }
  | { ok: false; status: number; detail: string };

const MAX_RECONNECTS = 3;
const STREAM_CHECKPOINT_KEY = "darsyar_active_tutor_stream_v1";
const STREAM_CHECKPOINT_TTL_MS = 10 * 60 * 1000;

export type SavedTutorStreamCheckpoint = {
  streamId: string;
  cursor: number;
  text: string;
  updatedAt: number;
};

function getSessionStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function saveTutorStreamCheckpoint(checkpoint: SavedTutorStreamCheckpoint): void {
  const storage = getSessionStorage();
  if (!storage) return;
  try {
    storage.setItem(STREAM_CHECKPOINT_KEY, JSON.stringify(checkpoint));
  } catch {
    // Quota or private-browsing error — streaming continues in memory.
  }
}

export function readSavedTutorStream(nowMs: number = Date.now()): SavedTutorStreamCheckpoint | null {
  const storage = getSessionStorage();
  if (!storage) return null;
  try {
    const raw = storage.getItem(STREAM_CHECKPOINT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SavedTutorStreamCheckpoint>;
    if (
      typeof parsed.streamId !== "string" ||
      !parsed.streamId ||
      typeof parsed.cursor !== "number" ||
      parsed.cursor < 0 ||
      typeof parsed.text !== "string" ||
      typeof parsed.updatedAt !== "number"
    ) {
      storage.removeItem(STREAM_CHECKPOINT_KEY);
      return null;
    }
    if (nowMs - parsed.updatedAt > STREAM_CHECKPOINT_TTL_MS) {
      storage.removeItem(STREAM_CHECKPOINT_KEY);
      return null;
    }
    return {
      streamId: parsed.streamId,
      cursor: Math.floor(parsed.cursor),
      text: parsed.text,
      updatedAt: parsed.updatedAt,
    };
  } catch {
    return null;
  }
}

export function clearSavedTutorStream(streamId?: string): void {
  const storage = getSessionStorage();
  if (!storage) return;
  try {
    if (streamId) {
      const existing = readSavedTutorStream();
      if (existing && existing.streamId !== streamId) return;
    }
    storage.removeItem(STREAM_CHECKPOINT_KEY);
  } catch {
    // ignore storage errors
  }
}

function detailOf(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}

export async function startTutorStream(
  authFetch: AuthFetch,
  body: TutorStreamRequest
): Promise<StartResult> {
  const response = await authFetch("/api/v1/tutor/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = (await response.json().catch(() => ({}))) as unknown;
  if (!response.ok) {
    return { ok: false, status: response.status, detail: detailOf(payload, "") };
  }
  const streamId = (payload as { stream_id?: unknown }).stream_id;
  if (typeof streamId !== "string") {
    return { ok: false, status: response.status, detail: "" };
  }
  saveTutorStreamCheckpoint({ streamId, cursor: 0, text: "", updatedAt: Date.now() });
  return { ok: true, streamId };
}

export async function stopTutorStream(authFetch: AuthFetch, streamId: string): Promise<boolean> {
  const response = await authFetch(`/api/v1/tutor/stream/${streamId}/stop`, { method: "POST" });
  clearSavedTutorStream(streamId);
  return response.ok;
}

type ParsedEvent = { event: string; data: string };

/** Split complete SSE events from a buffer; returns the events and the unparsed rest. */
export function parseSseBuffer(buffer: string): { events: ParsedEvent[]; rest: string } {
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  const events: ParsedEvent[] = [];
  for (const block of parts) {
    let event = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) event = line.slice(7).trim();
      else if (line.startsWith("data: ")) dataLines.push(line.slice(6));
    }
    if (dataLines.length) events.push({ event, data: dataLines.join("\n") });
  }
  return { events, rest };
}

export type ConsumeTutorStreamOptions = {
  initialCursor?: number;
  initialText?: string;
};

export async function consumeTutorStream(
  authFetch: AuthFetch,
  streamId: string,
  onChunk: (text: string) => void,
  options?: ConsumeTutorStreamOptions
): Promise<TutorStreamOutcome> {
  const saved = readSavedTutorStream();
  const resumeFromSaved = saved && saved.streamId === streamId && options === undefined;
  let received = Math.max(
    0,
    Math.floor(options?.initialCursor ?? (resumeFromSaved ? saved.cursor : 0))
  );
  let text = options?.initialText ?? (resumeFromSaved ? saved.text : "");
  let attempts = 0;

  while (attempts <= MAX_RECONNECTS) {
    attempts += 1;
    let response: Response;
    try {
      response = await authFetch(`/api/v1/tutor/stream/${streamId}?cursor=${received}`, {
        method: "GET",
        headers: { Accept: "text/event-stream" },
      });
    } catch {
      continue; // network hiccup: reconnect with the same cursor
    }
    if (!response.ok || !response.body) {
      if (response.status === 404) {
        clearSavedTutorStream(streamId);
        return { status: "error", text, final: null };
      }
      continue;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let ended: TutorStreamOutcome | null = null;
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parsed = parseSseBuffer(buffer);
        buffer = parsed.rest;
        for (const item of parsed.events) {
          if (item.event === "chunk") {
            const data = JSON.parse(item.data) as { index: number; text: string };
            if (data.index !== received) continue; // duplicate after resume
            received += 1;
            text += data.text;
            saveTutorStreamCheckpoint({
              streamId,
              cursor: received,
              text,
              updatedAt: Date.now(),
            });
            onChunk(data.text);
          } else if (item.event === "end") {
            const data = JSON.parse(item.data) as {
              status: "done" | "stopped" | "error";
              final?: TutorStreamFinal | null;
            };
            ended = { status: data.status, text, final: data.final ?? null };
          } else if (item.event === "error") {
            ended = { status: "error", text, final: null };
          }
        }
      }
    } catch {
      // Connection dropped mid-stream: fall through and resume from `received`.
    }
    if (ended) {
      clearSavedTutorStream(streamId);
      return ended;
    }
  }
  saveTutorStreamCheckpoint({ streamId, cursor: received, text, updatedAt: Date.now() });
  return { status: "error", text, final: null };
}
