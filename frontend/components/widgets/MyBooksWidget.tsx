"use client";

import Link from "next/link";
import { BookOpen } from "lucide-react";
import type { MyBooksWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: MyBooksWidgetData;
  onStart: () => void;
};

export default function MyBooksWidget({ lang, data, onStart }: Props) {
  const en = lang === "en";
  if (!data.items || data.items.length === 0) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "No ready textbooks matched your profile yet. Pick one from the curriculum selector."
            : "هنوز کتاب آماده‌ای برای پایه/رشتهٔ شما ثبت نشده یا انتخاب نکرده‌اید."}
        </p>
        <button type="button" className="home-cta" onClick={onStart}>
          <BookOpen size={15} />
          {en ? "Browse textbooks" : "انتخاب کتاب درسی"}
        </button>
      </div>
    );
  }

  return (
    <ul className="home-saved-list widget-list">
      {data.items.map((book) => (
        <li key={book.id}>
          <Link href={`/app/study/${book.id}`}>
            <BookOpen size={14} />
            <span className="home-recent-title">{book.title}</span>
            <span className="home-recent-meta">
              {book.total_pages > 0
                ? `${formatNumber(book.total_pages, lang)} ${en ? "p." : "صفحه"}`
                : book.edition_label || (en ? "Ready" : "آماده")}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
