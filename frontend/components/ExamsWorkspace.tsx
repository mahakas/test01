"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/apiClient";
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Clock3,
  LoaderCircle,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import ExamRunner, { QUESTION_TYPE_LABELS } from "@/components/ExamRunner";
import { useAppContext, buildUserAuthHeaders } from "@/components/AppProvider";
import type { BookOption, Exam, ExamQuestionType, ExamSummary, ExamType } from "@/lib/types";
import { buttonClass } from "@/components/ui";

const ALL_TYPES: ExamQuestionType[] = [
  "mcq",
  "short_answer",
  "essay",
  "fill_blank",
  "matching",
];

const EXAM_MODE_LABELS: Record<ExamType, { title: string; hint: string }> = {
  mixed: { title: "ترکیبی جامع (از ۲۰)", hint: "ترکیبی از انواع سؤال‌های انتخابی با بارم‌بندی تشریحی" },
  descriptive: { title: "تشریحی و مفهومی (از ۲۰)", hint: "سؤال‌های تشریحی، کوتاه‌پاسخ و جای‌خالی با روبریک مصوب" },
  final: { title: "امتحان نهایی / نوبتی (از ۲۰)", hint: "ارزشیابی استاندارد بدون نمرهٔ منفی" },
  konkoor: { title: "تستی کنکوری (درصد)", hint: "چهارگزینه‌ای استاندارد با نمرهٔ منفی" },
};

const SOURCE_MODE_LABELS: Record<"auto" | "bank" | "ai", string> = {
  auto: "خودکار (اولویت بانک سؤال + تکمیل با هوش مصنوعی)",
  bank: "فقط بانک سؤال تأییدشدهٔ مدیر",
  ai: "فقط تولید هوشمند از متن کتاب درسی",
};

const DIFFICULTY_LABELS: Record<"mixed" | "easy" | "medium" | "hard", string> = {
  mixed: "ترکیبی",
  easy: "آسان",
  medium: "متوسط",
  hard: "دشوار",
};

