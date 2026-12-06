"use client";

import Link from "next/link";
import { BookOpen, PlayCircle, RotateCcw, XCircle } from "lucide-react";
import type { ContinueTargetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  isAuthenticated: boolean;
  target: ContinueTargetData | null;
  onContinueChat: (chatId: string) => void;
  onContinueExam: (examId: string) => void;
  onStart: () => void;
  onRequireLogin: () => void;
};

export default function ContinueWidget({
  lang,
  isAuthenticated,
  target,
  onContinueChat,
  onContinueExam,
  onStart,
  onRequireLogin,
}: Props) {
  const en = lang === "en";

  if (!isAuthenticated) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "Sign in to save your progress and pick up where you left off."
            : "برای ذخیرهٔ پیشرفت و ادامهٔ کار از همان‌جا که رها کردی، وارد شو."}
        </p>
        <button type="button" className="home-cta" onClick={onRequireLogin}>
          <PlayCircle size={16} /> {en ? "Sign in" : "ورود به درسیار"}
        </button>
      </div>
    );
  }

  if (!target) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "Nothing to continue yet. Pick your textbook and start your first lesson."
            : "هنوز فعالیت ثبت‌شده‌ای نداری. کتابت را انتخاب کن و اولین درس را شروع کن."}
        </p>
        <button type="button" className="home-cta" onClick={onStart}>
          <BookOpen size={16} /> {en ? "Pick a textbook" : "انتخاب کتاب"}
        </button>
      </div>
    );
  }

  if (target.kind === "exam") {
    const resuming = target.status === "active";
    return (
      <div className="home-empty">
        <p>
          {resuming
            ? en
              ? `Unfinished exam: “${target.title}”.`
              : `آزمون نیمه‌تمام: «${target.title}»`
            : en
              ? `Last exam: “${target.title}”.`
              : `آخرین آزمون: «${target.title}»`}
        </p>
        <button type="button" className="home-cta" onClick={() => onContinueExam(target.id)}>
          <PlayCircle size={16} />
          {resuming
            ? en
              ? "Resume exam"
              : "ادامهٔ آزمون"
            : en
              ? "View report card"
              : "مشاهدهٔ کارنامه"}
        </button>
      </div>
    );
  }

  if (target.kind === "chat") {
    return (
      <div className="home-empty">
        <p>
          {en ? `Last conversation: “${target.title}”.` : `آخرین گفت‌وگو: «${target.title}»`}
        </p>
        <button type="button" className="home-cta" onClick={() => onContinueChat(target.id)}>
          <PlayCircle size={16} /> {en ? "Continue conversation" : "ادامهٔ گفت‌وگو"}
        </button>
      </div>
    );
  }

  if (target.kind === "flashcards") {
    return (
      <div className="home-empty">
        <p>
          {en
            ? `${formatNumber(target.due_count, lang)} flashcards are due for review.`
            : `${formatNumber(target.due_count, lang)} فلش‌کارت برای مرور سررسیده است.`}
        </p>
        <Link href="/app/flashcards" className="home-cta">
          <RotateCcw size={16} /> {en ? "Review now" : "شروع مرور"}
        </Link>
      </div>
    );
  }

  return (
    <div className="home-empty">
      <p>
        {en
          ? `${formatNumber(target.open_count, lang)} unresolved mistakes are waiting for practice.`
          : `${formatNumber(target.open_count, lang)} اشتباه حل‌نشده برای تمرین داری.`}
      </p>
      <Link href="/app/mistakes" className="home-cta">
        <XCircle size={16} /> {en ? "Practice mistakes" : "تمرین اشتباهات"}
      </Link>
    </div>
  );
}
