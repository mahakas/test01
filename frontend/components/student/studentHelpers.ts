import { sourceDetail } from "@/lib/sourceSummary";
import type { Source } from "@/lib/types";

export function errorMessage(payload: unknown, fallback: string) {
  if (payload && typeof payload === "object" && "detail" in payload && typeof payload.detail === "string") {
    return payload.detail;
  }
  return fallback;
}

/** Backend rejects audio uploads above 25 MB (app/api/tutor.py MAX_AUDIO_BYTES). */
export const MAX_RECORDING_SECONDS = 120;
/** Long recordings cut themselves off instead of failing the upload later. */
export const RECORDING_WARN_SECONDS = MAX_RECORDING_SECONDS - 15;

export function recordingClock(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function dedupeSources(sources: Source[] | undefined): Source[] {
  const seen = new Set<string>();
  const out: Source[] = [];
  for (const source of sources ?? []) {
    const key = `${source.book_id ?? "x"}|${source.pdf_page_index ?? "x"}|${source.chapter_number ?? "x"}|${source.book_title ?? ""}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(source);
  }
  return out;
}

export function uniqueSourceTexts(sources: Source[], lang: "fa" | "en") {
  return Array.from(new Set(sources.map((source) => sourceDetail(source, lang))));
}

export function makeChatTitle(text: string, lang: "fa" | "en") {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return lang === "en" ? "Tutor Conversation" : "گفت‌وگو با معلم";
  return clean.length > 44 ? `${clean.slice(0, 44)}…` : clean;
}
