"use client";

import type React from "react";
import Link from "next/link";
import {
  AudioLines,
  BookOpen,
  ChevronDown,
  CircleHelp,
  Coins,
  Copy,
  FileImage,
  Layers,
  LoaderCircle,
  NotebookPen,
  Pencil,
  RefreshCw,
  Sparkles,
  Wand2,
} from "lucide-react";
import AccountAvatar from "@/components/AccountAvatar";
import type { FeedbackReasonId } from "@/components/FeedbackSheet";
import LearningBlockRenderer from "@/components/LearningBlockRenderer";
import MathContent from "@/components/MathContent";
import MessageActions from "@/components/MessageActions";
import VerificationBadge from "@/components/student/VerificationBadge";
import { dedupeSources, uniqueSourceTexts } from "@/components/student/studentHelpers";
import { formatNumber } from "@/lib/i18n";
import { sourceDetail, summarizeSources, type SourceChip } from "@/lib/sourceSummary";
import type { SpeakState } from "@/lib/ttsPlayer";
import type { BookOption, ChatMessage, StudentUser } from "@/lib/types";

export type StudentMessageListProps = {
  lang: "fa" | "en";
  visibleMessages: ChatMessage[];
  lastAssistantId: string | null;
  busy: boolean;
  streamingId: string | null;
  activeChatId: string | null;
  bookId: string;
  selectedBook: BookOption | undefined;
  currentUser: StudentUser | null;
  openSourcesId: string | null;
  setOpenSourcesId: React.Dispatch<React.SetStateAction<string | null>>;
  editingMessageId: string | null;
  speak: SpeakState;
  feedbackVotes: Record<string, { verdict: "up" | "down"; id: string | null }>;
  feedbackTarget: string | null;
  feedbackBusy: boolean;
  copyErrorId: string | null;
  flashcardBusyId: string | null;
  notebookBusyId: string | null;
  capabilityMenuEnabled: (key: string) => boolean;
  copyAnswer: (message: ChatMessage) => Promise<void>;
  readAnswerAloud: (message: ChatMessage) => Promise<void>;
  submitFeedback: (
    message: ChatMessage,
    verdict: "up" | "down",
    reason?: FeedbackReasonId,
    note?: string
  ) => Promise<void>;
  setFeedbackTarget: React.Dispatch<React.SetStateAction<string | null>>;
  regenerateLastAnswer: () => Promise<void>;
  sendQuickFollowUp?: (promptText: string) => Promise<void>;
  startEditingMessage: (message: ChatMessage) => void;
  convertMessageToFlashcards: (message: ChatMessage) => Promise<void>;
  convertMessageToNotebook: (message: ChatMessage) => Promise<void>;
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
};

