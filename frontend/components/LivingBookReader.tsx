"use client";

import { useCallback, useMemo, useState } from "react";
import { ArrowRight, Check, ChevronLeft, ChevronRight, RefreshCw, RotateCcw, X } from "lucide-react";
import LearningBlockRenderer from "@/components/LearningBlockRenderer";
import AudioButton from "@/components/AudioButton";
import { toFaDigits, type LivingBookBlock, type LivingBookPayload } from "@/lib/phase6";

type TabKey = "summary" | "flashcards" | "quiz";

const TABS: { key: TabKey; label: string }[] = [
  { key: "summary", label: "خلاصه" },
  { key: "flashcards", label: "فلش‌کارت" },
  { key: "quiz", label: "آزمون" },
];

const CHOICE_KEYS = ["A", "B", "C", "D"];

/** Read the backend's lettered options (`choices`, `correct_option`) for one quiz item. */
function quizOptions(block: LivingBookBlock): { options: Record<string, string>; correct: string } {
  const choices = (block.metadata.choices ?? {}) as Record<string, unknown>;
  const correct = String(block.metadata.correct_option ?? "").toUpperCase();
  return {
    options: Object.fromEntries(CHOICE_KEYS.map((key) => [key, String(choices[key] ?? "")])),
    // An unmatched key means a malformed item can never be scored as correct.
    correct: CHOICE_KEYS.includes(correct) ? correct : "",
  };
}

function splitBlocks(blocks: LivingBookBlock[]) {
  return {
    concepts: blocks.filter((b) => b.type === "text_markdown"),
    callouts: blocks.filter((b) => b.type === "callout_tip"),
    diagrams: blocks.filter((b) => b.type === "diagram_mermaid"),
    flashcards: blocks.filter((b) => b.type === "flashcard_item"),
    quiz: blocks.filter((b) => b.type === "quiz_item"),
  };
}

function citationOf(block: LivingBookBlock): string | null {
  const citation = block.metadata.citation;
  return typeof citation === "string" && citation.trim() ? citation : null;
}

/**
 * Chapter reader: one real chapter with three tabs.
 *
 * The chapter payload is fetched once by the page and handed in, so switching tabs
 * never re-runs generation or refetches. Tabs keep their own progress; when the
 * page loads a different chapter it remounts this component with a new `key`, which
 * is what resets the quiz progress.
 */
export default function LivingBookReader({
  data,
  onBack,
}: {
  data: LivingBookPayload;
  onBack: () => void;
}) {
  const [tab, setTab] = useState<TabKey>("summary");
  const parts = useMemo(() => splitBlocks(data.blocks), [data.blocks]);

  const counts: Record<TabKey, number> = {
    summary: parts.concepts.length + parts.callouts.length + parts.diagrams.length,
    flashcards: parts.flashcards.length,
    quiz: parts.quiz.length,
  };

  return (
    <article className="lb-panel lb-reader" aria-label="کتاب زنده">
      <header className="lb-reader-head">
        <div>
          <span className="lb-eyebrow">{data.book_title}</span>
          <h2>
            فصل {toFaDigits(data.chapter_number)} · {data.chapter_title}
          </h2>
        </div>
        <button type="button" className="lb-back" onClick={onBack}>
          <ArrowRight size={15} aria-hidden />
          <span>انتخاب فصل</span>
        </button>
      </header>

      <div className="lb-tabs" role="tablist" aria-label="بخش‌های فصل">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            id={`lb-tab-${item.key}`}
            aria-selected={tab === item.key}
            aria-controls={`lb-panel-${item.key}`}
            tabIndex={tab === item.key ? 0 : -1}
            className={`lb-tab ${tab === item.key ? "active" : ""}`}
            onClick={() => setTab(item.key)}
            onKeyDown={(event) => {
              // Roving arrow-key navigation, right-to-left aware.
              const index = TABS.findIndex((t) => t.key === item.key);
              if (event.key === "ArrowLeft") {
                const next = TABS[(index + 1) % TABS.length];
                setTab(next.key);
                document.getElementById(`lb-tab-${next.key}`)?.focus();
                event.preventDefault();
              } else if (event.key === "ArrowRight") {
                const prev = TABS[(index - 1 + TABS.length) % TABS.length];
                setTab(prev.key);
                document.getElementById(`lb-tab-${prev.key}`)?.focus();
                event.preventDefault();
              }
            }}
          >
            <span>{item.label}</span>
            <small>{toFaDigits(counts[item.key])}</small>
          </button>
        ))}
      </div>

      {/* All three panels stay mounted and only the active one is visible: that is
          what keeps «کارت ۳ از ۸» and the quiz's answered questions alive when the
          student switches tabs, without refetching anything. */}
      {TABS.map((item) => (
        <div
          key={item.key}
          role="tabpanel"
          id={`lb-panel-${item.key}`}
          aria-labelledby={`lb-tab-${item.key}`}
          className="lb-tabpanel"
          tabIndex={0}
          hidden={tab !== item.key}
        >
          {item.key === "summary" && (
            <SummaryTab parts={parts} printedPages={data.printed_pages} bookId={data.book_id} />
          )}
          {item.key === "flashcards" && <FlashcardTab cards={parts.flashcards} />}
          {item.key === "quiz" && <QuizTab questions={parts.quiz} />}
        </div>
      ))}
    </article>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 1 — summary                                                            */
