"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Calendar, ClipboardList, RotateCcw, Target, XCircle } from "lucide-react";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  isAuthenticated: boolean;
  loading?: boolean;
  dueFlashcards: number | null;
  unresolvedMistakes: number | null;
  activeExamsCount: number;
  firstActiveExamId: string | null;
  flashcardsEnabled: boolean;
  mistakeBankEnabled: boolean;
  plannedTasksTotal?: number;
  plannedTasksDone?: number;
  plannedMinutesToday?: number;
  nextExam?: { title: string; exam_date: string; days_left: number } | null;
  errors?: { due?: boolean; mistakes?: boolean };
  onContinueExam: (examId: string) => void;
};

export default function TodayWidget({
  lang,
  isAuthenticated,
  loading = false,
  dueFlashcards,
  unresolvedMistakes,
  activeExamsCount,
  firstActiveExamId,
  flashcardsEnabled,
  mistakeBankEnabled,
  plannedTasksTotal = 0,
  plannedTasksDone = 0,
  plannedMinutesToday = 0,
  nextExam = null,
  errors,
  onContinueExam,
}: Props) {
  const en = lang === "en";

  if (!isAuthenticated) {
    return (
      <p className="home-note">
        {en ? "Sign in to see your plan." : "برای دیدن برنامهٔ امروز وارد شو."}
      </p>
    );
  }

  const items: ReactNode[] = [];
  if (flashcardsEnabled && dueFlashcards !== null && dueFlashcards > 0) {
    items.push(
      <Link key="plan-due" href="/app/flashcards" className="home-plan-chip">
        <RotateCcw size={14} />
        {en
          ? `${formatNumber(dueFlashcards, lang)} due flashcards`
          : `${formatNumber(dueFlashcards, lang)} مرور فلش‌کارت سررسید`}
      </Link>
    );
  }
  if (mistakeBankEnabled && unresolvedMistakes !== null && unresolvedMistakes > 0) {
    items.push(
      <Link key="plan-mistakes" href="/app/mistakes" className="home-plan-chip">
        <XCircle size={14} />
        {en
          ? `${formatNumber(unresolvedMistakes, lang)} unresolved mistakes`
          : `${formatNumber(unresolvedMistakes, lang)} اشتباه حل‌نشده`}
      </Link>
    );
  }
  if (activeExamsCount > 0 && firstActiveExamId) {
    items.push(
      <button
        key="plan-exam"
        type="button"
        className="home-plan-chip"
        onClick={() => onContinueExam(firstActiveExamId)}
      >
        <ClipboardList size={14} />
        {en
          ? `${formatNumber(activeExamsCount, lang)} exam in progress`
          : `${formatNumber(activeExamsCount, lang)} آزمون در جریان`}
      </button>
    );
  }
  if (plannedTasksTotal > 0) {
    items.push(
      <Link key="plan-tasks" href="/app/planner" className="home-plan-chip">
        <Calendar size={14} />
        {en
          ? `Study plan: ${formatNumber(plannedTasksDone, lang)}/${formatNumber(plannedTasksTotal, lang)} done (${formatNumber(plannedMinutesToday, lang)}m)`
          : `برنامهٔ امروز: ${formatNumber(plannedTasksDone, lang)} از ${formatNumber(plannedTasksTotal, lang)} (${formatNumber(plannedMinutesToday, lang)} دقیقه)`}
      </Link>
    );
  }
  if (nextExam) {
    items.push(
      <Link key="plan-next-exam" href="/app/planner" className="home-plan-chip">
        <Target size={14} />
        {en
          ? `${nextExam.title}: ${formatNumber(nextExam.days_left, lang)}d left`
          : `${nextExam.title}: ${formatNumber(nextExam.days_left, lang)} روز مانده`}
      </Link>
    );
  }

  return (
    <>
      {items.length > 0 ? (
        <div className="home-plan-list">{items}</div>
      ) : loading ? (
        <p className="home-note">{en ? "Checking your plan…" : "در حال بررسی…"}</p>
      ) : (
        <p className="home-note">
          {en
            ? "No reviews are due and no exam is open today."
            : "امروز مرور سررسیدی و آزمون بازی نداری."}
        </p>
      )}
      {errors?.due && (
        <p className="home-error">
          {en ? "Review data is unavailable." : "دادهٔ مرورها در دسترس نیست."}
        </p>
      )}
      {errors?.mistakes && (
        <p className="home-error">
          {en ? "Mistake data is unavailable." : "دادهٔ اشتباهات در دسترس نیست."}
        </p>
      )}
    </>
  );
}