export default function StudentMessageList(props: StudentMessageListProps) {
  const {
    lang,
    visibleMessages,
    lastAssistantId,
    busy,
    streamingId,
    activeChatId,
    bookId,
    selectedBook,
    currentUser,
    openSourcesId,
    setOpenSourcesId,
    editingMessageId,
    speak,
    feedbackVotes,
    feedbackTarget,
    feedbackBusy,
    copyErrorId,
    flashcardBusyId,
    notebookBusyId,
    capabilityMenuEnabled,
    copyAnswer,
    readAnswerAloud,
    submitFeedback,
    setFeedbackTarget,
    regenerateLastAnswer,
    sendQuickFollowUp,
    startEditingMessage,
    convertMessageToFlashcards,
    convertMessageToNotebook,
    setDraft,
    inputRef,
  } = props;

  return (
            <div className="message-list">
              {visibleMessages.map((message) => (
                <article key={message.id} className={`message-row ${message.role}`}>
                  {message.role === "assistant" ? (
                    <div className="assistant-avatar">
                      <Sparkles size={15} />
                    </div>
                  ) : (
                    <AccountAvatar size={29} className="user-avatar-wrap" />
                  )}
                  <div className="message-body">
                    {message.attachment && (
                      <div className="attachment-chip">
                        {message.attachment.endsWith(".webm") ? (
                          <AudioLines size={15} />
                        ) : (
                          <FileImage size={15} />
                        )}
                        {message.attachment}
                      </div>
                    )}
                    {message.routedMode && (
                      <div className="routed-chip">
                        <Wand2 size={12} />{" "}
                        {lang === "en" ? "Auto mode:" : "حالت خودکار:"}{" "}
                        {message.routedMode === "problem_solver"
                          ? lang === "en"
                            ? "Problem Solver"
                            : "حل تمرین"
                          : message.routedMode === "question_designer"
                          ? lang === "en"
                            ? "Question Designer"
                            : "طراحی سؤال"
                          : lang === "en"
                          ? "Personal Tutor"
                          : "معلم خصوصی"}
                        {message.routerSource === "heuristic" && (
                          <span className="routed-fallback">{lang === "en" ? " (rule-based)" : " (قاعده‌ای)"}</span>
                        )}
                      </div>
                    )}
                    <div className={`message-bubble ${message.role}`}>
                      {message.pending ? (
                        <p className="stream-text" aria-live="polite">
                          {message.content || (lang === "en" ? "…" : "…")}
                        </p>
                      ) : message.role === "assistant" ? (
                        message.blocks && message.blocks.length > 0 ? (
                          <LearningBlockRenderer
                            blocks={message.blocks.filter(
                              (block) =>
                                !(block && typeof block === "object" && (block as { type?: unknown }).type === "citation_ref")
                            )}
                            fallbackMarkdown={message.content}
                          />
                        ) : (
                          <MathContent content={message.content} />
                        )
                      ) : (
                        <p>{message.content}</p>
                      )}
                    </div>
                    {message.role === "assistant" && message.noAnswer && !message.pending && (
                      <p className="lb-caption" style={{ marginTop: 6 }}>
                        {lang === "en"
                          ? "The selected textbook does not support this answer, so no guess is offered."
                          : "در متن کتاب انتخاب‌شده برای این پرسش پشتوانه‌ای پیدا نشد؛ بنابراین پاسخ حدسی ارائه نمی‌شود."}
                      </p>
                    )}
                    {(() => {
                      if (message.pending) return null;
                      const isLastAnswer =
                        message.role === "assistant" && message.id === lastAssistantId;
                      const sourceCount = dedupeSources(message.sources ?? []).length;
                      const target = feedbackTarget === message.id;
                      return (
                        <>
                          {message.role === "assistant" && (
                            <MessageActions
                              lang={lang}
                              onCopy={() => copyAnswer(message)}
                              copyFailed={copyErrorId === message.id}
                              onSpeak={() => void readAnswerAloud(message)}
                              speaking={speak.speakingId === message.id}
                              ttsBusy={speak.loadingId === message.id}
                              sourcesCount={sourceCount}
                              onShowSources={
                                sourceCount > 0
                                  ? (): void =>
                                      setOpenSourcesId((current) =>
                                        current === message.id ? null : message.id
                                      )
                                  : undefined
                              }
                              feedback={
                                currentUser
                                  ? {
                                      verdict: feedbackVotes[message.auditId ?? ""]?.verdict ?? null,
                                      submitting: feedbackBusy && target,
                                    }
                                  : undefined
                              }
                              onFeedback={
                                currentUser
                                  ? (verdict) => {
                                      if (verdict === "up") {
                                        void submitFeedback(message, "up");
                                        return;
                                      }
                                      // Thumbs-down asks why before anything is filed;
                                      // the sheet submits with the chosen reason.
                                      setOpenSourcesId(null);
                                      setFeedbackTarget(message.id);
                                    }
                                  : undefined
                              }
                              canRetry={isLastAnswer && !busy}
                              onRetry={
                                isLastAnswer && !busy && !message.attachment
                                  ? () => void regenerateLastAnswer()
                                  : undefined
                              }
                              retryDisabledReason={
                                message.attachment
                                  ? lang === "en"
                                    ? "Image or voice answers cannot be regenerated as text."
                                    : "پاسخ تصویری یا صوتی را نمی‌شود به‌صورت متنی دوباره ساخت."
                                  : undefined
                              }
                              onQuickAction={
                                isLastAnswer && sendQuickFollowUp && !message.noAnswer
                                  ? (_action, promptText) => {
                                      void sendQuickFollowUp(promptText);
                                    }
                                  : undefined
                              }
                              quickActionDisabled={busy}
                            />
                          )}
                          {message.role === "user" && (
                            <div className="message-actions message-actions-user" role="group" aria-label={lang === "en" ? "Message actions" : "کنش‌های پیام"}>
                              <button
                                type="button"
                                className="message-action"
                                onClick={() => void copyAnswer(message)}
                                title={lang === "en" ? "Copy message" : "کپی پیام"}
                                aria-label={lang === "en" ? "Copy message" : "کپی پیام"}
                              >
                                <Copy size={15} />
                                <span>{lang === "en" ? "Copy" : "کپی"}</span>
                              </button>
                              <button
                                type="button"
                                className="message-action"
                                onClick={() => startEditingMessage(message)}
                                title={lang === "en" ? "Edit message" : "ویرایش پیام"}
                                aria-label={lang === "en" ? "Edit message" : "ویرایش پیام"}
                              >
                                <Pencil size={15} />
                                <span>{lang === "en" ? "Edit" : "ویرایش"}</span>
                              </button>
                            </div>
                          )}
                        </>
                      );
                    })()}
                    {/* Conversion actions and citations share one closing row;
                        the expanded citation list takes a full line of its own. */}
                    <div className="answer-footer">
                    {message.role === "assistant" && message.verification && (
                      <VerificationBadge verification={message.verification} lang={lang} />
                    )}
                    {message.role === "assistant" &&
                      !!message.sources?.length &&
                      (capabilityMenuEnabled("flashcards") ||
                        capabilityMenuEnabled("learning_notebook")) && (
                        <div className="fc-convert-row">
                          {capabilityMenuEnabled("flashcards") && (
                          <button
                            type="button"
                            className="fc-convert-btn"
                            disabled={!activeChatId || flashcardBusyId !== null}
                            onClick={() => void convertMessageToFlashcards(message)}
                            title={
                              activeChatId
                                ? undefined
                                : "برای تبدیل به فلش‌کارت، «ذخیرهٔ تاریخچهٔ گفت‌وگو» را در تنظیمات حریم خصوصی روشن کنید."
                            }
                          >
                            <Layers size={13} />{" "}
                            {flashcardBusyId === message.id
                              ? lang === "en"
                                ? "Creating…"
                                : "در حال ساخت…"
                              : lang === "en"
                              ? "Convert to flashcards"
                              : "تبدیل به فلش‌کارت"}
                          </button>
                          )}
                          {capabilityMenuEnabled("learning_notebook") && (
                          <button
                            type="button"
                            className="fc-convert-btn"
                            disabled={selectedBook === null || notebookBusyId !== null}
                            onClick={() => void convertMessageToNotebook(message)}
                            title={
                              selectedBook
                                ? undefined
                                : lang === "en"
                                  ? "Pick the book of this conversation first."
                                  : "ابتدا کتاب همین گفت‌وگو را انتخاب کن."
                            }
                          >
                            <NotebookPen size={13} />{" "}
                            {notebookBusyId === message.id
                              ? lang === "en"
                                ? "Saving…"
                                : "در حال ذخیره…"
                              : lang === "en"
                                ? "Add to notebook"
                                : "افزودن به دفترچه"}
                          </button>
                          )}
                          {!activeChatId && (
                            <span className="fc-convert-hint">
                              برای این کار «ذخیرهٔ تاریخچهٔ گفت‌وگو» را در تنظیمات حریم خصوصی روشن کنید.
                            </span>
                          )}
                        </div>
                      )}
                    {(() => {
                      // Compact citations: page-first chips, three at a time, the
                      // full citation stays in the tooltip and in «همهٔ منابع».
                      const summary = summarizeSources(message.sources, lang);
                      if (!summary.chips.length) return null;
                      const sourcesOpen = openSourcesId === message.id;
                      return (
                        <div className="source-block">
                          <div className="source-list">
                            <span className="source-list-label">
                              <BookOpen size={13} />{" "}
                              {lang === "en" ? "Sources" : "منابع"}
                            </span>
                            {summary.chips.map((chip, index) => {
                              const key = `${message.id}-${index}`;
                              return chip.href ? (
                                <a
                                  className="source-pill source-chip"
                                  dir="auto"
                                  key={key}
                                  href={chip.href}
                                  title={chip.detail}
                                  aria-label={chip.detail}
                                >
                                  {chip.label}
                                </a>
                              ) : (
                                <div
                                  className="source-pill source-chip"
                                  key={key}
                                  dir="auto"
                                  title={chip.detail}
                                  aria-label={chip.detail}
                                >
                                  {chip.label}
                                </div>
                              );
                            })}
                            {summary.hidden.length > 0 && (
                              <button
                                type="button"
                                className="source-more"
                                aria-expanded={sourcesOpen}
                                onClick={() =>
                                  setOpenSourcesId((current) =>
                                    current === message.id ? null : message.id
                                  )
                                }
                              >
                                {sourcesOpen
                                  ? lang === "en"
                                    ? "Fewer"
                                    : "کمتر"
                                  : lang === "en"
                                    ? `+${summary.hidden.length} more`
                                    : `${formatNumber(message.sources?.length ?? 0, lang)} منبع`}
                              </button>
                            )}
                          </div>
                          {sourcesOpen && (
                            <ul className="source-detail-list">
                              {dedupeSources(message.sources).map((source, index) => {
                                const detail = sourceDetail(source, lang);
                                const href =
                                  source.book_id && source.pdf_page_index
                                    ? `/app/study/${source.book_id}?page=${source.pdf_page_index}`
                                    : source.book_id
                                      ? `/app/study/${source.book_id}`
                                      : null;
                                return (
                                  <li key={`${message.id}-detail-${index}`} dir="auto">
                                    {href ? <a href={href}>{detail}</a> : detail}
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      );
                    })()}
                    </div>

                  </div>
                </article>
              ))}
              {busy && !streamingId && (
                <div className="typing-row">
                  <div className="assistant-avatar">
                    <Sparkles size={15} />
                  </div>
                  <div className="typing-bubble">
                    <span />
                    <span />
                    <span />
                    {lang === "en"
                      ? "Tutor is checking your textbook"
                      : "معلم در حال بررسی کتاب است"}
                  </div>
                </div>
              )}
              <div id="message-end" />
            </div>

  );
}
