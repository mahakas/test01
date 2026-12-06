"use client";

import Link from "next/link";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { MistakesWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: MistakesWidgetData;
};

export default function MistakesWidget({ lang, data }: Props) {
  const en = lang === "en";

  if (data.unresolved_count === 0) {
    return (
      <div className="home-empty">
        <p>
          {data.mastered_count > 0
            ? en
              ? `All clear! You have mastered ${formatNumber(data.mastered_count, lang)} past mistakes.`
              : `عالی! هیچ اشتباه حل‌نشده‌ای نداری (${formatNumber(data.mastered_count, lang)} مورد تسلط‌یافته).`
            : en
              ? "Wrong or skipped exam questions are gathered here automatically for targeted practice."
              : "سؤال‌های غلط یا نزده در آزمون‌ها به‌صورت خودکار اینجا جمع می‌شوند تا دوباره تمرین کنی."}
        </p>
        <Link href="/app/mistakes" className="home-cta">
          <CheckCircle2 size={15} />
          {en ? "Open mistake bank" : "ورود به بانک اشتباهات"}
        </Link>
      </div>
    );
  }

  return (
    <div className="widget-mistakes">
      <div className="widget-kpi-row">
        <strong className="widget-kpi-value">{formatNumber(data.unresolved_count, lang)}</strong>
        <span className="widget-kpi-sub">
          {en
            ? `unresolved (${formatNumber(data.open_count, lang)} open · ${formatNumber(data.practiced_count, lang)} practiced)`
            : `حل‌نشده (${formatNumber(data.open_count, lang)} باز · ${formatNumber(data.practiced_count, lang)} در حال تمرین)`}
        </span>
      </div>
      {data.items.length > 0 && (
        <ul className="home-saved-list widget-list">
          {data.items.map((item) => {
            const href =
              item.book_id && item.printed_page_number
                ? `/app/study/${item.book_id}?page=${item.printed_page_number}`
                : "/app/mistakes";
            return (
              <li key={item.id}>
                <Link href={href}>
                  <AlertTriangle size={14} />
                  <span className="home-recent-title">
                    {item.topic_tag || item.chapter_title || item.book_title || (en ? "Mistake" : "سؤال آزمون")}
                  </span>
                  <span className="home-recent-meta">
                    {item.printed_page_number
                      ? `${en ? "p." : "ص"} ${formatNumber(item.printed_page_number, lang)}`
                      : item.book_title || ""}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <Link href="/app/mistakes" className="widget-inline-link">
        {en ? "Practice all mistakes" : "تمرین اشتباهات"}
      </Link>
    </div>
  );
}
