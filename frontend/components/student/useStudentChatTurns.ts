"use client";

import type React from "react";
import { useCallback } from "react";
import { errorMessage, makeChatTitle } from "@/components/student/studentHelpers";
import {
  consumeTutorStream,
  startTutorStream,
  stopTutorStream,
  type TutorStreamOutcome,
} from "@/lib/tutorStream";
import type {
  ChatMessage,
  ChatSessionDetail,
  StudentUser,
  TutorMode,
  TutorResponse,
  UserPreferences,
} from "@/lib/types";

export function useStudentChatTurns({
  lang,
  preferences,
  currentUser,
  getActiveToken,
  setCurrentUser,
  refreshAccount,
  authFetch,
  openLoginModal,
  loadChatHistory,
  gradeNumber,
  branchCode,
  majorCode,
  isUpperSecondary,
  hasMajor,
  bookId,
  tutoringMode,
  autoMode,
  activeChatId,
  setActiveChatId,
  messages,
  setMessages,
  setHasSentMessageInConversation,
  draft,
  setDraft,
  busy,
  setBusy,
  setMessageError,
  imageFile,
  audioFile,
  clearAttachments,
  editingMessageId,
  setEditingMessageId,
  setOpenSourcesId,
  streamingId,
  setStreamingId,
  inputRef,
}: {
  lang: "fa" | "en";
  preferences: UserPreferences;
  currentUser: StudentUser | null;
  getActiveToken: () => string | null;
  setCurrentUser: React.Dispatch<React.SetStateAction<StudentUser | null>>;
  refreshAccount: () => Promise<StudentUser | null>;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  openLoginModal: (notice?: string) => void;
  loadChatHistory: (tokenOverride?: string | null) => Promise<void>;
  gradeNumber: number | null;
  branchCode: string;
  majorCode: string;
  isUpperSecondary: boolean;
  hasMajor: boolean;
  bookId: string;
  tutoringMode: TutorMode;
  autoMode: boolean;
  activeChatId: string | null;
  setActiveChatId: React.Dispatch<React.SetStateAction<string | null>>;
  messages: ChatMessage[];
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setHasSentMessageInConversation: React.Dispatch<React.SetStateAction<boolean>>;
  draft: string;
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  busy: boolean;
  setBusy: React.Dispatch<React.SetStateAction<boolean>>;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
  imageFile: File | null;
  audioFile: File | null;
  clearAttachments: () => void;
  editingMessageId: string | null;
  setEditingMessageId: React.Dispatch<React.SetStateAction<string | null>>;
  setOpenSourcesId: React.Dispatch<React.SetStateAction<string | null>>;
  streamingId: string | null;
  setStreamingId: React.Dispatch<React.SetStateAction<string | null>>;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const persistConversation = useCallback(
    async (
      existingSessionId: string | null,
      nextMessages: ChatMessage[],
      firstPrompt: string,
      selectedGrade: number,
      selectedMajor: string | null,
      selectedBookId: number,
      mode: TutorMode
    ) => {
      if (!preferences.privacy.save_chat_history) return existingSessionId;
      const token = getActiveToken();
      if (!token) return existingSessionId;
      try {
        if (existingSessionId) {
          const response = await authFetch(`/api/v1/tutor/sessions/${existingSessionId}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode, messages: nextMessages }),
          });
          if (response.ok) {
            await loadChatHistory(token);
            return existingSessionId;
          }
        }
        const response = await authFetch("/api/v1/tutor/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            book_id: selectedBookId,
            grade_number: selectedGrade,
            major_code: selectedMajor,
            mode,
            title: makeChatTitle(firstPrompt, lang),
            messages: nextMessages,
          }),
        });
        if (!response.ok) return existingSessionId;
        const created = (await response.json()) as ChatSessionDetail;
        setActiveChatId(created.id);
        await loadChatHistory(token);
        return created.id;
      } catch {
        return existingSessionId;
      }
    },
    [authFetch, getActiveToken, lang, loadChatHistory, preferences.privacy.save_chat_history, setActiveChatId]
  );

  /**
   * Phase 4 text turn: streamed answer with Stop and Regenerate.
   * Stop/failure restores `snapshot` exactly, so nothing from the turn is persisted.
   */
  const runTextTurn = useCallback(
    async (args: {
      query: string;
      snapshot: ChatMessage[];
      threadBase: ChatMessage[];
      regenerateOf: string | null;
      regenerateOfEdit?: string | null;
      restoreDraft: boolean;
    }) => {
      const { query, snapshot, threadBase, regenerateOf, restoreDraft } = args;
      const placeholderId = crypto.randomUUID();
      const en = lang === "en";
      setMessages([...threadBase, { id: placeholderId, role: "assistant", content: "", pending: true }]);
      setMessageError("");
      setBusy(true);
      const started = await startTutorStream(authFetch, {
        query,
        grade_number: gradeNumber,
        major_code: hasMajor ? majorCode : null,
        branch_code: isUpperSecondary ? branchCode : null,
        book_id: Number(bookId),
        mode: tutoringMode,
        auto_mode: autoMode,
        chat_session_id: activeChatId,
        // Editing re-runs the same turn, so the replaced answer is marked as
        // regenerated instead of leaving an orphaned audit row.
        regenerate_of: regenerateOf ?? args.regenerateOfEdit ?? null,
      });
      if (!started.ok) {
        setMessages(snapshot);
        if (restoreDraft) setDraft(query);
        if (started.status === 401) {
          openLoginModal(
            en ? "Please sign in again." : "لطفاً دوباره وارد حساب خود شوید."
          );
        } else if (started.status === 402) {
          setMessageError(
            started.detail ||
              (en
                ? "Your token quota is depleted. Visit Upgrade Plan to renew."
                : "اعتبار توکن شما به پایان رسیده است. از بخش ارتقای پلن اعتبار خود را تمدید کنید.")
          );
          void refreshAccount();
        } else {
          setMessageError(
            started.detail || (en ? "No response received. Please try again." : "پاسخی دریافت نشد. دوباره تلاش کن.")
          );
        }
        setBusy(false);
        return;
      }

      setStreamingId(started.streamId);
      let outcome: TutorStreamOutcome;
      try {
        outcome = await consumeTutorStream(authFetch, started.streamId, (chunk) => {
          setMessages((prev) =>
            prev.map((item) => (item.id === placeholderId ? { ...item, content: item.content + chunk } : item))
          );
        });
      } catch {
        outcome = { status: "error", text: "", final: null };
      }
      setStreamingId(null);

      if (outcome.status !== "done" || !outcome.final) {
        setMessages(snapshot);
        if (restoreDraft) setDraft(query);
        if (outcome.status === "error") {
          setMessageError(en ? "The answer was interrupted. Please try again." : "پاسخ قطع شد. دوباره تلاش کن.");
        }
        setBusy(false);
        window.setTimeout(() => inputRef.current?.focus(), 0);
        return;
      }

      const final = outcome.final;
      const turnMode = (final.mode ?? tutoringMode) as TutorMode;
      const assistantMessage: ChatMessage = {
        id: placeholderId,
        role: "assistant",
        content: outcome.text,
        sources: final.sources,
        blocks: final.blocks,
        streamId: started.streamId,
        routedMode: final.router ? turnMode : undefined,
        routerSource: final.router?.source,
        noAnswer: final.no_answer === true,
        noAnswerReason: final.no_answer_reason,
        auditId: final.audit_id ?? null,
        verification: final.verification ?? null,
      };
      const fullThread = [...threadBase, assistantMessage];
      setMessages(fullThread);
      if (final.usage) {
        const usage = final.usage;
        setCurrentUser((prev) =>
          prev
            ? {
                ...prev,
                tokens_remaining: usage.tokens_remaining,
                tokens_used_total: prev.tokens_used_total + usage.total_tokens,
                tokens_used_today: prev.tokens_used_today + usage.total_tokens,
              }
            : prev
        );
      }
      await persistConversation(
        activeChatId,
        fullThread,
        query,
        gradeNumber as number,
        hasMajor ? majorCode : null,
        Number(bookId),
        turnMode
      );
      setBusy(false);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    },
    [
      activeChatId,
      authFetch,
      autoMode,
      bookId,
      gradeNumber,
      hasMajor,
      inputRef,
      isUpperSecondary,
      branchCode,
      lang,
      majorCode,
      openLoginModal,
      persistConversation,
      refreshAccount,
      setBusy,
      setCurrentUser,
      setDraft,
      setMessageError,
      setMessages,
      setStreamingId,
      tutoringMode,
    ]
  );

  const stopCurrentTurn = useCallback(async () => {
    if (!streamingId) return;
    await stopTutorStream(authFetch, streamingId);
  }, [authFetch, streamingId]);


  const startEditingMessage = useCallback((message: ChatMessage) => {
    setEditingMessageId(message.id);
    setDraft(message.content ?? "");
    setOpenSourcesId(null);
    window.setTimeout(() => {
      inputRef.current?.focus();
      const length = inputRef.current?.value.length ?? 0;
      inputRef.current?.setSelectionRange(length, length);
    }, 0);
  }, [inputRef, setDraft, setEditingMessageId, setOpenSourcesId]);

  const cancelEditing = useCallback(() => {
    setEditingMessageId(null);
    setDraft("");
  }, [setDraft, setEditingMessageId]);

  const regenerateLastAnswer = useCallback(async () => {
    if (busy) return;
    let index = -1;
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") {
        index = i;
        break;
      }
    }
    if (index < 1 || messages[index - 1].role !== "user") return;
    const question = messages[index - 1];
    if (question.attachment) return; // image/audio turns are not re-sent as text
    await runTextTurn({
      query: question.content,
      snapshot: messages,
      threadBase: messages.slice(0, index),
      regenerateOf: messages[index].streamId ?? null,
      restoreDraft: false,
    });
  }, [busy, messages, runTextTurn]);

  const sendMessage = useCallback(async () => {
    const query = draft.trim();
    if ((!query && !imageFile && !audioFile) || !bookId || gradeNumber === null || busy) return;

    const token = getActiveToken();
    if (!currentUser || !token) {
      openLoginModal(
        lang === "en"
          ? "Sign in with your mobile number to ask the tutor."
          : "برای پرسش از معلم، ابتدا با شماره موبایل خود وارد شوید."
      );
      return;
    }

    setHasSentMessageInConversation(true);

    if (!imageFile && !audioFile) {
      const questionMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content: query };
      // Editing a sent question: the thread continues from that message, so the
      // old answer (and everything after it) is replaced — exactly like ChatGPT.
      const editIndex = editingMessageId
        ? messages.findIndex((item) => item.id === editingMessageId)
        : -1;
      const threadBase =
        editIndex >= 0
          ? [...messages.slice(0, editIndex), { ...messages[editIndex], content: query }]
          : [...messages, questionMessage];
      setDraft("");
      setEditingMessageId(null);
      await runTextTurn({
        query,
        snapshot: messages,
        threadBase,
        regenerateOf: null,
        regenerateOfEdit: editIndex >= 0 ? messages[editIndex + 1]?.streamId ?? null : null,
        restoreDraft: true,
      });
      return;
    }

    const attachment = imageFile?.name ?? audioFile?.name;
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content:
        query ||
        (imageFile
          ? lang === "en"
            ? "Solve this exercise from the attached image."
            : "این سؤال را از روی تصویر حل کن."
          : lang === "en"
          ? "Answer this recorded voice question."
          : "این سؤال را از روی صدا پاسخ بده."),
      attachment,
    };
    const priorMessages = messages;
    const withUser = [...priorMessages, userMessage];
    setMessages(withUser);
    setDraft("");
    setMessageError("");
    setBusy(true);
    try {
      const response = await (imageFile || audioFile
        ? (async () => {
            const form = new FormData();
            form.set(imageFile ? "image" : "audio", imageFile ?? (audioFile as File));
            form.set("grade_number", String(gradeNumber));
            form.set("book_id", bookId);
            form.set("mode", tutoringMode);
            if (hasMajor && majorCode) form.set("major_code", majorCode);
            if (isUpperSecondary && branchCode) form.set("branch_code", branchCode);
            if (activeChatId) form.set("chat_session_id", activeChatId);
            const endpoint = imageFile ? "/api/v1/tutor/ask-image" : "/api/v1/tutor/ask-audio";
            return authFetch(endpoint, { method: "POST", body: form });
          })()
        : authFetch("/api/v1/tutor/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              query,
              grade_number: gradeNumber,
              major_code: hasMajor ? majorCode : null,
              branch_code: isUpperSecondary ? branchCode : null,
              book_id: Number(bookId),
              mode: tutoringMode,
            }),
          }));
      const payload = await response.json().catch(() => ({}));
      if (response.status === 401) {
        setMessages(priorMessages);
        openLoginModal(
          errorMessage(
            payload,
            lang === "en" ? "Please sign in again." : "لطفاً دوباره وارد حساب خود شوید."
          )
        );
        return;
      }
      if (response.status === 402) {
        setMessages(priorMessages);
        setMessageError(
          errorMessage(
            payload,
            lang === "en"
              ? "Your token quota is depleted. Visit Upgrade Plan to renew."
              : "اعتبار توکن شما به پایان رسیده است. از بخش ارتقای پلن اعتبار خود را تمدید کنید."
          )
        );
        void refreshAccount();
        return;
      }
      if (!response.ok) {
        throw new Error(
          errorMessage(
            payload,
            lang === "en"
              ? "No response received. Please try again."
              : "پاسخی دریافت نشد. دوباره تلاش کن."
          )
        );
      }

      const result = payload as TutorResponse;
      const detail = result.recognized_question
        ? `${lang === "en" ? "Recognized question:" : "صورت سؤال خوانده‌شده:"} ${result.recognized_question}\n\n${result.answer}`
        : result.transcript
        ? `${lang === "en" ? "Transcript:" : "متن تشخیص‌داده‌شده:"} ${result.transcript}\n\n${result.answer}`
        : result.answer;
      const assistantMessage: ChatMessage = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: detail,
        sources: result.sources,
        noAnswer: result.no_answer === true,
        noAnswerReason: result.no_answer_reason,
        // Typed blocks describe the plain answer only; prefixed transcripts stay markdown.
        blocks: detail === result.answer ? result.blocks : undefined,
      };
      const fullThread = [...withUser, assistantMessage];
      setMessages(fullThread);
      if (result.usage) {
        setCurrentUser((prev) =>
          prev
            ? {
                ...prev,
                tokens_remaining: result.usage!.tokens_remaining,
                tokens_used_total: prev.tokens_used_total + result.usage!.total_tokens,
                tokens_used_today: prev.tokens_used_today + result.usage!.total_tokens,
              }
            : prev
        );
      }
      if (result.uncertain_parts?.length) {
        setMessageError(
          `${lang === "en" ? "Uncertain parts:" : "بخش‌های نامطمئن تصویر:"} ${result.uncertain_parts.join("، ")}`
        );
      }
      clearAttachments();
      await persistConversation(
        activeChatId,
        fullThread,
        userMessage.content,
        gradeNumber,
        hasMajor ? majorCode : null,
        Number(bookId),
        tutoringMode
      );
    } catch (error) {
      setMessageError(
        error instanceof Error
          ? error.message
          : lang === "en"
          ? "Could not reach tutor service"
          : "ارتباط با معلم برقرار نشد"
      );
    } finally {
      setBusy(false);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [
    activeChatId,
    audioFile,
    authFetch,
    bookId,
    busy,
    clearAttachments,
    currentUser,
    draft,
    editingMessageId,
    getActiveToken,
    gradeNumber,
    branchCode,
    isUpperSecondary,
    hasMajor,
    imageFile,
    inputRef,
    lang,
    majorCode,
    messages,
    openLoginModal,
    setBusy,
    setDraft,
    setEditingMessageId,
    setHasSentMessageInConversation,
    setMessageError,
    setMessages,
    persistConversation,
    refreshAccount,
    runTextTurn,
    setCurrentUser,
    tutoringMode,
  ]);


  const sendQuickFollowUp = useCallback(
    async (promptText: string) => {
      const query = promptText.trim();
      if (!query || !bookId || gradeNumber === null || busy) return;
      const token = getActiveToken();
      if (!currentUser || !token) {
        openLoginModal(
          lang === "en"
            ? "Sign in with your mobile number to ask the tutor."
            : "برای پرسش از معلم، ابتدا با شماره موبایل خود وارد شوید."
        );
        return;
      }
      setHasSentMessageInConversation(true);
      const questionMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content: query };
      await runTextTurn({
        query,
        snapshot: messages,
        threadBase: [...messages, questionMessage],
        regenerateOf: null,
        restoreDraft: false,
      });
    },
    [bookId, busy, currentUser, getActiveToken, gradeNumber, lang, messages, openLoginModal, runTextTurn, setHasSentMessageInConversation]
  );

  return {
    persistConversation,
    runTextTurn,
    stopCurrentTurn,
    startEditingMessage,
    cancelEditing,
    regenerateLastAnswer,
    sendMessage,
    sendQuickFollowUp,
  };
}
