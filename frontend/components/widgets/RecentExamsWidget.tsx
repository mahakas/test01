"use client";

import { ClipboardCheck, PlayCircle } from "lucide-react";
import type { RecentExamsWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: RecentExamsWidgetData;
  onContinueExam: (examId: string) => void;
  onStart: () => void;
};

export default function RecentExamsWidget({ lang, data, onContinueExam, onStart }: Props) {
  const en = lang === "en";

  if (!data.items || data.items.length === 0) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "No exams yet. Pick a textbook to generate a timed quiz with a report card."
            : "هنوز آزمونی ثبت نکرده‌ای. کتابت را انتخاب کن و اولین آزمون زمان‌دار را شروع کن."}
        </p>
        <button type="button" className="home-cta" onClick={onStart}>
          <ClipboardCheck size={15} />
          {en ? "Start a quiz" : "شروع آزمون"}
        </button>
      </div>
    );
  }

  return (
    <div className="widget-exams">
      {data.avg_readiness_pct !== null && (
        <div className="widget-kpi-row">
          <strong className="widget-kpi-value">
            {formatNumber(Math.round(data.avg_readiness_pct), lang)}
            {en ? "%" : "٪"}
          </strong>
          <span className="widget-kpi-sub">
            {en
              ? `readiness · ${formatNumber(data.submitted_count, lang)} graded`
              : `میانگین آمادگی · ${formatNumber(data.submitted_count, lang)} آزمون ثبت‌شده`}
          </span>
        </div>
      )}
      <ul className="home-saved-list widget-list">
        {data.items.map((exam) => {
          const isActive = exam.status === "active";
          return (
            <li key={exam.id}>
              <button
                type="button"
                className="widget-list-btn"
                onClick={() => onContinueExam(exam.id)}
              >
                {isActive ? <PlayCircle size={14} /> : <ClipboardCheck size={14} />}
                <span className="home-recent-title">{exam.title}</span>
                <span className="home-recent-meta">
                  {isActive
                    ? en
                      ? "In progress"
                      : "در جریان"
                    : exam.score !== null && exam.score !== undefined
                      ? `${formatNumber(exam.score, lang)} / ${formatNumber(exam.scale, lang)}`
                      : en
                        ? "Submitted"
                        : "ثبت‌شده"}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
