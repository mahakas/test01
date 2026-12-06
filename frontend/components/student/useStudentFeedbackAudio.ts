"use client";

import type React from "react";
import { useCallback, useEffect, useState } from "react";
import type { FeedbackReasonId } from "@/components/FeedbackSheet";
import { speakMessage, stopSpeaking, subscribeSpeakState, type SpeakState } from "@/lib/ttsPlayer";
import type { BookOption, ChatMessage, StudentUser, TutorMode } from "@/lib/types";

export function useStudentFeedbackAudio({
  currentUser,
  activeChatId,
  bookId,
  selectedBook,
  tutoringMode,
  lang,
  authFetch,
  openLoginModal,
  setMessageError,
}: {
  currentUser: StudentUser | null;
  activeChatId: string | null;
  bookId: string;
  selectedBook: BookOption | undefined;
  tutoringMode: TutorMode;
  lang: "fa" | "en";
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  openLoginModal: (notice?: string) => void;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
}) {
  const [speak, setSpeak] = useState<SpeakState>({ speakingId: null, loadingId: null });
  const [feedbackVotes, setFeedbackVotes] = useState<
    Record<string, { verdict: "up" | "down"; id: string | null }>
  >({});
  const [feedbackTarget, setFeedbackTarget] = useState<string | null>(null);
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [copyErrorId, setCopyErrorId] = useState<string | null>(null);

  // Read-aloud state lives in a tiny shared player so only one answer talks.
  useEffect(() => subscribeSpeakState(setSpeak), []);

  // Reload the votes already cast in this conversation, so the thumbs show
  // their state after a refresh or when an old session is reopened.
  useEffect(() => {
    if (!currentUser || !activeChatId) return;
    let cancelled = false;
    void (async () => {
      try {
        const response = await authFetch(
          `/api/v1/feedback/answer/mine?chat_session_id=${encodeURIComponent(activeChatId)}`
        );
        if (!response.ok) return;
        const payload = (await response.json()) as {
          items?: { id: string; verdict: "up" | "down"; audit_id: string | null }[];
        };
        if (cancelled) return;
        const next: Record<string, { verdict: "up" | "down"; id: string | null }> = {};
        for (const item of payload.items ?? []) {
          if (item.audit_id) next[item.audit_id] = { verdict: item.verdict, id: item.id };
        }
        setFeedbackVotes(next);
      } catch {
        // Feedback state is best-effort; the bar still works without it.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeChatId, authFetch, currentUser]);

  const copyAnswer = useCallback(
    async (message: ChatMessage) => {
      const text = message.content ?? "";
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          // Older/insecure contexts: fall back to a hidden textarea.
          const helper = document.createElement("textarea");
          helper.value = text;
          helper.setAttribute("readonly", "");
          helper.style.position = "fixed";
          helper.style.opacity = "0";
          document.body.appendChild(helper);
          helper.select();
          document.execCommand("copy");
          document.body.removeChild(helper);
        }
        setCopyErrorId(null);
      } catch {
        setCopyErrorId(message.id);
        setMessageError(
          lang === "en" ? "Could not copy the answer." : "کپی پاسخ انجام نشد."
        );
      }
    },
    [lang, setMessageError]
  );

  const readAnswerAloud = useCallback(
    async (message: ChatMessage) => {
      const ok = await speakMessage({
        id: message.id,
        text: message.content ?? "",
        bookId: selectedBook?.id ?? null,
        authFetch,
      });
      if (!ok) {
        setMessageError(
          lang === "en"
            ? "Read aloud is not available for this answer."
            : "خواندن صوتی این پاسخ ممکن نشد."
        );
      }
    },
    [authFetch, lang, selectedBook, setMessageError]
  );

  const submitFeedback = useCallback(
    async (message: ChatMessage, verdict: "up" | "down", reason?: FeedbackReasonId, note?: string) => {
      if (!currentUser) {
        openLoginModal(
          lang === "en"
            ? "Sign in to send feedback."
            : "برای ثبت بازخورد، ابتدا با شماره موبایل وارد شوید."
        );
        return;
      }
      const voteKey = message.auditId ?? message.id;
      const previous = feedbackVotes[voteKey];
      // Tapping the same thumb again withdraws the vote.
      if (!reason && previous?.verdict === verdict && previous.id) {
        setFeedbackVotes((current) => {
          const next = { ...current };
          delete next[voteKey];
          return next;
        });
        await authFetch(`/api/v1/feedback/answer/${previous.id}`, { method: "DELETE" }).catch(
          () => undefined
        );
        return;
      }
      setFeedbackBusy(true);
      try {
        const response = await authFetch("/api/v1/feedback/answer", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            verdict,
            reason: verdict === "down" ? reason ?? "other" : null,
            note: note || null,
            audit_id: message.auditId ?? null,
            chat_session_id: activeChatId,
            feature_key: "chat",
            mode: message.routedMode ?? tutoringMode,
            answer_preview: (message.content ?? "").slice(0, 400),
          }),
        });
        if (!response.ok) throw new Error("feedback failed");
        const payload = (await response.json()) as { id: string; verdict: "up" | "down" };
        setFeedbackVotes((current) => ({
          ...current,
          [voteKey]: { verdict: payload.verdict, id: payload.id },
        }));
        setFeedbackTarget(null);
        setFeedbackBusy(false);
        setMessageError("");
      } catch {
        setFeedbackBusy(false);
        setMessageError(
          lang === "en" ? "Feedback could not be saved." : "ثبت بازخورد انجام نشد."
        );
      }
    },
    [
      activeChatId,
      authFetch,
      currentUser,
      feedbackVotes,
      lang,
      openLoginModal,
      setMessageError,
      tutoringMode,
    ]
  );


  return {
    speak,
    feedbackVotes,
    setFeedbackVotes,
    feedbackTarget,
    setFeedbackTarget,
    feedbackBusy,
    copyErrorId,
    copyAnswer,
    readAnswerAloud,
    submitFeedback,
  };
}
