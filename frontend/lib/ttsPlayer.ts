"use client";

/**
 * Shared read-aloud player for chat answers.
 *
 * One instance per page: starting a new answer stops the previous one, so two
 * voices never overlap. The audio itself comes from the existing
 * `POST /api/v1/tts` endpoint (capability + quota gated, cached by content);
 * this module only owns playback state.
 */

export type SpeakState = {
  /** Id of the message currently being read, if any. */
  speakingId: string | null;
  /** Id waiting on the TTS request. */
  loadingId: string | null;
};

type Listener = (state: SpeakState) => void;

let audio: HTMLAudioElement | null = null;
let objectUrl: string | null = null;
let state: SpeakState = { speakingId: null, loadingId: null };
const listeners = new Set<Listener>();

function publish(next: Partial<SpeakState>) {
  state = { ...state, ...next };
  for (const listener of listeners) listener(state);
}

function releaseUrl() {
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = null;
}

export function subscribeSpeakState(listener: Listener): () => void {
  listeners.add(listener);
  listener(state);
  return () => {
    listeners.delete(listener);
  };
}

export function getSpeakState(): SpeakState {
  return state;
}

export function stopSpeaking() {
  if (audio) {
    audio.pause();
    audio.currentTime = 0;
    audio = null;
  }
  releaseUrl();
  publish({ speakingId: null, loadingId: null });
}

/** Strip the markdown-ish scaffolding the tutor uses so speech stays natural. */
export function speakableText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_>#]+/g, " ")
    .replace(/\|/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Fetch and play the answer. Returns false when the request failed (the caller
 * shows the message error), true when playback started.
 */
export async function speakMessage({
  id,
  text,
  bookId,
  authFetch,
}: {
  id: string;
  text: string;
  bookId: number | null;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
}): Promise<boolean> {
  if (state.speakingId === id) {
    stopSpeaking();
    return true;
  }
  stopSpeaking();
  publish({ loadingId: id });
  try {
    const response = await authFetch("/api/v1/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: speakableText(text), book_id: bookId ?? null }),
    });
    if (!response.ok) {
      publish({ loadingId: null });
      return false;
    }
    const blob = await response.blob();
    releaseUrl();
    objectUrl = URL.createObjectURL(blob);
    audio = new Audio(objectUrl);
    audio.addEventListener("ended", () => {
      releaseUrl();
      audio = null;
      publish({ speakingId: null, loadingId: null });
    });
    audio.addEventListener("error", () => {
      releaseUrl();
      audio = null;
      publish({ speakingId: null, loadingId: null });
    });
    publish({ speakingId: id, loadingId: null });
    await audio.play().catch(() => {
      stopSpeaking();
    });
    return true;
  } catch {
    publish({ loadingId: null });
    return false;
  }
}
