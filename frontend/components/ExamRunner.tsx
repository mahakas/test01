"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ClipboardList,
  Clock3,
  Layers,
  LoaderCircle,
  RefreshCw,
  Send,
  ShieldAlert,
} from "lucide-react";
import MathContent from "@/components/MathContent";
import type {  Exam,
  ExamAnswerValue,
  ExamQuestion,
  ExamQuestionType,
  ExamReport,
} from "@/lib/types";
import { buttonClass } from "@/components/ui";

type Props = {
  exam: Exam;
  authHeaders?: Record<string, string>;
  onExit: () => void;
  /** Opens the new-exam setup in the classroom after the report; optional for reuse. */
  onStartNewExam?: () => void;
};

export const QUESTION_TYPE_LABELS: Record<ExamQuestionType, string> = {
  mcq: "چهارگزینه‌ای",
  short_answer: "کوتاه‌پاسخ",
  essay: "تشریحی",
  fill_blank: "جای‌خالی",
  matching: "تطبیقی",
};

function resolveQuestionType(q: ExamQuestion | undefined): ExamQuestionType {
  return q?.question_type ?? "mcq";
}

function isAnswered(q: ExamQuestion, value: ExamAnswerValue | undefined): boolean {
  if (value === null || value === undefined) return false;
  const qtype = resolveQuestionType(q);
  if (qtype === "fill_blank") {
    return Array.isArray(value) && value.some((item) => String(item ?? "").trim().length > 0);
  }
  if (qtype === "matching") {
    return (
      typeof value === "object" &&
      !Array.isArray(value) &&
      Object.values(value).some((v) => String(v ?? "").trim().length > 0)
    );
  }
  return typeof value === "string" && value.trim().length > 0;
}

function countWords(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).filter(Boolean).length;
}

