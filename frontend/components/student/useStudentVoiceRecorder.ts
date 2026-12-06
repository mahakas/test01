"use client";

import type React from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { MAX_RECORDING_SECONDS } from "@/components/student/studentHelpers";
import type { StudentUser } from "@/lib/types";

export function useStudentVoiceRecorder({
  lang,
  currentUser,
  getActiveToken,
  openLoginModal,
  inputRef,
  setImageFile,
  setAudioFile,
  setRecordedSeconds,
  setMessageError,
}: {
  lang: "fa" | "en";
  currentUser: StudentUser | null;
  getActiveToken: () => string | null;
  openLoginModal: (notice?: string) => void;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  setImageFile: React.Dispatch<React.SetStateAction<File | null>>;
  setAudioFile: React.Dispatch<React.SetStateAction<File | null>>;
  setRecordedSeconds: React.Dispatch<React.SetStateAction<number | null>>;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
}) {
  const [recording, setRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioChunks = useRef<BlobPart[]>([]);
  const [recordingStream, setRecordingStream] = useState<MediaStream | null>(null);
  const recordingSecondsRef = useRef(0);
  const stopRecordingRef = useRef<() => void>(() => undefined);

  /** Tear the recorder down and keep (or discard) the captured audio. */
  const finishRecording = useCallback((keep: boolean) => {
    const seconds = recordingSecondsRef.current;
    setRecording(false);
    setRecordingSeconds(0);
    recordingSecondsRef.current = 0;
    setRecordingStream(null);
    const recorder = recorderRef.current;
    recorderRef.current = null;
    // Stop the recorder first (it flushes the final chunk), then release the mic.
    if (recorder && recorder.state !== "inactive") {
      if (!keep) {
        // Discarding: drop the chunks so onstop never creates a file.
        recorder.ondataavailable = null;
        recorder.onstop = null;
        audioChunks.current = [];
      }
      try {
        recorder.stop();
      } catch {
        /* already stopped */
      }
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (keep && seconds > 0) setRecordedSeconds(seconds);
    if (!keep) {
      setRecordedSeconds(null);
      setAudioFile(null);
    }
  }, [setAudioFile, setRecordedSeconds]);

  const stopRecording = useCallback(() => finishRecording(true), [finishRecording]);
  const discardRecording = useCallback(() => finishRecording(false), [finishRecording]);

  useEffect(() => {
    stopRecordingRef.current = stopRecording;
  }, [stopRecording]);

  // 1 s tick while recording; stops itself at the size/time limit so the upload
  // never trips the backend's 25 MB guard.
  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => {
      const next = recordingSecondsRef.current + 1;
      recordingSecondsRef.current = next;
      setRecordingSeconds(next);
      if (next >= MAX_RECORDING_SECONDS) stopRecordingRef.current();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [recording]);

  // Release the microphone if the student leaves or the component unmounts.
  useEffect(() => {
    return () => {
      try {
        recorderRef.current?.stop();
      } catch {
        /* not recording */
      }
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    };
  }, []);

  const startRecording = async () => {
    if (recording) {
      stopRecording();
      return;
    }
    if (!currentUser || !getActiveToken()) {
      openLoginModal(
        lang === "en"
          ? "Sign in to record voice questions."
          : "برای پرسش صوتی، ابتدا با شماره موبایل وارد شوید."
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      audioChunks.current = [];
      const recorder = new MediaRecorder(
        stream,
        MediaRecorder.isTypeSupported("audio/webm") ? { mimeType: "audio/webm" } : undefined
      );
      recorder.ondataavailable = (event) => {
        if (event.data.size) audioChunks.current.push(event.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(audioChunks.current, { type: recorder.mimeType || "audio/webm" });
        setAudioFile(new File([blob], "question.webm", { type: blob.type }));
        setImageFile(null);
      };
      recorderRef.current = recorder;
      recorder.start();
      recordingSecondsRef.current = 0;
      setRecordingSeconds(0);
      setRecordedSeconds(null);
      setImageFile(null);
      setAudioFile(null);
      setRecording(true);
      setRecordingStream(stream);
      setMessageError("");
      inputRef.current?.focus();
    } catch {
      setMessageError(
        lang === "en"
          ? "Enable microphone permissions in your browser to record voice."
          : "برای ضبط صدا، دسترسی میکروفون را در مرورگر فعال کن."
      );
    }
  };


  return {
    recording,
    recordingSeconds,
    recordingStream,
    startRecording,
    stopRecording,
    discardRecording,
  };
}
