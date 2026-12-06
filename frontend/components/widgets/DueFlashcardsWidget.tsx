"use client";

import Link from "next/link";
import { Layers, RotateCcw } from "lucide-react";
import type { DueFlashcardsWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: DueFlashcardsWidgetData;
};

export default function DueFlashcardsWidget({ lang, data }: Props) {
  const en = lang === "en";

  if (data.deck_count === 0) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "You don't have any flashcard decks yet. Generate SM-2 cards from a textbook chapter."
            : "هنوز دستهٔ فلش‌کارتی نساخته‌ای. از فصل‌های کتابت کارت‌های مرور فاصله‌دار بساز."}
        </p>
        <Link href="/app/flashcards" className="home-cta">
          <Layers size={15} />
          {en ? "Open flashcards" : "ساخت فلش‌کارت"}
        </Link>
      </div>
    );
  }

  return (
    <div className="widget-flashcards">
      <div className="widget-kpi-row">
        <strong className="widget-kpi-value">{formatNumber(data.due_count, lang)}</strong>
        <span className="widget-kpi-sub">
          {en
            ? `due of ${formatNumber(data.total_cards, lang)} cards (${formatNumber(data.mastered_cards, lang)} mastered)`
            : `سررسید از ${formatNumber(data.total_cards, lang)} کارت (${formatNumber(data.mastered_cards, lang)} تثبیت‌شده)`}
        </span>
      </div>
      <ul className="home-saved-list widget-list">
        {data.decks.map((deck) => (
          <li key={deck.id}>
            <Link href="/app/flashcards">
              <Layers size={14} />
              <span className="home-recent-title">{deck.title}</span>
              <span className="home-recent-meta">
                {deck.due > 0
                  ? `${formatNumber(deck.due, lang)} ${en ? "due" : "سررسید"}`
                  : `${formatNumber(deck.total, lang)} ${en ? "cards" : "کارت"}`}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {data.due_count > 0 && (
        <Link href="/app/flashcards" className="widget-inline-link">
          <RotateCcw size={13} />
          {en ? "Start review" : "شروع مرور امروز"}
        </Link>
      )}
    </div>
  );
}