/* -------------------------------------------------------------------------- */

function SummaryTab({
  parts,
  printedPages,
  bookId,
}: {
  parts: ReturnType<typeof splitBlocks>;
  printedPages: number[];
  bookId: number;
}) {
  const empty = parts.concepts.length === 0 && parts.callouts.length === 0 && parts.diagrams.length === 0;

  if (empty) {
    return (
      <div className="lb-empty">
        <b>برای این فصل خلاصه‌ای ساخته نشد</b>
        <span>مفاهیم، نکته‌ها و نمودارهای معتبر همین فصل اینجا نمایش داده می‌شوند.</span>
      </div>
    );
  }

  return (
    <div className="lb-stack">
      {parts.concepts.length > 0 && (
        <section className="lb-section">
          <h3 className="lb-section-head">مفاهیم کلیدی</h3>
          {parts.concepts.map((block, index) => (
            <article key={`concept-${index}`} className="lb-item">
              <div className="lb-prose">
                <LearningBlockRenderer blocks={[block]} />
              </div>
              <div className="lb-item-foot">
                {citationOf(block) && <span className="lb-citation">{citationOf(block)}</span>}
                <AudioButton text={block.content} bookId={bookId} label="پخش" />
              </div>
            </article>
          ))}
        </section>
      )}

      {parts.callouts.length > 0 && (
        <section className="lb-section">
          <h3 className="lb-section-head">نکته‌ها و هشدارها</h3>
          {parts.callouts.map((block, index) => (
            <article key={`callout-${index}`} className={`lb-item lb-item-tip tone-${String(block.metadata.tone ?? "tip")}`}>
              <div className="lb-prose">
                <LearningBlockRenderer blocks={[block]} />
              </div>
              <div className="lb-item-foot">
                {citationOf(block) && <span className="lb-citation">{citationOf(block)}</span>}
                <AudioButton text={block.content} bookId={bookId} label="پخش" />
              </div>
            </article>
          ))}
        </section>
      )}

      {parts.diagrams.length > 0 && (
        <section className="lb-section">
          <h3 className="lb-section-head">نمودارها</h3>
          {parts.diagrams.map((block, index) => (
            <article key={`diagram-${index}`} className="lb-item">
              {typeof block.metadata.title === "string" && block.metadata.title && (
                <p className="lb-diagram-title">{block.metadata.title}</p>
              )}
              <div className="lb-prose">
                <LearningBlockRenderer blocks={[block]} />
              </div>
              {citationOf(block) && <p className="lb-citation">{citationOf(block)}</p>}
            </article>
          ))}
        </section>
      )}

      <p className="lb-prose-note">
        صفحه‌های چاپی این فصل: {printedPages.length > 0 ? printedPages.map((n) => toFaDigits(n)).join("، ") : "—"}
      </p>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 2 — flashcards                                                         */
/* -------------------------------------------------------------------------- */

function FlashcardTab({ cards }: { cards: LivingBookBlock[] }) {
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);

  const goTo = useCallback((next: number) => {
    setIndex(next);
    // A fresh card always starts with its answer hidden.
    setRevealed(false);
  }, []);

  if (cards.length === 0) {
    return (
      <div className="lb-empty">
        <b>فلش‌کارتی برای این فصل ساخته نشد</b>
        <span>هر فلش‌کارت باید به صفحه‌ای از همین فصل ارجاع بدهد؛ اگر نداشته باشد نمایش داده نمی‌شود.</span>
      </div>
    );
  }

  const card = cards[index];
  const back = typeof card.metadata.back === "string" ? card.metadata.back : "";
  const citation = citationOf(card);

  return (
    <div className="lb-stack">
      <div className="lb-card-counter">
        <span>
          کارت {toFaDigits(index + 1)} از {toFaDigits(cards.length)}
        </span>
        <span className="lb-progress-track" aria-hidden>
          <span style={{ width: `${((index + 1) / cards.length) * 100}%` }} />
        </span>
      </div>

      <div className="lb-flashcard">
        <div className="lb-flashcard-body" aria-live="polite">
          <span className="lb-flashcard-label">سؤال</span>
          <p className="lb-flashcard-question">{card.content}</p>
          {revealed && (
            <div className="lb-flashcard-answer">
              <span className="lb-flashcard-label">پاسخ</span>
              <p>{back}</p>
            </div>
          )}
        </div>
        <div className="lb-flashcard-foot">
          {citation && <span className="lb-citation">{citation}</span>}
          <button
            type="button"
            className={revealed ? "lb-secondary" : "lb-cta lb-cta-sm"}
            onClick={() => setRevealed((current) => !current)}
            aria-expanded={revealed}
          >
            {revealed ? "بازگشت به سؤال" : "نمایش پاسخ"}
          </button>
        </div>
      </div>

      <div className="lb-pager">
        <button
          type="button"
          className="lb-secondary"
          onClick={() => goTo(index - 1)}
          disabled={index === 0}
        >
          <ChevronRight size={15} aria-hidden /> قبلی
        </button>
        <button
          type="button"
          className="lb-secondary"
          onClick={() => goTo(index + 1)}
          disabled={index >= cards.length - 1}
        >
          بعدی <ChevronLeft size={15} aria-hidden />
        </button>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 3 — quiz                                                               */
/* -------------------------------------------------------------------------- */

type QuizState = {
  index: number;
  selected: string | null;
  submitted: boolean;
  correctCount: number;
  finished: boolean;
};

const emptyQuiz: QuizState = { index: 0, selected: null, submitted: false, correctCount: 0, finished: false };

function QuizTab({ questions }: { questions: LivingBookBlock[] }) {
  const [state, setState] = useState<QuizState>(emptyQuiz);

  if (questions.length === 0) {
    return (
      <div className="lb-empty">
        <b>سؤالی برای این فصل تأیید نشد</b>
        <span>فقط سؤال‌هایی نمایش داده می‌شوند که اعتبارسنجی و به صفحهٔ همین فصل ارجاع داده شده باشند.</span>
      </div>
    );
  }

  if (state.finished) {
    return (
      <div className="lb-stack">
        <div className="lb-quiz-result" role="status">
          <span className="lb-quiz-score">
            {toFaDigits(state.correctCount)} از {toFaDigits(questions.length)}
          </span>
          <b>پاسخ درست</b>
          <p>پیشرفت این فصل تا انتخاب فصل تازه ذخیره می‌ماند.</p>
        </div>
        <div className="lb-pager">
          <button type="button" className="lb-cta lb-cta-sm" onClick={() => setState(emptyQuiz)}>
            <RotateCcw size={15} aria-hidden /> شروع دوباره
          </button>
        </div>
      </div>
    );
  }

  const question = questions[state.index];
  const { options, correct } = quizOptions(question);
  const isCorrect = state.submitted && state.selected === correct;

  return (
    <div className="lb-stack">
      <div className="lb-card-counter">
        <span>
          سؤال {toFaDigits(state.index + 1)} از {toFaDigits(questions.length)}
        </span>
        <span className="lb-progress-track" aria-hidden>
          <span style={{ width: `${((state.index + 1) / questions.length) * 100}%` }} />
        </span>
      </div>

      <fieldset className="lb-quiz" disabled={state.submitted}>
        <legend className="lb-flashcard-question">{question.content}</legend>
        <div className="lb-quiz-options">
          {CHOICE_KEYS.map((key) => {
            const text = options[key];
            if (!text) return null;
            const checked = state.selected === key;
            const showCorrect = state.submitted && key === correct;
            const showWrong = state.submitted && checked && key !== correct;
            return (
              <label
                key={key}
                className={`lb-option ${checked ? "selected" : ""} ${showCorrect ? "correct" : ""} ${
                  showWrong ? "wrong" : ""
                }`}
              >
                <input
                  type="radio"
                  name={`lb-quiz-${state.index}`}
                  value={key}
                  checked={checked}
                  onChange={() => setState((current) => ({ ...current, selected: key }))}
                />
                <span className="lb-option-key">{key}</span>
                <span className="lb-option-text">{text}</span>
                {showCorrect && (
                  <span className="lb-option-flag ok">
                    <Check size={13} aria-hidden /> پاسخ درست
                  </span>
                )}
                {showWrong && (
                  <span className="lb-option-flag bad">
                    <X size={13} aria-hidden /> انتخاب تو
                  </span>
                )}
              </label>
            );
          })}
        </div>
      </fieldset>

      {state.submitted && (
        <div className={`lb-quiz-feedback ${isCorrect ? "ok" : "bad"}`} role="status">
          <b>
            {isCorrect ? (
              <>
                <Check size={15} aria-hidden /> درست بود
              </>
            ) : (
              <>
                <X size={15} aria-hidden /> درست نبود
              </>
            )}
          </b>
          {typeof question.metadata.explanation === "string" && question.metadata.explanation && (
            <p>{question.metadata.explanation}</p>
          )}
          {citationOf(question) && <span className="lb-citation">{citationOf(question)}</span>}
        </div>
      )}

      <div className="lb-pager">
        {citationOf(question) && !state.submitted ? (
          <span className="lb-citation">{citationOf(question)}</span>
        ) : (
          <span />
        )}
        {!state.submitted ? (
          <button
            type="button"
            className="lb-cta lb-cta-sm"
            disabled={!state.selected}
            onClick={() =>
              setState((current) => ({
                ...current,
                submitted: true,
                correctCount: current.correctCount + (current.selected === correct ? 1 : 0),
              }))
            }
          >
            ثبت پاسخ
          </button>
        ) : state.index + 1 >= questions.length ? (
          <button
            type="button"
            className="lb-cta lb-cta-sm"
            onClick={() => setState((current) => ({ ...current, finished: true }))}
          >
            پایان آزمون
          </button>
        ) : (
          <button
            type="button"
            className="lb-cta lb-cta-sm"
            onClick={() =>
              setState((current) => ({
                ...current,
                index: current.index + 1,
                selected: null,
                submitted: false,
              }))
            }
          >
            سؤال بعد <ChevronLeft size={15} aria-hidden />
          </button>
        )}
      </div>

      <p className="lb-prose-note">
        <RefreshCw size={12} aria-hidden /> پاسخ‌های درست تا اینجا: {toFaDigits(state.correctCount)}
      </p>
    </div>
  );
}
