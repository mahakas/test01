import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import RecordingWaveform from "@/components/RecordingWaveform";

/**
 * The recorder UI has to look the same in dark mode as in light mode, so these
 * checks guard the two things that regressed before: hard-coded light colors on
 * the recording surfaces, and the live meter depending on Web Audio being there.
 */

const BARS = 44;

function stubAudioContext(fftSize = 1024) {
  const analyser = {
    fftSize,
    smoothingTimeConstant: 0,
    connect: vi.fn(),
    getByteTimeDomainData: (buffer: Uint8Array) => {
      for (let index = 0; index < buffer.length; index += 1) {
        buffer[index] = index % 2 === 0 ? 200 : 60;
      }
    },
  };
  const source = { connect: vi.fn(), disconnect: vi.fn() };
  class FakeAudioContext {
    state = "running";
    createMediaStreamSource = vi.fn(() => source);
    createAnalyser = vi.fn(() => analyser);
    resume = vi.fn(async () => undefined);
    close = vi.fn(async () => undefined);
  }
  vi.stubGlobal("AudioContext", FakeAudioContext);
  return { analyser, source, FakeAudioContext };
}

beforeEach(() => {
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn(() => 1)
  );
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("RecordingWaveform", () => {
  it("renders the idle bar row before any stream arrives", () => {
    render(<RecordingWaveform stream={null} label="سطح صدای میکروفون" />);
    expect(screen.getByRole("img", { name: "سطح صدای میکروفون" })).toBeTruthy();
    expect(document.querySelectorAll(".recording-wave-bar")).toHaveLength(BARS);
  });

  it("does not crash when Web Audio is unavailable and keeps the resting bars", () => {
    render(<RecordingWaveform stream={{} as MediaStream} label="recording" />);
    expect(document.querySelectorAll(".recording-wave-bar")).toHaveLength(BARS);
  });

  it("moves the bars from a real microphone stream", async () => {
    const { analyser, FakeAudioContext } = stubAudioContext();
    const stream = {} as MediaStream;
    render(<RecordingWaveform stream={stream} label="recording" />);

    await act(async () => {
      await Promise.resolve();
    });

    expect(FakeAudioContext).toBeDefined();
    expect(analyser.getByteTimeDomainData).toBeDefined();
    const heights = Array.from(document.querySelectorAll<HTMLElement>(".recording-wave-bar")).map(
      (bar) => bar.style.height
    );
    expect(heights.some((height) => height !== "18%")).toBe(true);
    expect(heights.every((height) => height.endsWith("%"))).toBe(true);
  });
});

describe("recording surface colors", () => {
  const globals = readFileSync(join(process.cwd(), "app", "globals.css"), "utf-8");

  it("mixes the recording surfaces from theme tokens instead of light hex values", () => {
    expect(globals).toMatch(/\.composer-recording \{[^}]*--recording-tint: var\(--coral\)/);
    expect(globals).toMatch(/\.composer-recording \{[^}]*background: color-mix\(in srgb, var\(--recording-tint\) 14%, var\(--card\)\)/);
    expect(globals).toMatch(/\[data-theme="dark"\] \.composer-recording \{[^}]*background: color-mix/);
    expect(globals).toMatch(/\.recording-finish \{[^}]*background: var\(--teal\)/);
  });

  it("no longer ships the old hard-coded light recording colors", () => {
    expect(globals).not.toContain("#fff0ed");
    expect(globals).not.toContain("#b44f43");
    expect(globals).not.toContain("#b45145");
    expect(globals).not.toContain("#d76758");
    expect(globals).not.toContain(".recording-status");
  });
});
