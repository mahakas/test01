"use client";

import Link from "next/link";
import { TrendingUp } from "lucide-react";
import type { MasterySummaryWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: MasterySummaryWidgetData;
};

export default function MasterySummaryWidget({ lang, data }: Props) {
  const en = lang === "en";

  if (data.overall_pct === null || data.books.length === 0) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "Complete a quiz, flashcard review, or practice exercise to compute real chapter mastery."
            : "هنوز تمرینی برای محاسبهٔ تسلط ثبت نشده است. با اولین آزمون یا مرور فلش‌کارت، پیشرفت واقعی نمایش داده می‌شود."}
        </p>
        <Link href="/app/mastery" className="home-cta">
          <TrendingUp size={15} />
          {en ? "Open mastery path" : "مشاهدهٔ مسیر تسلط"}
        </Link>
      </div>
    );
  }

  return (
    <div className="widget-mastery">
      <div className="widget-kpi-row">
        <strong className="widget-kpi-value">
          {formatNumber(Math.round(data.overall_pct), lang)}
          {en ? "%" : "٪"}
        </strong>
        <span className="widget-kpi-sub">
          {en
            ? `${formatNumber(data.chapters_tracked, lang)} chapters · ${formatNumber(data.total_attempts, lang)} attempts`
            : `${formatNumber(data.chapters_tracked, lang)} فصل · ${formatNumber(data.total_attempts, lang)} پاسخ ثبت‌شده`}
        </span>
      </div>
      <ul className="widget-bar-list">
        {data.books.map((book) => (
          <li key={book.book_id}>
            <div className="widget-bar-label">
              <span>{book.book_title}</span>
              <span>
                {formatNumber(Math.round(book.mastery_pct), lang)}
                {en ? "%" : "٪"}
              </span>
            </div>
            <div className="widget-progress-track" aria-hidden="true">
              <div
                className="widget-progress-fill"
                style={{ width: `${Math.max(0, Math.min(100, book.mastery_pct))}%` }}
              />
            </div>
          </li>
        ))}
      </ul>
      <Link href="/app/mastery" className="widget-inline-link">
        {en ? "Full mastery path" : "جزئیات مسیر تسلط"}
      </Link>
    </div>
  );
}
