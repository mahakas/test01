"use client";

import Link from "next/link";
import { Layers, NotebookPen } from "lucide-react";
import type { SavedNotebookItem } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";
import type { DeckLite } from "@/lib/useStudentHomeData";

type Props = {
  lang: "fa" | "en";
  notebooks: SavedNotebookItem[];
  /** Optional fallback deck list rendered when the server widget payload is unavailable. */
  decks?: DeckLite[];
  notebookCount?: number;
};

export default function SavedNotebookWidget({ lang, notebooks, decks = [], notebookCount }: Props) {
  const en = lang === "en";
  const hasAny = notebooks.length > 0 || decks.length > 0;

  if (!hasAny) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "Save explanations, formulas, and chapter summaries in your smart notebook."
            : "هنوز دفترچه یا نکته‌ای ذخیره نکرده‌ای. پاسخ‌ها و فرمول‌های مهم را در دفترچه هوشمند نگه دار."}
        </p>
        <Link href="/app/notebook" className="home-cta">
          <NotebookPen size={15} />
          {en ? "Open notebook" : "بازکردن دفترچه"}
        </Link>
      </div>
    );
  }

  return (
    <div className="widget-notebook">
      {typeof notebookCount === "number" && notebookCount > 0 && (
        <div className="widget-kpi-sub" style={{ marginBottom: 6 }}>
          {en
            ? `${formatNumber(notebookCount, lang)} notebooks`
            : `${formatNumber(notebookCount, lang)} دفترچهٔ فعال`}
        </div>
      )}
      <ul className="home-saved-list widget-list">
        {decks.map((deck) => (
          <li key={`deck-${deck.id}`}>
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
        {notebooks.map((nb) => (
          <li key={`nb-${nb.id}`}>
            <Link href="/app/notebook">
              <NotebookPen size={14} />
              <span className="home-recent-title">{nb.title}</span>
              <span className="home-recent-meta">
                {formatNumber(nb.block_count, lang)} {en ? "blocks" : "بلوک"}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      <Link href="/app/notebook" className="widget-inline-link">
        {en ? "All notebooks" : "مشاهدهٔ همهٔ دفترچه‌ها"}
      </Link>
    </div>
  );
}
