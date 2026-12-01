"use client";

import { useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  Copy,
  Pencil,
  RefreshCw,
  ThumbsDown,
  ThumbsUp,
  Volume2,
} from "lucide-react";

/**
 * The row under a chat answer — the same affordances ChatGPT puts there, in the
 * same order: copy, read aloud, (student) edit, sources, feedback, retry.
 *
 * It is presentational on purpose: the parent owns the data and the network
 * calls, so the same bar can serve the student chat today and any other
 * transcript later.
 */

export type AnswerFeedbackState = {
  verdict: "up" | "down" | null;
  submitting: boolean;
};

export type MessageActionsProps = {
  lang: "fa" | "en";
  /** Shown only on the student's own messages. */
  canEdit?: boolean;
  onEdit?: () => void;
  onCopy: () => void | Promise<void>;
  copyFailed?: boolean;
  /** Read aloud (TTS). Omitted when the answer is too long or TTS is off. */
  onSpeak?: () => void;
  speaking?: boolean;
  ttsBusy?: boolean;
  /** Jump to the answer's textbook citations. */
  sourcesCount?: number;
  onShowSources?: () => void;
  feedback?: AnswerFeedbackState;
  onFeedback?: (verdict: "up" | "down") => void;
  /** Regenerate — last answer only. */
  canRetry?: boolean;
  onRetry?: () => void;
  retryDisabledReason?: string;
};

const COPY_RESET_MS = 1600;

export default function MessageActions({
  lang,
  canEdit = false,
  onEdit,
  onCopy,
  copyFailed = false,
  onSpeak,
  speaking = false,
  ttsBusy = false,
  sourcesCount = 0,
  onShowSources,
  feedback,
  onFeedback,
  canRetry = false,
  onRetry,
  retryDisabledReason,
}: MessageActionsProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPY_RESET_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const t = (fa: string, en: string) => (lang === "en" ? en : fa);

  return (
    <div className="message-actions" role="group" aria-label={t("کنش‌های پاسخ", "Answer actions")}>
      <button
        type="button"
        className="message-action"
        onClick={async () => {
          await onCopy();
          setCopied(true);
        }}
        title={t("کپی پاسخ", "Copy answer")}
        aria-label={t("کپی پاسخ", "Copy answer")}
      >
        {copied && !copyFailed ? <Check size={15} /> : <Copy size={15} />}
        <span>{copied && !copyFailed ? t("کپی شد", "Copied") : t("کپی", "Copy")}</span>
      </button>

      {onSpeak && (
        <button
          type="button"
          className={`message-action ${speaking ? "active" : ""}`}
          onClick={onSpeak}
          disabled={ttsBusy}
          aria-pressed={speaking}
          title={t("خواندن با صدای بلند", "Read aloud")}
          aria-label={t("خواندن با صدای بلند", "Read aloud")}
        >
          <Volume2 size={15} />
          <span>{speaking ? t("در حال خواندن", "Reading") : t("خواندن", "Read")}</span>
        </button>
      )}

      {canEdit && onEdit && (
        <button
          type="button"
          className="message-action"
          onClick={onEdit}
          title={t("ویرایش پیام", "Edit message")}
          aria-label={t("ویرایش پیام", "Edit message")}
        >
          <Pencil size={15} />
          <span>{t("ویرایش", "Edit")}</span>
        </button>
      )}

      {sourcesCount > 0 && onShowSources && (
        <button
          type="button"
          className="message-action"
          onClick={onShowSources}
          title={t("نمایش منبع", "Show sources")}
          aria-label={t("نمایش منبع", "Show sources")}
        >
          <BookOpen size={15} />
          <span>
            {t("منبع", "Sources")}
            <b className="message-action-count">{sourcesCount.toLocaleString(lang === "en" ? "en-US" : "fa-IR")}</b>
          </span>
        </button>
      )}

      {onFeedback && (
        <>
          <button
            type="button"
            className={`message-action ${feedback?.verdict === "up" ? "active" : ""}`}
            onClick={() => onFeedback("up")}
            disabled={feedback?.submitting}
            aria-pressed={feedback?.verdict === "up"}
            title={t("پاسخ خوب بود", "Good answer")}
            aria-label={t("پاسخ خوب بود", "Good answer")}
          >
            <ThumbsUp size={15} />
          </button>
          <button
            type="button"
            className={`message-action ${feedback?.verdict === "down" ? "active down" : ""}`}
            onClick={() => onFeedback("down")}
            disabled={feedback?.submitting}
            aria-pressed={feedback?.verdict === "down"}
            title={t("ارائهٔ بازخورد", "Give feedback")}
            aria-label={t("ارائهٔ بازخورد", "Give feedback")}
          >
            <ThumbsDown size={15} />
          </button>
        </>
      )}

      {canRetry && onRetry && (
        <button
          type="button"
          className="message-action"
          onClick={onRetry}
          title={retryDisabledReason ?? t("تلاش مجدد", "Try again")}
          aria-label={retryDisabledReason ?? t("تلاش مجدد", "Try again")}
        >
          <RefreshCw size={15} />
          <span>{t("تلاش مجدد", "Retry")}</span>
        </button>
      )}
    </div>
  );
}
