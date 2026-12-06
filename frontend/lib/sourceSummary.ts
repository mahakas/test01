import type { Source } from "@/lib/types";

/**
 * Source chips under an answer.
 *
 * The raw citation label is long on purpose (book + scope + edition + chapter +
 * page) because it disambiguates strict textbook scopes, but as a chat chip it
 * turned every answer into a wall of text. These helpers keep the full label in
 * the tooltip/aria description and show a compact, page-first line:
 *
 *   فیزیک ۳ · فصل ۱ · ص ۱۰
 *   Physics 3 · Ch. 1 · p. 10
 */

export type SourceChip = {
  /** Compact visible label. */
  label: string;
  /** Full citation, used for the title attribute and screen readers. */
  detail: string;
  /** Chapter/page metadata the UI may show separately. */
  chapterLabel: string | null;
  pageLabel: string | null;
  bookLabel: string;
  href: string | null;
};

const MAX_BOOK_CHARS = 28;

function firstScopeLabel(source: Source, lang: "fa" | "en"): string | null {
  const labels = [...(source.field_titles ?? []), ...(source.branch_titles ?? [])]
    .flatMap((value) => value.split(/[،,]/))
    .map((value) => value.trim())
    .filter(Boolean);
  if (!labels.length) return null;
  // Field of study is the most specific thing a student recognises.
  return labels[0];
}

/** Full citation text — kept for tooltips and the admin/export views. */
export function sourceDetail(source: Source, lang: "fa" | "en"): string {
  const title = source.book_title ?? (lang === "en" ? "Textbook" : "کتاب درسی");
  const bookLabel = source.grade_number
    ? `${title} (${lang === "en" ? "Grade" : "پایه"} ${source.grade_number})`
    : title;
  const sourceKindLabel =
    source.source_type === "supplement"
      ? lang === "en"
        ? "Supplementary"
        : "منبع کمک‌درسی"
      : null;
  const scopeLabels = [...(source.branch_titles ?? []), ...(source.field_titles ?? [])];
  const scopeLabel = scopeLabels.length
    ? `${lang === "en" ? "Scope" : "شاخه/رشته"}: ${scopeLabels.join(lang === "en" ? ", " : "، ")}`
    : null;
  const editionLabels = [
    source.academic_year_code
      ? `${lang === "en" ? "Academic year" : "سال تحصیلی"} ${source.academic_year_code}`
      : null,
    source.edition_label,
    source.print_year
      ? `${lang === "en" ? "Print" : "چاپ"} ${source.print_year}`
      : null,
    source.publisher
      ? `${lang === "en" ? "Publisher" : "ناشر"}: ${source.publisher}`
      : null,
  ].filter(Boolean);
  const editionLabel = editionLabels.length ? editionLabels.join(" · ") : null;
  const chapterLabel =
    source.chapter_number != null && source.chapter_title
      ? `${lang === "en" ? "Ch." : "فصل"} ${source.chapter_number}: ${source.chapter_title}`
      : source.chapter_number != null
        ? `${lang === "en" ? "Ch." : "فصل"} ${source.chapter_number}`
        : source.chapter_title ?? null;
  const pageLabel = sourcePageLabel(source, lang);
  return [bookLabel, sourceKindLabel, scopeLabel, editionLabel, chapterLabel, pageLabel]
    .filter(Boolean)
    .join(lang === "en" ? " · " : "، ");
}

export function sourcePageLabel(source: Source, lang: "fa" | "en"): string | null {
  if (source.printed_page_number != null) {
    return lang === "en"
      ? `p. ${source.printed_page_number}`
      : `ص ${source.printed_page_number}`;
  }
  if (source.pdf_page_index != null) {
    return lang === "en" ? `Pdf p. ${source.pdf_page_index}` : `PDF ${source.pdf_page_index}`;
  }
  return null;
}

function shortBookTitle(title: string): string {
  const cleaned = title.replace(/\s*—\s*کتاب آزمایشی/, "").trim();
  return cleaned.length > MAX_BOOK_CHARS ? `${cleaned.slice(0, MAX_BOOK_CHARS - 1)}…` : cleaned;
}

export function sourceChip(source: Source, lang: "fa" | "en"): SourceChip {
  const bookLabel = shortBookTitle(source.book_title ?? (lang === "en" ? "Textbook" : "کتاب درسی"));
  const scope = firstScopeLabel(source, lang);
  const chapterLabel =
    source.chapter_number != null
      ? lang === "en"
        ? `Ch. ${source.chapter_number}`
        : `فصل ${source.chapter_number}`
      : null;
  const pageLabel = sourcePageLabel(source, lang);
  const href =
    source.book_id && source.pdf_page_index
      ? `/app/study/${source.book_id}?page=${source.pdf_page_index}`
      : source.book_id
        ? `/app/study/${source.book_id}`
        : null;

  const sourceTag =
    source.source_type === "supplement"
      ? lang === "en"
        ? "Supp."
        : "کمک‌درسی"
      : null;

  // Page first after the book: it is what a student actually needs to cite.
  const parts = [bookLabel, sourceTag, pageLabel ?? chapterLabel ?? scope].filter(
    Boolean
  ) as string[];
  return {
    label: parts.join(lang === "en" ? " · " : " · "),
    detail: sourceDetail(source, lang),
    chapterLabel,
    pageLabel,
    bookLabel,
    href,
  };
}

/**
 * Collapse citations of the same book into one chip per page, newest first,
 * and cap the row. The rest is reachable through «همهٔ منابع».
 */
export function summarizeSources(
  sources: Source[] | undefined,
  lang: "fa" | "en",
  limit = 3
): { chips: SourceChip[]; hidden: SourceChip[] } {
  const chips: SourceChip[] = [];
  const seen = new Set<string>();
  for (const source of sources ?? []) {
    const chip = sourceChip(source, lang);
    const key = `${source.book_id ?? "x"}|${source.pdf_page_index ?? "x"}|${chip.label}`;
    if (seen.has(key)) continue;
    seen.add(key);
    chips.push(chip);
  }
  return { chips: chips.slice(0, limit), hidden: chips.slice(limit) };
}