function formatTime(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60).toString().padStart(2, "0");
  const seconds = (totalSeconds % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function sourceLabel(source: ExamReport["by_question"][number]["source"]) {
  return (
    source.citation ??
    [source.book_title, source.chapter_title, source.printed_page_number && `صفحه ${source.printed_page_number}`]
      .filter(Boolean)
      .join(" · ")
  );
}

function parseUtcMs(isoTimestamp: string): number {
  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(isoTimestamp);
  return Date.parse(hasTimezone ? isoTimestamp : `${isoTimestamp}Z`);
}

function formatSubmittedAnswer(
  q: ExamQuestion | undefined,
  answer: ExamAnswerValue,
): string {
  if (answer === null || answer === undefined) return "بدون پاسخ";
  if (Array.isArray(answer)) {
    const cleaned = answer.map((v, i) => `(${i + 1}) ${String(v ?? "").trim() || "—"}`);
    return cleaned.join(" · ");
  }
  if (typeof answer === "object") {
    const leftMap = new Map((q?.left_items ?? []).map((x) => [x.id, x.text]));
    const rightMap = new Map((q?.right_items ?? []).map((x) => [x.id, x.text]));
    const entries = Object.entries(answer).filter(([, v]) => Boolean(v));
    if (!entries.length) return "بدون پاسخ";
    return entries
      .map(([l, r]) => `${leftMap.get(l) ?? l} ← ${rightMap.get(r) ?? r}`)
      .join(" | ");
  }
  return answer.trim() || "بدون پاسخ";
}

function examSubtitle(exam: Exam): string {
  const types = new Set(exam.questions.map((q) => resolveQuestionType(q)));
  if (types.size === 1 && types.has("mcq")) {
    return "آزمون چهارگزینه‌ای · پاسخ‌ها تا پایان آزمون پنهان‌اند";
  }
  const labels = Array.from(types).map((t) => QUESTION_TYPE_LABELS[t]).join("، ");
  return `آزمون جامع (${labels}) · کلید پاسخ تا ثبت نهایی در سرور محافظت می‌شود`;
}

export default function ExamRunner({ exam, authHeaders, onExit, onStartNewExam }: Props) {
  const [answers, setAnswers] = useState<Record<string, ExamAnswerValue>>(() => {
    const restored: Record<string, ExamAnswerValue> = {};
    for (const [key, value] of Object.entries(exam.submitted_answers ?? {})) {
      if (value !== null && value !== undefined) restored[key] = value;
    }
    return restored;
  });
  const [index, setIndex] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(() =>
    Math.max(0, Math.ceil((parseUtcMs(exam.expires_at) - Date.now()) / 1000))
  );
  const [report, setReport] = useState<ExamReport | null>(() =>
    exam.status === "submitted" && exam.report_card ? exam.report_card : null
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sent = useRef(exam.status === "submitted" && Boolean(exam.report_card));
  const autoSubmitted = useRef(false);
  const question = exam.questions[index];
  const qType = resolveQuestionType(question);
  const answeredCount = useMemo(
    () => exam.questions.filter((q) => isAnswered(q, answers[q.id])).length,
    [answers, exam.questions]
  );
  const progress = useMemo(
    () => (exam.questions.length ? ((index + 1) / exam.questions.length) * 100 : 0),
    [index, exam.questions.length]
  );

  useEffect(() => {
    if (report) return;
    const timer = window.setInterval(() => {
      setSecondsLeft(Math.max(0, Math.ceil((parseUtcMs(exam.expires_at) - Date.now()) / 1000)));
    }, 500);
    return () => window.clearInterval(timer);
  }, [exam.expires_at, report]);

  const submit = useCallback(async () => {
    if (sent.current || report) return;
    sent.current = true;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`/api/v1/exams/${exam.id}/submit`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(authHeaders ?? {}),
        },
        body: JSON.stringify({ answers }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "ثبت پاسخ‌ها انجام نشد.");
      setReport(payload.report_card as ExamReport);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در ارتباط با سرور");
      sent.current = false;
    } finally {
      setBusy(false);
    }
  }, [answers, authHeaders, exam.id, report]);

  useEffect(() => {
    if (secondsLeft === 0 && !report && !sent.current && !autoSubmitted.current) {
      autoSubmitted.current = true;
      void submit();
    }
  }, [secondsLeft, report, submit]);

  const setQuestionAnswer = (value: ExamAnswerValue) => {
    if (!question || report || busy) return;
    setAnswers((previous) => ({ ...previous, [question.id]: value }));
  };

  const setBlankAnswer = (blankIdx: number, count: number, text: string) => {
    if (!question || report || busy) return;
    setAnswers((previous) => {
      const prevArr = Array.isArray(previous[question.id])
        ? [...(previous[question.id] as string[])]
        : Array.from({ length: count }, () => "");
      while (prevArr.length < count) prevArr.push("");
      prevArr[blankIdx] = text;
      return { ...previous, [question.id]: prevArr };
    });
  };

  const setMatchingAnswer = (leftId: string, rightId: string) => {
    if (!question || report || busy) return;
    setAnswers((previous) => {
      const raw = previous[question.id];
      const nextMap: Record<string, string> =
        raw && typeof raw === "object" && !Array.isArray(raw) ? { ...raw } : {};
      if (rightId) nextMap[leftId] = rightId;
      else delete nextMap[leftId];
      return { ...previous, [question.id]: nextMap };
    });
  };

  if (report) {
    const reviewSourcePage =
      report.by_question.find((item) => !item.correct)?.source?.pdf_page_index ?? null;
    const partialCount = report.partial_count ?? 0;
    const flaggedCount = report.injection_flagged_count ?? 0;
    return (
      <main className="exam-page" dir="rtl">
        <header className="exam-topbar">
          <div className="brand-mark small-mark">د</div>
          <div>
            <b>کارنامهٔ آزمون</b>
            <span>{exam.title}</span>
          </div>
          <button className={buttonClass("quiet")} onClick={onExit}>بازگشت به کلاس</button>
        </header>
        <section className="report-wrap">
          <div className="report-hero">
            <div className="report-score">
              <strong>{report.score}</strong>
              <span>{report.scale === "percent" ? "درصد" : "از ۲۰"}</span>
            </div>
            <div>
              <span className="eyebrow">آزمون تمام شد</span>
              <h1>{report.correct} پاسخ درست از {report.total_questions} سؤال</h1>
              <p>
                {report.earned_points !== undefined && report.total_points !== undefined
                  ? `امتیاز کسب‌شده: ${report.earned_points} از ${report.total_points}. `
                  : ""}
                هر پاسخ ناقص یا اشتباه را با روبریک و منبع کتاب مرور کن.
              </p>
            </div>
          </div>
          <div className="report-stats">
            <div><b>{report.correct}</b><span>درست</span></div>
            {partialCount > 0 ? <div><b>{partialCount}</b><span>نمرهٔ جزئی</span></div> : null}
            <div><b>{report.wrong}</b><span>غلط</span></div>
            <div><b>{report.unanswered}</b><span>بی‌پاسخ</span></div>
          </div>
          {flaggedCount > 0 ? (
            <div
              role="alert"
              style={{
                display: "flex",
                gap: 8,
                alignItems: "center",
                padding: "10px 14px",
                margin: "12px 18px 0",
                borderRadius: 12,
                background: "rgba(220, 38, 38, 0.10)",
                color: "var(--color-danger)",
                fontSize: 13,
              }}
            >
              <ShieldAlert size={16} />
              <span>
                سپر ضدتزریق در {flaggedCount} پاسخ تشریحی/کوتاه‌پاسخ دستورالعمل غیرمجاز شناسایی کرد و امتیاز آن کنترل شد.
              </span>
            </div>
          ) : null}
          <div className="report-actions" style={{ display: "flex", gap: 10, flexWrap: "wrap", marginInlineStart: 18 }}>
            {report.wrong > 0 || report.unanswered > 0 || partialCount > 0 ? (
              <Link className={buttonClass("primary")} href="/app/mistakes" style={{ display: "inline-flex", gap: 6, alignItems: "center", textDecoration: "none" }}>
                <ClipboardList size={16} /> مرور اشتباهات در بانک اشتباهات
              </Link>
            ) : null}
            {onStartNewExam ? (
              <button className={buttonClass("outline")} onClick={onStartNewExam} style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                <RefreshCw size={16} /> تمرین دوباره
              </button>
            ) : null}
            <Link
              className={buttonClass("outline")}
              href={
                reviewSourcePage != null
                  ? `/app/study/${exam.book_id}?page=${reviewSourcePage}`
                  : `/app/study/${exam.book_id}`
              }
              style={{ display: "inline-flex", gap: 6, alignItems: "center", textDecoration: "none" }}
            >
              <BookOpen size={16} /> منبع کتاب
            </Link>
            <Link className="text-button" href="/app/mastery" style={{ display: "inline-flex", gap: 6, alignItems: "center", textDecoration: "none" }}>
              <Layers size={16} /> شواهد تسلط (BKT)
            </Link>
          </div>
          <div className="review-list">
            <h2>مرور پاسخ‌ها</h2>
            {report.by_question.map((item, itemIndex) => {
              const qObj = exam.questions.find((q) => q.id === item.id);
              const itemType: ExamQuestionType = item.question_type ?? resolveQuestionType(qObj);
              const isPartial = Boolean(item.partial && !item.correct);
              const expectedText =
                itemType === "mcq"
                  ? item.correct_option
                  : item.expected_display || item.model_answer || item.correct_option;
              return (
                <article
                  className={`review-card ${item.correct ? "is-correct" : "is-wrong"}`}
                  key={item.id}
                >
                  <div className="review-title">
                    <span className="question-number">{itemIndex + 1}</span>
                    <b>
                      {item.correct
                        ? "پاسخ درست"
                        : isPartial
                          ? "نمرهٔ جزئی"
                          : "نیاز به مرور"}
                      {" · "}
                      <span style={{ fontWeight: 500, opacity: 0.85 }}>
                        {QUESTION_TYPE_LABELS[itemType]}
                      </span>
                    </b>
                    <span>
                      {item.earned_points !== undefined && item.max_points !== undefined
                        ? `امتیاز: ${item.earned_points}/${item.max_points}`
                        : null}
                      {itemType === "mcq"
                        ? ` · پاسخ شما: ${String(item.answer ?? "بدون پاسخ")} · پاسخ درست: ${item.correct_option}`
                        : null}
                    </span>
                  </div>
                  {qObj?.prompt && (
                    <div className="review-prompt">
                      <MathContent content={qObj.prompt} inline />
                    </div>
                  )}
                  {itemType !== "mcq" && (
                    <div style={{ display: "grid", gap: 6, fontSize: 13, margin: "8px 0" }}>
                      <div>
                        <b>پاسخ شما:</b> {formatSubmittedAnswer(qObj, item.answer)}
                      </div>
                      {expectedText && (
                        <div>
                          <b>پاسخ معیار:</b> {expectedText}
                        </div>
                      )}
                      {item.feedback_fa && (
                        <div style={{ opacity: 0.9 }}>
                          <b>بازخورد مصحح:</b> {item.feedback_fa}
                        </div>
                      )}
                    </div>
                  )}
                  {item.injection_flagged && (
                    <div
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 6,
                        fontSize: 12,
                        padding: "3px 10px",
                        borderRadius: 999,
                        background: "color-mix(in srgb, var(--color-danger) 12%, transparent)",
                        color: "var(--color-danger)",
                        marginBottom: 8,
                      }}
                    >
                      <ShieldAlert size={13} />
                      سپر ضدتزریق فعال شد ({item.grading_source ?? "guard"})
                    </div>
                  )}
                  {item.criterion_scores && item.criterion_scores.length > 0 && (
                    <div
                      style={{
                        margin: "8px 0",
                        padding: 10,
                        borderRadius: 10,
                        background: "rgba(0,0,0,0.03)",
                        display: "grid",
                        gap: 6,
                        fontSize: 12,
                      }}
                    >
                      <b>ریز‌نمرهٔ روبریک:</b>
                      {item.criterion_scores.map((cs, ci) => (
                        <div
                          key={`${item.id}-c-${ci}`}
                          style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}
                        >
                          <span>
                            {cs.criterion}
                            {cs.note_fa ? ` — ${cs.note_fa}` : ""}
                          </span>
                          <b>
                            {cs.awarded} / {cs.max_points}
                          </b>
                        </div>
                      ))}
                    </div>
                  )}
                  {item.explanation ? <MathContent content={item.explanation} /> : null}
                  {sourceLabel(item.source) && <small>منبع: {sourceLabel(item.source)}</small>}
                </article>
              );
            })}
          </div>
        </section>
      </main>
    );
  }

  const currentAnswer = question ? answers[question.id] : undefined;
  const blankCount = Math.max(1, question?.blanks_count ?? 1);
  const blankValues = Array.isArray(currentAnswer)
    ? currentAnswer
    : Array.from({ length: blankCount }, () => "");
  const matchingValues: Record<string, string> =
    currentAnswer && typeof currentAnswer === "object" && !Array.isArray(currentAnswer)
      ? currentAnswer
      : {};
  const essayText = typeof currentAnswer === "string" ? currentAnswer : "";

  return (
    <main className="exam-page" dir="rtl">
      <header className="exam-topbar">
        <div className="brand-mark small-mark">د</div>
        <div>
          <b>{exam.title}</b>
          <span>{examSubtitle(exam)}</span>
        </div>
        <div className={`timer-pill ${secondsLeft < 60 ? "timer-warning" : ""}`}>
          <Clock3 size={17} />
          <span>{formatTime(secondsLeft)}</span>
        </div>
      </header>
      <section className="exam-layout">
        <aside className="exam-nav card-surface">
          <div className="exam-nav-head">
            <b>سؤال‌ها</b>
            <span>{answeredCount} از {exam.questions.length} پاسخ داده‌شده</span>
          </div>
          <div className="question-grid">
            {exam.questions.map((item, itemIndex) => (
              <button
                key={item.id}
                className={`question-jump ${index === itemIndex ? "current" : ""} ${
                  isAnswered(item, answers[item.id]) ? "answered" : ""
                }`}
                onClick={() => setIndex(itemIndex)}
                title={QUESTION_TYPE_LABELS[resolveQuestionType(item)]}
              >
                {itemIndex + 1}
              </button>
            ))}
          </div>
          <div className="exam-instructions">
            <b>یادآوری</b>
            <p>
              {exam.exam_type === "konkoor"
                ? "در حالت کنکور، پاسخ غلط نمرهٔ منفی دارد."
                : "نمرهٔ این آزمون با روبریک مصوب و سپر ضدتزریق از ۲۰ محاسبه می‌شود."}
            </p>
            <p>زمان آزمون با سرور کنترل می‌شود.</p>
          </div>
          <button
            className="text-button danger-text"
            onClick={() => {
              if (window.confirm("آزمون را همین حالا ثبت می‌کنی؟")) void submit();
            }}
          >
            اتمام و ثبت آزمون
          </button>
        </aside>

        <section className="exam-question card-surface">
          <div className="exam-progress">
            <span style={{ width: `${progress}%` }} />
          </div>
          <div className="exam-question-meta">
            <span style={{ display: "inline-flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <span>سؤال {index + 1} از {exam.questions.length}</span>
              <span
                style={{
                  fontSize: 11,
                  padding: "2px 9px",
                  borderRadius: 999,
                  background: "rgba(37,99,235,0.10)",
                  color: "#1d4ed8",
                  fontWeight: 600,
                }}
              >
                {QUESTION_TYPE_LABELS[qType]}
              </span>
            </span>
            <span>{question?.points ?? 1} نمره</span>
          </div>

          <h1>
            <MathContent content={question?.prompt ?? ""} inline />
          </h1>

          {qType === "mcq" && (
            <div className="choices-list">
              {(["A", "B", "C", "D"] as const).map((choice) => (
                <button
                  key={choice}
                  className={`choice-card ${currentAnswer === choice ? "selected" : ""}`}
                  onClick={() => setQuestionAnswer(choice)}
                >
                  <span className="choice-letter">{choice}</span>
                  <span className="choice-text">
                    <MathContent content={question?.choices?.[choice] ?? ""} inline />
                  </span>
                  {currentAnswer === choice && <Check size={18} className="choice-check" />}
                </button>
              ))}
            </div>
          )}

          {qType === "short_answer" && (
            <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
              <label htmlFor={`short-${question?.id}`} style={{ fontSize: 13, fontWeight: 600 }}>
                پاسخ کوتاه شما
              </label>
              <input
                id={`short-${question?.id}`}
                type="text"
                className="text-input"
                dir="auto"
                value={typeof currentAnswer === "string" ? currentAnswer : ""}
                onChange={(event) => setQuestionAnswer(event.target.value)}
                placeholder={question?.input_hint_fa ?? "پاسخ عددی یا یک عبارت کوتاه بنویسید…"}
                style={{
                  padding: "12px 14px",
                  borderRadius: 12,
                  border: "1px solid var(--border-color, rgba(0,0,0,0.16))",
                  background: "transparent",
                  fontSize: 15,
                }}
              />
              <small style={{ opacity: 0.72 }}>
                اعداد فارسی/انگلیسی، کسرها و نیم‌فاصله‌ها به‌صورت خودکار یکسان‌سازی می‌شوند.
              </small>
            </div>
          )}

          {qType === "essay" && (
            <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
              {question?.rubric_criteria && question.rubric_criteria.length > 0 && (
                <div
                  style={{
                    padding: "10px 12px",
                    borderRadius: 12,
                    background: "rgba(37,99,235,0.06)",
                    fontSize: 12,
                    display: "grid",
                    gap: 4,
                  }}
                >
                  <b>معیارهای بارم‌بندی (روبریک):</b>
                  {question.rubric_criteria.map((c, ci) => (
                    <div key={ci} style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                      <span>
                        • {c.criterion}
                        {c.description_fa ? ` (${c.description_fa})` : ""}
                      </span>
                      <b>{c.max_points} نمره</b>
                    </div>
                  ))}
                </div>
              )}
              <label htmlFor={`essay-${question?.id}`} style={{ fontSize: 13, fontWeight: 600 }}>
                پاسخ تشریحی
              </label>
              <textarea
                id={`essay-${question?.id}`}
                rows={7}
                dir="auto"
                value={essayText}
                onChange={(event) => setQuestionAnswer(event.target.value)}
                placeholder="استدلال، تعریف یا مراحل حل خود را به‌طور شفاف بنویسید…"
                style={{
                  padding: "12px 14px",
                  borderRadius: 12,
                  border: "1px solid var(--border-color, rgba(0,0,0,0.16))",
                  background: "transparent",
                  fontSize: 14,
                  lineHeight: 1.8,
                  resize: "vertical",
                }}
              />
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, opacity: 0.75 }}>
                <span>تعداد واژه: {countWords(essayText)}</span>
                {question?.min_words ? <span>پیشنهاد حداقل {question.min_words} واژه</span> : null}
              </div>
            </div>
          )}

          {qType === "fill_blank" && (
            <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
              {Array.from({ length: blankCount }).map((_, bIdx) => (
                <label
                  key={`blank-${question?.id}-${bIdx}`}
                  style={{ display: "grid", gap: 4, fontSize: 13, fontWeight: 600 }}
                >
                  <span>جای‌خالی شمارهٔ {bIdx + 1}</span>
                  <input
                    type="text"
                    dir="auto"
                    value={String(blankValues[bIdx] ?? "")}
                    onChange={(event) => setBlankAnswer(bIdx, blankCount, event.target.value)}
                    placeholder={`پاسخ جای‌خالی ${bIdx + 1}…`}
                    style={{
                      padding: "10px 14px",
                      borderRadius: 12,
                      border: "1px solid var(--border-color, rgba(0,0,0,0.16))",
                      background: "transparent",
                      fontSize: 14,
                    }}
                  />
                </label>
              ))}
            </div>
          )}

          {qType === "matching" && (
            <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
              {(question?.left_items ?? []).map((left, lIdx) => (
                <div
                  key={left.id}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(0, 1fr) minmax(180px, 1fr)",
                    gap: 10,
                    alignItems: "center",
                    padding: "10px 12px",
                    borderRadius: 12,
                    border: "1px solid var(--border-color, rgba(0,0,0,0.12))",
                  }}
                >
                  <div style={{ fontSize: 14, fontWeight: 500 }}>
                    {lIdx + 1}. <MathContent content={left.text} inline />
                  </div>
                  <select
                    aria-label={`تطبیق برای ${left.text}`}
                    value={matchingValues[left.id] ?? ""}
                    onChange={(event) => setMatchingAnswer(left.id, event.target.value)}
                    style={{
                      padding: "8px 10px",
                      borderRadius: 10,
                      border: "1px solid var(--border-color, rgba(0,0,0,0.18))",
                      background: "var(--surface-bg, transparent)",
                      fontSize: 13,
                    }}
                  >
                    <option value="">انتخاب گزینهٔ متناظر…</option>
                    {(question?.right_items ?? []).map((right) => (
                      <option key={right.id} value={right.id}>
                        {right.text}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          )}

          {error && (
            <div className="inline-error">
              <AlertCircle size={17} />
              {error}
            </div>
          )}
          <div className="exam-bottom-actions">
            <button
              className={buttonClass("outline")}
              disabled={index === 0 || busy}
              onClick={() => setIndex((value) => Math.max(0, value - 1))}
            >
              <ArrowRight size={17} /> قبلی
            </button>
            {index < exam.questions.length - 1 ? (
              <button
                className={buttonClass("primary")}
                disabled={busy}
                onClick={() => setIndex((value) => Math.min(exam.questions.length - 1, value + 1))}
              >
                سؤال بعدی <ArrowLeft size={17} />
              </button>
            ) : (
              <button
                className={buttonClass("primary")}
                disabled={busy}
                onClick={() => void submit()}
              >
                {busy ? <LoaderCircle className="spin" size={17} /> : <Send size={17} />} ثبت و دریافت کارنامه
              </button>
            )}
          </div>
        </section>
      </section>
    </main>
  );
}
