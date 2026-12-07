"use client";

import { useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  Copy,
  Layers,
  ListTree,
  Minimize2,
  NotebookPen,
  Pencil,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  Wand2,
  ZoomIn,
} from "lucide-react";

/**
 * The row under a chat answer — core ChatGPT-style affordances (copy, read aloud,
 * edit, sources, feedback, regenerate) plus Phase 9 (T9.5) optional quick follow-up
 * actions (ساده‌تر، عمیق‌تر، مثال بیشتر، کوتاه‌تر، تبدیل به فلش‌کارت، ذخیره در دفترچه)
 * and localized BloomTutor pedagogy chips (فاینمن، بلوم، اوکام).
 */

export type AnswerFeedbackState = {
  verdict: "up" | "down" | null;
  submitting: boolean;
};

export type QuickActionKey =
  | "simpler"
  | "deeper"
  | "more_examples"
  | "shorter"
  | "pedagogy_feynman"
  | "pedagogy_bloom"
  | "pedagogy_occam";

export const QUICK_ACTION_ITEMS: Array<{
  key: QuickActionKey;
  group: "refine" | "pedagogy";
  labelFa: string;
  labelEn: string;
  promptFa: string;
  promptEn: string;
  skillScope?: string;
}> = [
  {
    key: "simpler",
    group: "refine",
    labelFa: "ساده‌تر",
    labelEn: "Simpler",
    promptFa: "لطفاً همین پاسخ قبلی را با زبان ساده‌تر، گام‌به‌گام و قابل‌فهم‌تر دوباره توضیح بده.",
    promptEn: "Please re-explain the previous answer in simpler, clearer language.",
  },
  {
    key: "deeper",
    group: "refine",
    labelFa: "عمیق‌تر",
    labelEn: "Deeper",
    promptFa: "لطفاً همین مبحث را عمیق‌تر، با استدلال دقیق‌تر و نکات تحلیلی کتاب درسی توضیح بده.",
    promptEn: "Please explain this topic more deeply with precise reasoning from the textbook.",
  },
  {
    key: "more_examples",
    group: "refine",
    labelFa: "مثال بیشتر",
    labelEn: "More examples",
    promptFa: "لطفاً ۲ مثال حل‌شدهٔ متنوع و ملموس مطابق کتاب درسی برای همین پاسخ بیاور.",
    promptEn: "Please give 2 varied worked examples from the textbook for this answer.",
  },
  {
    key: "shorter",
    group: "refine",
    labelFa: "کوتاه‌تر",
    labelEn: "Shorter",
    promptFa: "لطفاً همین پاسخ قبلی را در ۳ تا ۴ نکتهٔ کلیدی و بسیار کوتاه خلاصه کن.",
    promptEn: "Please summarize the previous answer into 3–4 short key bullets.",
  },
  {
    key: "pedagogy_feynman",
    group: "pedagogy",
    labelFa: "فاینمن",
    labelEn: "Feynman",
    promptFa:
      "با روش فاینمن این مفهوم را به زبان خیلی ساده و با یک تشبیه روزمره توضیح بده، سپس یک سؤال کوتاه بپرس تا ببینیم شکاف یادگیری کجاست.",
    promptEn:
      "Use the Feynman technique: explain simply with an everyday analogy, then ask one short check question.",
    skillScope: "pedagogy:feynman",
  },
  {
    key: "pedagogy_bloom",
    group: "pedagogy",
    labelFa: "بلوم",
    labelEn: "Bloom",
    promptFa:
      "بر اساس هرم یادگیری بلوم، از درک و کاربرد تا تحلیل، این مبحث را مرور کن و در هر سطح یک پرسش کوتاه طراحی کن.",
    promptEn:
      "Walk through this concept using Bloom's taxonomy (understand, apply, analyze) with a short check at each level.",
    skillScope: "pedagogy:bloom",
  },
  {
    key: "pedagogy_occam",
    group: "pedagogy",
    labelFa: "اوکام",
    labelEn: "Occam",
    promptFa:
      "با رویکرد تیغ اوکام، ساده‌ترین و مینیمال‌ترین توضیح ممکن از هستهٔ اصلی این مفهوم را همراه با دام رایج امتحانی بیان کن.",
    promptEn:
      "Using Occam's razor, give the most minimal core explanation plus the single most common exam pitfall.",
    skillScope: "pedagogy:occam",
  },
];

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
  /** Phase 9 (T9.5): quick follow-up & BloomTutor pedagogy chips. */
  onQuickAction?: (action: QuickActionKey, promptText: string) => void;
  quickActionDisabled?: boolean;
  /** Optional inline save shortcuts inside the action bar. */
  onConvertToFlashcard?: () => void;
  flashcardBusy?: boolean;
  flashcardDisabled?: boolean;
  onSaveToNotebook?: () => void;
  notebookBusy?: boolean;
  notebookDisabled?: boolean;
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
  onQuickAction,
  quickActionDisabled = false,
  onConvertToFlashcard,
  flashcardBusy = false,
  flashcardDisabled = false,
  onSaveToNotebook,
  notebookBusy = false,
  notebookDisabled = false,
}: MessageActionsProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPY_RESET_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const t = (fa: string, en: string) => (lang === "en" ? en : fa);
  const refineActions = QUICK_ACTION_ITEMS.filter((item) => item.group === "refine");
  const pedagogyActions = QUICK_ACTION_ITEMS.filter((item) => item.group === "pedagogy");

  const renderRefineIcon = (key: QuickActionKey) => {
    switch (key) {
      case "simpler":
        return <Wand2 size={12} />;
      case "deeper":
        return <ZoomIn size={12} />;
      case "more_examples":
        return <ListTree size={12} />;
      case "shorter":
        return <Minimize2 size={12} />;
      default:
        return <Sparkles size={12} />;
    }
  };

  return (
    <div style={{ display: "grid", gap: 6 }}>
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
              <b className="message-action-count">
                {sourcesCount.toLocaleString(lang === "en" ? "en-US" : "fa-IR")}
              </b>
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

        {onConvertToFlashcard && (
          <button
            type="button"
            className="message-action"
            disabled={flashcardBusy || flashcardDisabled}
            onClick={onConvertToFlashcard}
            title={t("تبدیل به فلش‌کارت", "Convert to flashcard")}
            aria-label={t("تبدیل به فلش‌کارت", "Convert to flashcard")}
          >
            <Layers size={14} />
            <span>
              {flashcardBusy ? t("در حال ساخت…", "Creating…") : t("تبدیل به فلش‌کارت", "Flashcard")}
            </span>
          </button>
        )}

        {onSaveToNotebook && (
          <button
            type="button"
            className="message-action"
            disabled={notebookBusy || notebookDisabled}
            onClick={onSaveToNotebook}
            title={t("ذخیره در دفترچه", "Save to notebook")}
            aria-label={t("ذخیره در دفترچه", "Save to notebook")}
          >
            <NotebookPen size={14} />
            <span>
              {notebookBusy ? t("در حال ذخیره…", "Saving…") : t("ذخیره در دفترچه", "Notebook")}
            </span>
          </button>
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
            <span>{t("تولید مجدد", "Regenerate")}</span>
          </button>
        )}
      </div>

      {onQuickAction && (
        <div
          className="message-quick-actions"
          role="group"
          aria-label={t("اقدام‌های سریع یادگیری", "Quick learning actions")}
          style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}
        >
          {refineActions.map((item) => {
            const label = lang === "en" ? item.labelEn : item.labelFa;
            const prompt = lang === "en" ? item.promptEn : item.promptFa;
            return (
              <button
                key={item.key}
                type="button"
                className="message-action"
                disabled={quickActionDisabled}
                onClick={() => onQuickAction(item.key, prompt)}
                style={{ fontSize: 12, padding: "3px 9px", borderRadius: 999 }}
              >
                {renderRefineIcon(item.key)}
                <span>{label}</span>
              </button>
            );
          })}
          <span
            aria-hidden="true"
            style={{ width: 1, height: 14, background: "currentColor", opacity: 0.16, margin: "0 2px" }}
          />
          {pedagogyActions.map((item) => {
            const label = lang === "en" ? item.labelEn : item.labelFa;
            const prompt = lang === "en" ? item.promptEn : item.promptFa;
            return (
              <button
                key={item.key}
                type="button"
                className="message-action"
                disabled={quickActionDisabled}
                onClick={() => onQuickAction(item.key, prompt)}
                title={t(`مهارت آموزشی ${item.labelFa} (BloomTutor)`, `${item.labelEn} pedagogy skill`)}
                style={{
                  fontSize: 11.5,
                  padding: "3px 9px",
                  borderRadius: 999,
                  background: "rgba(37, 99, 235, 0.08)",
                  color: "#1d4ed8",
                }}
              >
                <Sparkles size={11} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
