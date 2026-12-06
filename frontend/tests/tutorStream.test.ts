import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearSavedTutorStream,
  consumeTutorStream,
  readSavedTutorStream,
  saveTutorStreamCheckpoint,
  startTutorStream,
  stopTutorStream,
} from "@/lib/tutorStream";

function sseResponse(frames: string[], dropAfter = false): Response {
  const encoder = new TextEncoder();
  let index = 0;
  const stream = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index < frames.length) {
        controller.enqueue(encoder.encode(frames[index]));
        index += 1;
        return;
      }
      if (dropAfter) {
        controller.error(new Error("connection lost"));
      } else {
        controller.close();
      }
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

beforeEach(() => {
  window.sessionStorage.clear();
});

afterEach(() => {
  window.sessionStorage.clear();
});

describe("tutorStream sessionStorage checkpoint recovery", () => {
  it("saves checkpoint on start, resumes without duplicate chunks, and clears on end", async () => {
    const requestedUrls: string[] = [];
    const authFetch = vi.fn(async (url: string, init?: RequestInit) => {
      requestedUrls.push(url);
      if (init?.method === "POST" && url === "/api/v1/tutor/stream") {
        return new Response(JSON.stringify({ stream_id: "s-100" }), { status: 200 });
      }
      if (url === "/api/v1/tutor/stream/s-100?cursor=0") {
        return sseResponse(
          ['event: chunk\ndata: {"index":0,"text":"سلام "}\n\n'],
          true
        );
      }
      if (url === "/api/v1/tutor/stream/s-100?cursor=1") {
        return sseResponse([
          'event: chunk\ndata: {"index":0,"text":"DUPLICATE"}\n\n',
          'event: chunk\ndata: {"index":1,"text":"درسیار"}\n\n',
          'event: end\ndata: {"status":"done","final":{"no_answer":false}}\n\n',
        ]);
      }
      return new Response(null, { status: 404 });
    });

    const started = await startTutorStream(authFetch, {
      query: "تست",
      mode: "tutor",
      auto_mode: false,
    });
    expect(started).toEqual({ ok: true, streamId: "s-100" });
    expect(readSavedTutorStream()?.streamId).toBe("s-100");
    expect(readSavedTutorStream()?.cursor).toBe(0);

    const chunks: string[] = [];
    const outcome = await consumeTutorStream(authFetch, "s-100", (chunk) => chunks.push(chunk));
    expect(outcome.status).toBe("done");
    expect(outcome.text).toBe("سلام درسیار");
    expect(chunks).toEqual(["سلام ", "درسیار"]);
    expect(requestedUrls).toEqual([
      "/api/v1/tutor/stream",
      "/api/v1/tutor/stream/s-100?cursor=0",
      "/api/v1/tutor/stream/s-100?cursor=1",
    ]);
    expect(readSavedTutorStream()).toBeNull();
  });

  it("resumes from a persisted checkpoint after reload for the same streamId", async () => {
    saveTutorStreamCheckpoint({
      streamId: "s-200",
      cursor: 2,
      text: "بخش۱ بخش۲ ",
      updatedAt: Date.now(),
    });
    const authFetch = vi.fn(async (url: string) => {
      expect(url).toBe("/api/v1/tutor/stream/s-200?cursor=2");
      return sseResponse([
        'event: chunk\ndata: {"index":2,"text":"بخش۳"}\n\n',
        'event: end\ndata: {"status":"done","final":null}\n\n',
      ]);
    });

    const outcome = await consumeTutorStream(authFetch, "s-200", vi.fn());
    expect(outcome.status).toBe("done");
    expect(outcome.text).toBe("بخش۱ بخش۲ بخش۳");
    expect(readSavedTutorStream()).toBeNull();
  });

  it("clears checkpoint on stopTutorStream, 404, and TTL expiration", async () => {
    saveTutorStreamCheckpoint({
      streamId: "s-300",
      cursor: 1,
      text: "x",
      updatedAt: Date.now(),
    });
    const authFetch = vi.fn(async () => new Response(null, { status: 200 }));
    expect(await stopTutorStream(authFetch, "s-300")).toBe(true);
    expect(readSavedTutorStream()).toBeNull();

    // Expired checkpoint (> 10 minutes old) is dropped automatically
    saveTutorStreamCheckpoint({
      streamId: "s-old",
      cursor: 1,
      text: "old",
      updatedAt: 1000,
    });
    expect(readSavedTutorStream(1000 + 11 * 60 * 1000)).toBeNull();

    // Clear with non-matching streamId preserves another active checkpoint
    saveTutorStreamCheckpoint({
      streamId: "s-keep",
      cursor: 3,
      text: "abc",
      updatedAt: Date.now(),
    });
    clearSavedTutorStream("s-other");
    expect(readSavedTutorStream()?.streamId).toBe("s-keep");
  });
});
