"use client";

import { useEffect, useRef, useState } from "react";
import { LoaderCircle, Send, X } from "lucide-react";

/**
 * «ارائهٔ بازخورد» sheet for a thumbs-down: pick a reason, optionally add a
 * note, submit. Reasons mirror the backend vocabulary in
 * `app/api/feedback.py` (FEEDBACK_REASONS) so nothing is silently re-mapped.
 */

export const FEEDBACK_REASONS = [
  { id: "wrong_answer", fa: "پاسخ نادرست است", en: "The answer is wrong" },
  { id: "not_from_book", fa: "با کتاب درسی نمی‌خواند", en: "Does not match the textbook" },
  { id: "unclear", fa: "نامفهوم یا ناقص است", en: "Unclear or incomplete" },
  { id: "inappropriate", fa: "محتوای نامناسب دارد", en: "Inappropriate content" },
  { id: "other", fa: "دلیل دیگر", en: "Something else" },
] as const;

export type FeedbackReasonId = (typeof FEEDBACK_REASONS)[number]["id"];

export default function FeedbackSheet({
  lang,
  open,
  busy,
  onClose,
  onSubmit,
}: {
  lang: "fa" | "en";
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onSubmit: (reason: FeedbackReasonId, note: string) => void;
}) {
  const [reason, setReason] = useState<FeedbackReasonId>("wrong_answer");
  const [note, setNote] = useState("");
  const firstRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => firstRef.current?.focus(), 30);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  const t = (fa: string, en: string) => (lang === "en" ? en : fa);

  return (
    <div
      className="feedback-sheet-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="feedback-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="feedback-sheet-title"
      >
        <div className="feedback-sheet-head">
          <h3 id="feedback-sheet-title">{t("ارائهٔ بازخورد", "Give feedback")}</h3>
          <button type="button" onClick={onClose} aria-label={t("بستن", "Close")}>
            <X size={16} />
          </button>
        </div>
        <p className="feedback-sheet-hint">
          {t(
            "چه چیزی در این پاسخ مشکل داشت؟ بازخورد تو برای بازبینی به معلم و پنل مدیریت می‌رود.",
            "What was wrong with this answer? Your feedback goes to the review queue."
          )}
        </p>
        <div className="feedback-reason-list" role="radiogroup" aria-label={t("دلیل", "Reason")}>
          {FEEDBACK_REASONS.map((option, index) => (
            <button
              key={option.id}
              ref={index === 0 ? firstRef : undefined}
              type="button"
              role="radio"
              aria-checked={reason === option.id}
              className={`feedback-reason ${reason === option.id ? "selected" : ""}`}
              onClick={() => setReason(option.id)}
            >
              {lang === "en" ? option.en : option.fa}
            </button>
          ))}
        </div>
        <label className="feedback-note">
          <span>{t("توضیح (اختیاری)", "Details (optional)")}</span>
          <textarea
            value={note}
            maxLength={500}
            rows={3}
            onChange={(event) => setNote(event.target.value)}
            placeholder={t("مثلاً کدام بخش پاسخ اشتباه بود…", "e.g. which part was wrong…")}
          />
        </label>
        <div className="feedback-sheet-actions">
          <button type="button" className="feedback-cancel" onClick={onClose} disabled={busy}>
            {t("انصراف", "Cancel")}
          </button>
          <button
            type="button"
            className="feedback-submit"
            disabled={busy}
            onClick={() => onSubmit(reason, note.trim())}
          >
            {busy ? <LoaderCircle size={15} className="spin" /> : <Send size={15} />}
            {t("ثبت بازخورد", "Submit feedback")}
          </button>
        </div>
      </div>
    </div>
  );
}
