"use client";

import { useId, useMemo, useState } from "react";
import {
  BookOpen,
  ChevronUp,
  CircleAlert,
  Clock3,
  Hash,
  LoaderCircle,
  Minus,
  Plus,
  Sparkles,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import BookGradePicker from "@/components/BookGradePicker";
import LearningBlockRenderer from "@/components/LearningBlockRenderer";
import AudioButton from "@/components/AudioButton";
import { phase6ErrorMessage, toFaDigits, type LivingBookBlock, type LivingBookPayload } from "@/lib/phase6";

const SECTION_LABELS: Record<string, string> = {
  text_markdown: "مفاهیم کلیدی",
  callout_tip: "نکته‌ها و هشدارها",
  diagram_mermaid: "نمودارها",
  quiz_item: "آزمون کوتاه",
  flashcard_item: "فلش‌کارت‌ها",
};

const SECTION_ICONS: Record<string, string> = {
  text_markdown: "📖",
  callout_tip: "💡",
  diagram_mermaid: "📊",
  quiz_item: "✅",
  flashcard_item: "🃏",
};

const CHOICE_KEYS = ["A", "B", "C", "D"];

/** Adapt backend quiz metadata (`choices`, `correct_option`) to the typed QuizBlock contract. */
function toRenderable(block: LivingBookBlock): LivingBookBlock {
  if (block.type !== "quiz_item") return block;
  const choices = (block.metadata.choices ?? {}) as Record<string, unknown>;
  return {
    ...block,
    metadata: {
      ...block.metadata,
      options: CHOICE_KEYS.map((key) => String(choices[key] ?? "")),
      answer_index: CHOICE_KEYS.indexOf(String(block.metadata.correct_option ?? "")),
    },
  };
}

/**
 * One chapter compiled into an interactive study view. Only validated, page-grounded
 * items are shown; the rejected count is shown for transparency (reasons are in /admin).
 */
export default function LivingBookWorkspace() {
  const { authFetch } = useAppContext();
  const [bookId, setBookId] = useState<number | null>(null);
  const [chapter, setChapter] = useState("1");
  const [data, setData] = useState<LivingBookPayload | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chapterFieldId = useId();

  const load = async () => {
    if (!bookId) return setMessage("کتاب را انتخاب کنید.");
    const number = Number(chapter);
    if (!Number.isInteger(number) || number < 1 || number > 99) return setMessage("شمارهٔ فصل نامعتبر است.");
    setBusy(true);
    setMessage(null);
    try {
      const res = await authFetch(`/api/v1/living-book/${bookId}/chapters/${number}`);
      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        setData(null);
        return setMessage(phase6ErrorMessage(payload, "کتاب زنده ساخته نشد."));
      }
      setData(payload as LivingBookPayload);
    } finally {
      setBusy(false);
    }
  };

  const groups = useMemo(() => {
    const map = new Map<string, LivingBookPayload["blocks"]>();
    for (const block of data?.blocks ?? []) {
      map.set(block.type, [...(map.get(block.type) ?? []), block]);
    }
    return map;
  }, [data]);

  const chapterNumber = Number(chapter);
  const chapterIsValid = Number.isInteger(chapterNumber) && chapterNumber >= 1 && chapterNumber <= 99;
  const canLoad = Boolean(bookId) && chapterIsValid && !busy;

  return (
    <div className="living-book" dir="rtl" lang="fa">
      <section className="lb-panel lb-selector" aria-label="انتخاب فصل">
        <div className="lb-selector-head">
          <span className="lb-selector-icon">
            <Sparkles size={18} />
          </span>
          <div>
            <h2>فصل را انتخاب کن</h2>
            <p>پایه، شاخه و کتاب درسی را مشخص کن تا فصل به‌صورت کتاب زنده ساخته شود.</p>
          </div>
        </div>

        <div className="lb-form-grid">
          <BookGradePicker value={bookId} onChange={setBookId} />

          <div className="lb-field lb-field-chapter">
            <label className="lb-field-label" htmlFor={chapterFieldId}>
              <Hash size={14} /> شمارهٔ فصل
            </label>
            <span className="lb-number">
              <button
                type="button"
                className="lb-stepper"
                aria-label="کاهش شمارهٔ فصل"
                disabled={chapterNumber <= 1}
                onClick={() => setChapter(String(Math.max(1, (Number(chapter) || 1) - 1)))}
              >
                <Minus size={15} />
              </button>
              <input
                id={chapterFieldId}
                type="number"
                min={1}
                max={99}
                inputMode="numeric"
                value={chapter}
                aria-invalid={!chapterIsValid}
                onChange={(e) => setChapter(e.target.value)}
              />
              <button
                type="button"
                className="lb-stepper"
                aria-label="افزایش شمارهٔ فصل"
                disabled={chapterNumber >= 99}
                onClick={() => setChapter(String(Math.min(99, (Number(chapter) || 0) + 1)))}
              >
                <Plus size={15} />
              </button>
            </span>
          </div>
        </div>

        <div className="lb-selector-foot">
          <p className="lb-hint">
            <Clock3 size={14} />
            ساخت هر فصل یک‌بار انجام و بعد از آن از حافظهٔ مشترک خوانده می‌شود.
          </p>
          <button type="button" className="lb-cta" onClick={load} disabled={!canLoad}>
            {busy ? <LoaderCircle size={16} className="spin" /> : <BookOpen size={16} />}
            <span>{busy ? "در حال آماده‌سازی…" : "نمایش کتاب زنده"}</span>
          </button>
        </div>

        {message && (
          <p role="alert" className="lb-alert">
            <CircleAlert size={15} />
            {message}
          </p>
        )}
      </section>

      {data && (
        <article className="lb-panel lb-reader" aria-label="کتاب زنده">
          <header className="lb-reader-head">
            <div>
              <span className="lb-eyebrow">
                <BookOpen size={13} /> کتاب زنده · فصل {toFaDigits(data.chapter_number)}
              </span>
              <h2>{data.chapter_title}</h2>
              <p className="lb-source">{data.book_title}</p>
            </div>
            <button
              type="button"
              className="lb-icon-button"
              aria-label="بازگشت به انتخاب فصل"
              onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
            >
              <ChevronUp size={17} />
            </button>
          </header>

          <dl className="lb-meta">
            <div>
              <dt>صفحه‌های چاپی</dt>
              <dd>{data.printed_pages.map((n) => toFaDigits(n)).join("، ")}</dd>
            </div>
            <div>
              <dt>منبع</dt>
              <dd>{data.cache_hit ? "از حافظهٔ مشترک" : "تازه ساخته شد"}</dd>
            </div>
            <div>
              <dt>بخش‌ها</dt>
              <dd>{toFaDigits(data.blocks.length)}</dd>
            </div>
            {data.rejected_count > 0 && (
              <div>
                <dt>کنارگذاشته‌شده</dt>
                <dd>{toFaDigits(data.rejected_count)} مورد (بررسی منبع)</dd>
              </div>
            )}
          </dl>

          {Array.from(groups.entries()).map(([key, blocks]) => (
            <section key={key} className="lb-section">
              <h3 className="lb-section-head">
                <span aria-hidden>{SECTION_ICONS[key] ?? "•"}</span>
                {SECTION_LABELS[key] ?? "بخش"}
                <span className="lb-section-count">{toFaDigits(blocks.length)}</span>
              </h3>
              {blocks.map((block, index) => (
                <div key={`${key}-${index}`} className="lb-item">
                  <LearningBlockRenderer blocks={[toRenderable(block)]} />
                  <div className="lb-item-foot">
                    {typeof block.metadata.citation === "string" && (
                      <span className="lb-citation">منبع: {block.metadata.citation}</span>
                    )}
                    {(block.type === "text_markdown" || block.type === "callout_tip") && (
                      <AudioButton text={block.content} bookId={data.book_id} label="پخش" />
                    )}
                  </div>
                </div>
              ))}
            </section>
          ))}

          {data.blocks.length === 0 && (
            <p className="lb-empty">
              <CircleAlert size={16} /> برای این فصل محتوای معتبری ساخته نشد.
            </p>
          )}
        </article>
      )}
    </div>
  );
}
