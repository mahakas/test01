"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Live level meter for the voice recorder.
 *
 * Reads the microphone stream through a Web Audio AnalyserNode and renders a
 * rolling bar waveform (newest sample on the reading edge, so it scrolls in the
 * same direction as the surrounding text). It is purely decorative, so it
 * degrades gracefully: when Web Audio or a live stream is unavailable the bars
 * simply rest at their idle height instead of throwing.
 */

const BAR_COUNT = 44;
const FLOOR = 0.12;
const IDLE_LEVEL = 0.18;
const IDLE_LEVELS = Array.from({ length: BAR_COUNT }, () => IDLE_LEVEL);

type Props = {
  /** Live microphone stream; null renders the resting bars. */
  stream: MediaStream | null;
  /** Accessible name for the meter, e.g. «در حال ضبط». */
  label: string;
};

type AudioContextCtor = typeof AudioContext;

function audioContextConstructor(): AudioContextCtor | undefined {
  if (typeof window === "undefined") return undefined;
  return (
    window.AudioContext ??
    (window as unknown as { webkitAudioContext?: AudioContextCtor }).webkitAudioContext
  );
}

export default function RecordingWaveform({ stream, label }: Props) {
  const [levels, setLevels] = useState<number[]>(IDLE_LEVELS);
  const frameRef = useRef<number | null>(null);

  useEffect(() => {
    const AudioContextCtor = audioContextConstructor();
    if (!stream || !AudioContextCtor) return;

    let context: AudioContext | null = null;
    let source: MediaStreamAudioSourceNode | null = null;

    try {
      context = new AudioContextCtor();
      source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      analyser.smoothingTimeConstant = 0.72;
      source.connect(analyser);
      // Some browsers keep the context suspended until a gesture resumes it;
      // the tap on the record button counts, but resume() covers later policies.
      void context.resume().catch(() => undefined);

      const buffer = new Uint8Array(analyser.fftSize);

      const tick = () => {
        analyser.getByteTimeDomainData(buffer);
        let peak = 0;
        for (let index = 0; index < buffer.length; index += 1) {
          const deviation = Math.abs(buffer[index] - 128) / 128;
          if (deviation > peak) peak = deviation;
        }
        // Perceptual boost so quiet speech still moves the bars.
        const level = Math.max(FLOOR, Math.min(1, Math.pow(peak, 0.65) * 1.35));
        setLevels((previous) => {
          const next = previous.slice(1);
          next.push(level);
          return next;
        });
        frameRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      // No analyser (blocked Web Audio, unsupported stream): keep the resting bars.
    }

    return () => {
      if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
      try {
        source?.disconnect();
      } catch {
        /* already disconnected */
      }
      void context?.close().catch(() => undefined);
    };
  }, [stream]);

  return (
    <div className="recording-wave" role="img" aria-label={label}>
      {levels.map((level, index) => (
        <span
          key={index}
          style={{ height: `${Math.round(level * 100)}%` }}
          // The oldest bars fade so the meter reads as a rolling waveform
          // instead of a solid block.
          className={index < 4 ? "recording-wave-bar fade" : "recording-wave-bar"}
        />
      ))}
    </div>
  );
}