export default function ExamsWorkspace() {
  const { user, token, openLoginModal, authFetch } = useAppContext();
  const authHeaders = useMemo(() => buildUserAuthHeaders(token), [token]);

  const [books, setBooks] = useState<BookOption[]>([]);
  const [exams, setExams] = useState<ExamSummary[]>([]);
  const [activeExam, setActiveExam] = useState<Exam | null>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [error, setError] = useState("");

  // Builder state
  const [selectedBookId, setSelectedBookId] = useState<string>("");
  const [examType, setExamType] = useState<ExamType>("mixed");
  const [selectedTypes, setSelectedTypes] = useState<ExamQuestionType[]>([
    "mcq",
    "short_answer",
    "essay",
    "fill_blank",
    "matching",
  ]);
  const [sourceMode, setSourceMode] = useState<"auto" | "bank" | "ai">("auto");
  const [difficulty, setDifficulty] = useState<"mixed" | "easy" | "medium" | "hard">("mixed");
  const [questionCount, setQuestionCount] = useState<number>(5);
  const [timeLimitMinutes, setTimeLimitMinutes] = useState<number>(20);
  const [chapterTitle, setChapterTitle] = useState<string>("");

  const selectedBook = useMemo(
    () => books.find((b) => String(b.id) === selectedBookId) ?? null,
    [books, selectedBookId]
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const applyBooks = (bData: unknown) => {
        const items: BookOption[] = Array.isArray(bData)
          ? (bData as BookOption[])
          : ((bData as { items?: BookOption[]; books?: BookOption[] }).items ??
            (bData as { books?: BookOption[] }).books ??
            []);
        setBooks(items);
        setSelectedBookId((prev) => (prev ? prev : items[0] ? String(items[0].id) : ""));
      };
      if (token || user) {
        // Signed-in: the textbook list comes from the student's academic profile
        // (grade/branch/field/year) instead of the generic public catalog.
        type AcademicProfileInfo = {
          exists?: boolean;
          grade_number?: number | null;
          branch_code?: string | null;
          field_code?: string | null;
          academic_year_code?: string | null;
        };
        let profile: AcademicProfileInfo | null = null;
        try {
          const res = await authFetch("/api/v1/account/academic-profile");
          const payload = (await res.json().catch(() => null)) as {
            profile?: AcademicProfileInfo;
          } | null;
          profile = res.ok ? (payload?.profile ?? null) : null;
        } catch {
          profile = null;
        }
        if (profile?.exists && profile.grade_number !== null && profile.grade_number !== undefined) {
          const params = new URLSearchParams();
          params.set("grade_number", String(profile.grade_number));
          if (profile.branch_code) params.set("branch_code", profile.branch_code);
          if (profile.field_code) params.set("field_code", profile.field_code);
          if (profile.academic_year_code) params.set("academic_year_code", profile.academic_year_code);
          try {
            const bData = await api.get<unknown>(`/api/v1/curriculum/books?${params.toString()}`, {
              headers: authHeaders,
            });
            applyBooks(bData);
          } catch (e) {
            // preserved: silent on non-ok; network errors reach the outer catch
            if (!(e instanceof ApiError) || e.kind === "network") throw e;
          }
        } else {
          // Incomplete profile: no book request until the student sets their grade.
          setBooks([]);
        }
        try {
          const eData = await api.get<unknown>("/api/v1/exams?limit=30", { headers: authHeaders });
          setExams(Array.isArray(eData) ? (eData as ExamSummary[]) : ((eData as { items?: ExamSummary[] }).items ?? []));
        } catch (e) {
          if (!(e instanceof ApiError) || e.kind === "network") throw e;
        }
      } else {
        // Anonymous visitors keep the public catalog.
        try {
          const bData = await api.get<unknown>("/api/v1/books", { headers: authHeaders });
          applyBooks(bData);
        } catch (e) {
          if (!(e instanceof ApiError) || e.kind === "network") throw e;
        }
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در بارگذاری آزمون‌ها");
    } finally {
      setLoading(false);
    }
  }, [authFetch, authHeaders, token, user]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadData();
    });
    return () => {
      cancelled = true;
    };
  }, [loadData]);

  const handleModeChange = (nextMode: ExamType) => {
    setExamType(nextMode);
    if (nextMode === "konkoor") {
      setSelectedTypes(["mcq"]);
    } else if (nextMode === "descriptive") {
      setSelectedTypes(["short_answer", "essay", "fill_blank"]);
    } else if (nextMode === "mixed") {
      setSelectedTypes([...ALL_TYPES]);
    }
  };

  const toggleType = (qtype: ExamQuestionType) => {
    if (examType === "konkoor") return;
    setSelectedTypes((prev) => {
      if (prev.includes(qtype)) {
        return prev.length > 1 ? prev.filter((t) => t !== qtype) : prev;
      }
      return [...prev, qtype];
    });
  };

  const handleCreateExam = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!user && !token) {
      openLoginModal("برای ساخت آزمون جدید، ابتدا وارد حساب خود شوید.");
      return;
    }
    if (!selectedBook) {
      setError("لطفاً ابتدا یک کتاب درسی انتخاب کنید.");
      return;
    }
    setCreating(true);
    setError("");
    try {
      const payload = await api.post("/api/v1/exams", {
        grade_number: selectedBook.grade_number,
        major_code: selectedBook.major_code || null,
        branch_code: selectedBook.branch_code || null,
        book_id: selectedBook.id,
        question_count: questionCount,
        time_limit_minutes: timeLimitMinutes,
        exam_type: examType,
        question_types: examType === "konkoor" ? ["mcq"] : selectedTypes,
        difficulty,
        source_mode: sourceMode,
        chapter_title: chapterTitle.trim() || null,
      }, {
        headers: authHeaders,
        fallbackMessage: "ساخت آزمون انجام نشد.",
      });
      setActiveExam(payload as Exam);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در ساخت آزمون");
    } finally {
      setCreating(false);
    }
  };

  const openExistingExam = async (examId: string) => {
    setOpeningId(examId);
    setError("");
    try {
      const payload = await api.get(`/api/v1/exams/${examId}`, {
        headers: authHeaders,
        fallbackMessage: "باز کردن آزمون ممکن نشد.",
      });
      setActiveExam(payload as Exam);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در دریافت آزمون");
    } finally {
      setOpeningId(null);
    }
  };

  if (activeExam) {
    return (
      <ExamRunner
        exam={activeExam}
        authHeaders={authHeaders}
        onExit={() => {
          setActiveExam(null);
          void loadData();
        }}
        onStartNewExam={() => {
          setActiveExam(null);
          void loadData();
        }}
      />
    );
  }

  return (
    <div style={{ display: "grid", gap: 18 }} dir="rtl">
      <section className="glass-panel" style={{ padding: 20, display: "grid", gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div>
            <h2 style={{ margin: 0, fontSize: 18, display: "flex", gap: 8, alignItems: "center" }}>
              <ClipboardCheck size={20} /> ساخت آزمون جامع ۵‌نوعی
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 13, opacity: 0.8 }}>
              پشتیبانی از چهارگزینه‌ای، کوتاه‌پاسخ، تشریحی با روبریک هوشمند، جای‌خالی و تطبیقی با سپر ضدتزریق و ثبت خودکار در BKT.
            </p>
          </div>
          <span
            style={{
              display: "inline-flex",
              gap: 6,
              alignItems: "center",
              fontSize: 12,
              padding: "4px 10px",
              borderRadius: 999,
              background: "color-mix(in srgb, var(--success) 10%, transparent)",
              color: "var(--color-success)",
              fontWeight: 600,
            }}
          >
            <ShieldCheck size={14} /> کلید پاسخ سمت سرور محافظت می‌شود
          </span>
        </div>

        <form onSubmit={(e) => void handleCreateExam(e)} style={{ display: "grid", gap: 14 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 12 }}>
            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>کتاب درسی</span>
              <select
                value={selectedBookId}
                onChange={(e) => setSelectedBookId(e.target.value)}
                required
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              >
                {books.length === 0 ? <option value="">کتابی یافت نشد</option> : null}
                {books.map((book) => (
                  <option key={book.id} value={String(book.id)}>
                    {book.title} (پایه {book.grade_number})
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>نوع آزمون</span>
              <select
                value={examType}
                onChange={(e) => handleModeChange(e.target.value as ExamType)}
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              >
                {(Object.keys(EXAM_MODE_LABELS) as ExamType[]).map((mode) => (
                  <option key={mode} value={mode}>
                    {EXAM_MODE_LABELS[mode].title}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>منبع طرح سؤال</span>
              <select
                value={sourceMode}
                onChange={(e) => setSourceMode(e.target.value as "auto" | "bank" | "ai")}
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              >
                {(Object.keys(SOURCE_MODE_LABELS) as Array<"auto" | "bank" | "ai">).map((m) => (
                  <option key={m} value={m}>
                    {SOURCE_MODE_LABELS[m]}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>سطح دشواری</span>
              <select
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value as "mixed" | "easy" | "medium" | "hard")}
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              >
                {(Object.keys(DIFFICULTY_LABELS) as Array<"mixed" | "easy" | "medium" | "hard">).map((d) => (
                  <option key={d} value={d}>
                    {DIFFICULTY_LABELS[d]}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>تعداد سؤال (۳ تا ۲۰)</span>
              <input
                type="number"
                min={3}
                max={20}
                value={questionCount}
                onChange={(e) => setQuestionCount(Math.max(3, Math.min(20, Number(e.target.value) || 5)))}
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              />
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>مدت آزمون (دقیقه)</span>
              <input
                type="number"
                min={5}
                max={120}
                value={timeLimitMinutes}
                onChange={(e) => setTimeLimitMinutes(Math.max(5, Math.min(120, Number(e.target.value) || 20)))}
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              />
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
              <span>فصل (اختیاری)</span>
              <input
                type="text"
                value={chapterTitle}
                onChange={(e) => setChapterTitle(e.target.value)}
                placeholder="مثلاً حرکت بر خط راست"
                style={{ padding: "8px 10px", borderRadius: 10, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)" }}
              />
            </label>
          </div>

          <div style={{ display: "grid", gap: 6 }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>انواع سؤال‌های آزمون:</span>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {ALL_TYPES.map((qtype) => {
                const active = examType === "konkoor" ? qtype === "mcq" : selectedTypes.includes(qtype);
                return (
                  <button
                    key={qtype}
                    type="button"
                    disabled={examType === "konkoor"}
                    onClick={() => toggleType(qtype)}
                    aria-pressed={active}
                    style={{
                      padding: "6px 12px",
                      borderRadius: 999,
                      border: active ? "1.5px solid var(--teal)" : "1px solid var(--line-strong)",
                      background: active ? "color-mix(in srgb, var(--teal) 12%, transparent)" : "transparent",
                      color: active ? "var(--teal-dark)" : "inherit",
                      fontSize: 12.5,
                      fontWeight: active ? 600 : 400,
                      cursor: examType === "konkoor" ? "not-allowed" : "pointer",
                    }}
                  >
                    {QUESTION_TYPE_LABELS[qtype]}
                  </button>
                );
              })}
            </div>
            <small style={{ opacity: 0.72 }}>{EXAM_MODE_LABELS[examType].hint}</small>
          </div>

          {error ? (
            <div style={{ display: "flex", gap: 8, alignItems: "center", color: "var(--color-danger)", fontSize: 13 }}>
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          ) : null}

          <div>
            <button
              type="submit"
              className={buttonClass("primary")}
              disabled={creating || !selectedBook}
              style={{ display: "inline-flex", gap: 8, alignItems: "center" }}
            >
              {creating ? <LoaderCircle size={16} className="spin" /> : <Plus size={16} />}
              {creating ? "در حال طراحی آزمون…" : "شروع آزمون جدید"}
            </button>
          </div>
        </form>
      </section>

      <section className="glass-panel" style={{ padding: 20, display: "grid", gap: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <h3 style={{ margin: 0, fontSize: 16 }}>آزمون‌های من</h3>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void loadData()}
            disabled={loading}
            style={{ display: "inline-flex", gap: 6, alignItems: "center", fontSize: 12 }}
          >
            <RefreshCw size={14} /> بروزرسانی
          </button>
        </div>

        {loading ? (
          <p style={{ fontSize: 13, opacity: 0.7 }}>در حال بارگذاری…</p>
        ) : exams.length === 0 ? (
          <p style={{ fontSize: 13, opacity: 0.75 }}>
            هنوز آزمونی ثبت نشده است. از فرم بالا اولین آزمون چندنوعی خود را بسازید.
          </p>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            {exams.map((item) => (
              <article
                key={item.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                  flexWrap: "wrap",
                  padding: "12px 14px",
                  borderRadius: 12,
                  border: "1px solid var(--line)",
                }}
              >
                <div style={{ display: "grid", gap: 4 }}>
                  <strong>{item.title}</strong>
                  <span style={{ fontSize: 12, opacity: 0.78 }}>
                    {item.book_title ?? `کتاب #${item.book_id}`} · {item.question_count} سؤال ·{" "}
                    {Math.round(item.time_limit_seconds / 60)} دقیقه ·{" "}
                    {EXAM_MODE_LABELS[item.exam_type]?.title ?? item.exam_type}
                  </span>
                </div>
                <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
                  {item.report_summary ? (
                    <span
                      style={{
                        display: "inline-flex",
                        gap: 4,
                        alignItems: "center",
                        fontSize: 13,
                        fontWeight: 700,
                        color: "var(--color-success)",
                      }}
                    >
                      <CheckCircle2 size={15} />
                      {item.report_summary.score} {item.report_summary.scale === "percent" ? "٪" : "از ۲۰"}
                    </span>
                  ) : (
                    <span style={{ display: "inline-flex", gap: 4, alignItems: "center", fontSize: 12, opacity: 0.8 }}>
                      <Clock3 size={14} />
                      {item.status === "active" ? "در جریان" : "منقضی"}
                    </span>
                  )}
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    disabled={openingId === item.id}
                    onClick={() => void openExistingExam(item.id)}
                    style={{ display: "inline-flex", gap: 6, alignItems: "center", fontSize: 12.5 }}
                  >
                    {openingId === item.id ? <LoaderCircle size={14} className="spin" /> : <Play size={14} />}
                    {item.status === "submitted" ? "مشاهدهٔ کارنامه" : "ادامهٔ آزمون"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
