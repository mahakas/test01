"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Award,
  Bell,
  BookOpen,
  Bot,
  CheckCircle2,
  Circle,
  Clock,
  Download,
  FileText,
  GraduationCap,
  HeartHandshake,
  Lock,
  LogIn,
  PhoneCall,
  PlayCircle,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Volume2,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import NotificationBell from "@/components/NotificationBell";
import { buttonClass, cardClass } from "@/components/ui";

type CourseItem = {
  id: string;
  slug: string;
  title_fa: string;
  subtitle_fa: string | null;
  description_md: string;
  cover_image_url: string | null;
  category: string;
  age_group: string;
  min_grade: number;
  max_grade: number;
  estimated_minutes: number;
  difficulty: string;
  allowed_plans: string[];
  status: string;
  is_featured: boolean;
  author_name: string | null;
  safety_disclaimer_fa: string;
  lesson_count: number;
  completed_lessons: number;
  progress_pct: number;
  is_completed: boolean;
  has_access: boolean;
  access_reason_fa: string | null;
  recommended_for_child: boolean;
};

type ChecklistItem = { id: string; text: string };
type QuizQuestion = { id: string; prompt: string; options: string[] };

type LessonProgress = {
  status: "not_started" | "in_progress" | "completed";
  checked_items: string[];
  quiz_answers: Record<string, number>;
  quiz_score_pct: number | null;
  quiz_attempts: number;
  time_spent_seconds: number;
  reflection_note: string | null;
  completed_at: string | null;
};

type LessonItem = {
  id: string;
  course_id: string;
  title_fa: string;
  summary_fa: string | null;
  content_type: string;
  body_md: string;
  media_url: string | null;
  media_kind: string | null;
  attachment_url: string | null;
  attachment_title_fa: string | null;
  checklist: ChecklistItem[];
  quiz: QuizQuestion[];
  quiz_count: number;
  checklist_count: number;
  duration_minutes: number;
  sort_order: number;
  is_preview: boolean;
  locked: boolean;
  progress: LessonProgress | null;
};

type ProgressSummary = {
  courses_published: number;
  courses_started: number;
  courses_completed: number;
  completed_courses: { course_id: string; title_fa: string }[];
  lessons_completed: number;
  total_study_minutes: number;
  avg_quiz_score_pct: number | null;
};

type QuizFeedbackItem = {
  id: string;
  chosen_index: number | null;
  correct_index: number;
  is_correct: boolean;
  explanation_fa: string;
};

type QuizResult = {
  score_pct: number;
  correct_count: number;
  total_questions: number;
  passed: boolean;
  status: string;
  attempts: number;
  feedback: QuizFeedbackItem[];
};

type Hotline = { name: string; number: string; note: string };

type AdvisorMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  safety_flag?: string;
  safety_severity?: string;
  safety_notice_fa?: string;
  hotlines?: Hotline[];
  child_label?: string | null;
  mode?: string;
};

type LinkedChildOption = {
  student_id: string;
  student_name: string;
  grade_level: number | null;
};

const CATEGORY_LABELS: Record<string, string> = {
  all: "همه موضوعات",
  exam_anxiety: "اضطراب امتحان",
  study_habits: "عادت‌های مطالعه",
  parenting: "فرزندپروری حمایتی",
  motivation: "انگیزه و خودباوری",
  digital_wellbeing: "تعادل دیجیتال",
  communication: "گفتگوی همدلانه",
};

const AGE_GROUP_LABELS: Record<string, string> = {
  all: "همه پایه‌ها",
  elementary: "ابتدایی (۱ تا ۶)",
  middle_school: "متوسطه اول (۷ تا ۹)",
  high_school: "متوسطه دوم (۱۰ تا ۱۲)",
  konkoor: "کنکور و آزمون‌های جامع",
};

const CONTENT_TYPE_LABELS: Record<string, string> = {
  article: "مقاله",
  video: "ویدیو",
  audio: "صوت",
  file: "فایل راهنما",
  checklist: "چک‌لیست",
  quiz: "آزمونک",
  mixed: "ترکیبی",
};

const PLAN_LABELS: Record<string, string> = {
  gift: "هدیه",
  basic: "پایه",
  professional: "حرفه‌ای",
  premium: "ویژه",
  normal: "پایه",
  pro: "حرفه‌ای",
  vip: "ویژه",
};

function renderSafeMarkdownBlocks(md: string) {
  const lines = (md || "").split(/\r?\n/);
  return lines.map((raw, idx) => {
    const line = raw.trim();
    if (!line) return <div key={idx} style={{ height: 6 }} />;
    if (line.startsWith("### ")) {
      return (
        <h4 key={idx} style={{ margin: "12px 0 6px", fontSize: 15, fontWeight: 700 }}>
          {line.slice(4)}
        </h4>
      );
    }
    if (line.startsWith("## ")) {
      return (
        <h3 key={idx} style={{ margin: "14px 0 6px", fontSize: 16, fontWeight: 700 }}>
          {line.slice(3)}
        </h3>
      );
    }
    if (line.startsWith("- ")) {
      return (
        <p key={idx} style={{ margin: "4px 0", paddingInlineStart: 12, lineHeight: 1.85 }}>
          • {line.slice(2).replaceAll("**", "")}
        </p>
      );
    }
    return (
      <p key={idx} style={{ margin: "6px 0", lineHeight: 1.9 }}>
        {line.replaceAll("**", "")}
      </p>
    );
  });
}

function isSafeHref(url: string | null | undefined): boolean {
  if (!url) return false;
  if (url.startsWith("/") && !url.startsWith("//")) return true;
  return url.startsWith("https://") || url.startsWith("http://");
}

export default function ParentSchoolWorkspace() {
  const { user, authReady, authFetch, openLoginModal } = useAppContext();
  const isGuardianAllowed = useMemo(() => {
    const role = (user?.role || "").toLowerCase();
    return role === "guardian" || role === "admin" || role === "super_admin";
  }, [user]);

  const [courses, setCourses] = useState<CourseItem[]>([]);
  const [summary, setSummary] = useState<ProgressSummary | null>(null);
  const [disclaimer, setDisclaimer] = useState<string>(
    "محتوای مدرسه والدین و مشاور هوشمند درسیار صرفاً جنبهٔ آموزشی و حمایتی دارد و جایگزین تشخیص یا درمان روانشناس و روانپزشک متخصص کودک و نوجوان نیست.",
  );
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [ageFilter, setAgeFilter] = useState<string>("all");

  // Active course & lesson reader
  const [selectedCourse, setSelectedCourse] = useState<CourseItem | null>(null);
  const [lessons, setLessons] = useState<LessonItem[]>([]);
  const [activeLessonId, setActiveLessonId] = useState<string | null>(null);
  const [lessonLoading, setLessonLoading] = useState<boolean>(false);

  // Interactive lesson state
  const [checkedItems, setCheckedItems] = useState<string[]>([]);
  const [reflectionNote, setReflectionNote] = useState<string>("");
  const [savingProgress, setSavingProgress] = useState<boolean>(false);
  const [progressBanner, setProgressBanner] = useState<string | null>(null);

  // Quiz state
  const [quizAnswers, setQuizAnswers] = useState<Record<string, number>>({});
  const [quizResult, setQuizResult] = useState<QuizResult | null>(null);
  const [submittingQuiz, setSubmittingQuiz] = useState<boolean>(false);

  // Parent Advisor state
  const [showAdvisor, setShowAdvisor] = useState<boolean>(false);
  const [childrenOptions, setChildrenOptions] = useState<LinkedChildOption[]>([]);
  const [advisorChildId, setAdvisorChildId] = useState<string>("");
  const [advisorInput, setAdvisorInput] = useState<string>("");
  const [advisorSending, setAdvisorSending] = useState<boolean>(false);
  const [advisorMessages, setAdvisorMessages] = useState<AdvisorMessage[]>([]);
  const nextMsgIdRef = useRef<number>(0);

  const activeLesson = useMemo(
    () => lessons.find((l) => l.id === activeLessonId) ?? null,
    [lessons, activeLessonId],
  );

  const syncLessonLocalState = useCallback((ls: LessonItem | null) => {
    setCheckedItems(ls?.progress?.checked_items ?? []);
    setReflectionNote(ls?.progress?.reflection_note ?? "");
    setQuizAnswers(ls?.progress?.quiz_answers ?? {});
    setQuizResult(null);
    setProgressBanner(null);
  }, []);

  const loadCatalogAndSummary = useCallback(async () => {
    if (!authReady || !isGuardianAllowed) return;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (categoryFilter !== "all") params.set("category", categoryFilter);
      if (ageFilter !== "all") params.set("age_group", ageFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());
      const qs = params.toString() ? `?${params.toString()}` : "";

      const [cRes, sRes] = await Promise.all([
        authFetch(`/api/v1/parent/school/courses${qs}`, { method: "GET" }),
        authFetch("/api/v1/parent/school/progress/summary", { method: "GET" }),
      ]);
      if (!cRes.ok) {
        const body = (await cRes.json().catch(() => ({}))) as { detail?: string };
        setError(body.detail || "بارگذاری دوره‌های مدرسه والدین ناموفق بود.");
        return;
      }
      const cPayload = (await cRes.json()) as {
        items?: CourseItem[];
        disclaimer_fa?: string;
      };
      setCourses(cPayload.items ?? []);
      if (cPayload.disclaimer_fa) setDisclaimer(cPayload.disclaimer_fa);

      if (sRes.ok) {
        const sPayload = (await sRes.json()) as ProgressSummary;
        setSummary(sPayload);
      }
    } catch {
      setError("خطا در برقراری ارتباط با سرور.");
    } finally {
      setLoading(false);
    }
  }, [ageFilter, authFetch, authReady, categoryFilter, isGuardianAllowed, searchQuery]);

  const loadLinkedChildren = useCallback(async () => {
    if (!authReady || !isGuardianAllowed) return;
    try {
      const res = await authFetch("/api/v1/parent/me", { method: "GET" });
      if (!res.ok) return;
      const data = (await res.json()) as {
        linked_students?: Array<{
          student_id: string | null;
          student_name: string | null;
          grade_level: number | null;
          status: string;
        }>;
      };
      const opts = (data.linked_students ?? [])
        .filter((s) => s.student_id && s.status === "active")
        .map((s) => ({
          student_id: s.student_id as string,
          student_name: s.student_name || "فرزند من",
          grade_level: s.grade_level,
        }));
      setChildrenOptions(opts);
    } catch {
      // Optional context selector — fail silently
    }
  }, [authFetch, authReady, isGuardianAllowed]);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) void loadCatalogAndSummary();
    });
    return () => {
      cancelled = true;
    };
  }, [loadCatalogAndSummary]);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) void loadLinkedChildren();
    });
    return () => {
      cancelled = true;
    };
  }, [loadLinkedChildren]);

  const openCourse = useCallback(
    async (courseId: string) => {
      setLessonLoading(true);
      setError(null);
      try {
        const res = await authFetch(
          `/api/v1/parent/school/courses/${encodeURIComponent(courseId)}`,
          { method: "GET" },
        );
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { detail?: string };
          setError(body.detail || "امکان باز کردن این دوره وجود ندارد.");
          return;
        }
        const data = (await res.json()) as { course: CourseItem; lessons: LessonItem[] };
        setSelectedCourse(data.course);
        setLessons(data.lessons);
        const firstReadable =
          data.lessons.find((l) => !l.locked && l.progress?.status !== "completed") ??
          data.lessons.find((l) => !l.locked) ??
          data.lessons[0] ??
          null;
        setActiveLessonId(firstReadable?.id ?? null);
        syncLessonLocalState(firstReadable);
      } catch {
        setError("ارتباط با سرور هنگام باز کردن دوره قطع شد.");
      } finally {
        setLessonLoading(false);
      }
    },
    [authFetch, syncLessonLocalState],
  );

  const handleSelectLesson = (ls: LessonItem) => {
    setActiveLessonId(ls.id);
    syncLessonLocalState(ls);
  };

  const handleToggleChecklist = (cid: string) => {
    setCheckedItems((prev) =>
      prev.includes(cid) ? prev.filter((item) => item !== cid) : [...prev, cid],
    );
  };

  const handleSaveProgress = async (nextStatus?: "in_progress" | "completed") => {
    if (!activeLesson || activeLesson.locked) return;
    setSavingProgress(true);
    setProgressBanner(null);
    try {
      const res = await authFetch(
        `/api/v1/parent/school/lessons/${encodeURIComponent(activeLesson.id)}/progress`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            status: nextStatus ?? activeLesson.progress?.status ?? "in_progress",
            checked_items: checkedItems,
            reflection_note: reflectionNote,
            time_spent_delta_seconds: 120,
          }),
        },
      );
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setProgressBanner(body.detail || "ذخیرهٔ پیشرفت ناموفق بود.");
        return;
      }
      const data = (await res.json()) as {
        lesson: LessonItem;
        course_progress: {
          lesson_count: number;
          completed_lessons: number;
          progress_pct: number;
          is_completed: boolean;
        };
      };
      setLessons((prev) => prev.map((l) => (l.id === data.lesson.id ? data.lesson : l)));
      setSelectedCourse((prev) =>
        prev
          ? {
              ...prev,
              lesson_count: data.course_progress.lesson_count,
              completed_lessons: data.course_progress.completed_lessons,
              progress_pct: data.course_progress.progress_pct,
              is_completed: data.course_progress.is_completed,
            }
          : prev,
      );
      setProgressBanner(
        nextStatus === "completed"
          ? "آفرین! این درس با موفقیت تکمیل و در پروندهٔ آموزشی شما ثبت شد."
          : "چک‌لیست و یادداشت شما ذخیره شد.",
      );
      void loadCatalogAndSummary();
    } catch {
      setProgressBanner("خطا در ذخیرهٔ پیشرفت.");
    } finally {
      setSavingProgress(false);
    }
  };

  const handleSubmitQuiz = async () => {
    if (!activeLesson || activeLesson.locked || activeLesson.quiz.length === 0) return;
    setSubmittingQuiz(true);
    setProgressBanner(null);
    try {
      const res = await authFetch(
        `/api/v1/parent/school/lessons/${encodeURIComponent(activeLesson.id)}/quiz`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            answers: quizAnswers,
            mark_complete_if_passed: true,
          }),
        },
      );
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setProgressBanner(body.detail || "ثبت آزمونک ناموفق بود.");
        return;
      }
      const data = (await res.json()) as QuizResult;
      setQuizResult(data);
      if (selectedCourse) {
        await openCourse(selectedCourse.id);
        setActiveLessonId(activeLesson.id);
        setQuizResult(data);
      }
      void loadCatalogAndSummary();
    } catch {
      setProgressBanner("خطا در ثبت آزمونک.");
    } finally {
      setSubmittingQuiz(false);
    }
  };

  const handleAskAdvisor = async (promptOverride?: string) => {
    const q = (promptOverride ?? advisorInput).trim();
    if (q.length < 3 || advisorSending) return;
    setAdvisorSending(true);
    setAdvisorInput("");
    nextMsgIdRef.current += 1;
    const userMsg: AdvisorMessage = {
      id: `u-${nextMsgIdRef.current}`,
      role: "user",
      text: q,
    };
    setAdvisorMessages((prev) => [...prev, userMsg]);
    try {
      const res = await authFetch("/api/v1/parent/school/advisor/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          student_id: advisorChildId || null,
          course_id: selectedCourse?.id ?? null,
          lesson_id: activeLesson?.id ?? null,
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        nextMsgIdRef.current += 1;
        setAdvisorMessages((prev) => [
          ...prev,
          {
            id: `e-${nextMsgIdRef.current}`,
            role: "assistant",
            text: body.detail || "پاسخ‌گویی مشاور با خطا مواجه شد.",
          },
        ]);
        return;
      }
      const payload = (await res.json()) as {
        answer_fa: string;
        safety_flag: string;
        safety_severity: string;
        safety_notice_fa: string;
        hotlines: Hotline[];
        child_label: string | null;
        mode: string;
      };
      nextMsgIdRef.current += 1;
      setAdvisorMessages((prev) => [
        ...prev,
        {
          id: `a-${nextMsgIdRef.current}`,
          role: "assistant",
          text: payload.answer_fa,
          safety_flag: payload.safety_flag,
          safety_severity: payload.safety_severity,
          safety_notice_fa: payload.safety_notice_fa,
          hotlines: payload.hotlines ?? [],
          child_label: payload.child_label,
          mode: payload.mode,
        },
      ]);
    } catch {
      nextMsgIdRef.current += 1;
      setAdvisorMessages((prev) => [
        ...prev,
        {
          id: `e-${nextMsgIdRef.current}`,
          role: "assistant",
          text: "ارتباط با سرویس مشاور برقرار نشد.",
        },
      ]);
    } finally {
      setAdvisorSending(false);
    }
  };

  return (
    <div
      dir="rtl"
      style={{
        maxWidth: 1180,
        margin: "0 auto",
        padding: "20px 16px 64px",
        display: "grid",
        gap: 16,
      }}
    >
      {/* Header */}
      <header
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
        }}
      >
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <HeartHandshake size={24} />
            <h1 style={{ margin: 0, fontSize: 22 }}>مدرسه والدین درسیار</h1>
          </div>
          <p style={{ margin: "4px 0 0", fontSize: 13, opacity: 0.78 }}>
            دوره‌های کوتاه و کاربردی فرزندپروری تحصیلی، چک‌لیست‌های خانگی، آزمونک‌های تثبیت و مشاور هوشمند والدین با سپر ایمنی روانشناختی.
          </p>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
          <Link href="/app/parent" className={buttonClass("outline")}>
            <ArrowRight size={15} /> بازگشت به پنل والد
          </Link>
          {isGuardianAllowed ? (
            <button
              type="button"
              className={buttonClass("primary")}
              onClick={() => setShowAdvisor((prev) => !prev)}
            >
              <Bot size={15} /> {showAdvisor ? "بستن مشاور والدین" : "مشاور هوشمند والدین"}
            </button>
          ) : null}
          {user ? <NotificationBell /> : null}
        </div>
      </header>

      {/* Auth / Role gates */}
      {!authReady ? (
        <div className={cardClass("account")}>در حال بررسی نشست کاربری…</div>
      ) : !user ? (
        <div className={cardClass("account")} style={{ textAlign: "center", padding: 36 }}>
          <ShieldCheck size={34} style={{ margin: "0 auto 12px" }} />
          <h2>ورود به مدرسه والدین</h2>
          <p style={{ opacity: 0.78, marginBottom: 16 }}>
            برای مطالعهٔ دوره‌های تربیتی، ثبت پیشرفت و گفتگو با مشاور هوشمند والدین وارد حساب والد خود شوید.
          </p>
          <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
            <LogIn size={15} /> ورود به حساب والد
          </button>
        </div>
      ) : !isGuardianAllowed ? (
        <div className={cardClass("account")} role="alert" style={{ display: "grid", gap: 12 }}>
          <h2>دسترسی ویژهٔ حساب والد / ولی</h2>
          <p style={{ margin: 0 }}>
            مدرسه والدین و مشاور اختصاصی خانواده تنها برای حساب‌های با نقش <strong>والد / ولی</strong> در دسترس است.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <Link href="/app" className={buttonClass("primary")}>
              <ArrowRight size={15} /> بازگشت به فضای مطالعه
            </Link>
            <Link href="/app/notifications" className={buttonClass("outline")}>
              <Bell size={15} /> مرکز اعلان‌ها
            </Link>
          </div>
        </div>
      ) : (
        <>
          {/* Permanent Psychological Safety Disclaimer */}
          <div
            className={cardClass("account")}
            style={{
              display: "flex",
              alignItems: "flex-start",
              gap: 10,
              padding: "12px 16px",
              borderInlineStart: "4px solid var(--accent-color, #2563eb)",
              fontSize: 13,
              lineHeight: 1.7,
            }}
          >
            <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{disclaimer}</span>
          </div>

          {/* KPI Summary Strip */}
          <section
            aria-label="خلاصه پیشرفت مدرسه والدین"
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
              gap: 12,
            }}
          >
            <div className={cardClass("account")} style={{ padding: 14 }}>
              <div style={{ fontSize: 12, opacity: 0.72, display: "flex", gap: 6, alignItems: "center" }}>
                <Award size={14} /> دوره‌های تکمیل‌شده
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, marginTop: 6 }}>
                <bdi dir="ltr">
                  {summary?.courses_completed ?? 0} / {summary?.courses_published ?? courses.length}
                </bdi>
              </div>
            </div>
            <div className={cardClass("account")} style={{ padding: 14 }}>
              <div style={{ fontSize: 12, opacity: 0.72, display: "flex", gap: 6, alignItems: "center" }}>
                <CheckCircle2 size={14} /> درس‌های گذرانده‌شده
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, marginTop: 6 }}>
                {summary?.lessons_completed ?? 0}
              </div>
            </div>
            <div className={cardClass("account")} style={{ padding: 14 }}>
              <div style={{ fontSize: 12, opacity: 0.72, display: "flex", gap: 6, alignItems: "center" }}>
                <Clock size={14} /> زمان مطالعهٔ ثبت‌شده
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, marginTop: 6 }}>
                {summary?.total_study_minutes ?? 0} دقیقه
              </div>
            </div>
            <div className={cardClass("account")} style={{ padding: 14 }}>
              <div style={{ fontSize: 12, opacity: 0.72, display: "flex", gap: 6, alignItems: "center" }}>
                <GraduationCap size={14} /> میانگین آزمونک‌ها
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, marginTop: 6 }}>
                {summary?.avg_quiz_score_pct !== null && summary?.avg_quiz_score_pct !== undefined
                  ? `${summary.avg_quiz_score_pct}%`
                  : "—"}
              </div>
            </div>
          </section>

          {/* Parent Advisor Panel (Phase 4 parent_advisor + Safety Guard) */}
          {showAdvisor ? (
            <section
              aria-label="مشاور هوشمند والدین"
              className={cardClass("account")}
              style={{
                display: "grid",
                gap: 12,
                border: "1px solid var(--accent-color, #2563eb)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                }}
              >
                <div>
                  <h2 style={{ margin: 0, fontSize: 17, display: "flex", alignItems: "center", gap: 8 }}>
                    <Sparkles size={18} /> مشاور هوشمند والدین (Parent Advisor)
                  </h2>
                  <p style={{ margin: "2px 0 0", fontSize: 12, opacity: 0.75 }}>
                    مجهز به سپر ایمنی روانشناختی: بدون تشخیص بالینی یا تجویز دارو، بدون تأیید تنبیه، و با حفظ کامل حریم خصوصی چت فرزند.
                  </p>
                </div>
                {childrenOptions.length > 0 ? (
                  <label style={{ fontSize: 12, display: "flex", alignItems: "center", gap: 6 }}>
                    خلاصهٔ فرزند:
                    <select
                      value={advisorChildId}
                      onChange={(e) => setAdvisorChildId(e.target.value)}
                      style={{ padding: "4px 8px", borderRadius: 8 }}
                    >
                      <option value="">بدون انتخاب فرزند (عمومی)</option>
                      {childrenOptions.map((c) => (
                        <option key={c.student_id} value={c.student_id}>
                          {c.student_name}
                          {c.grade_level ? ` — پایه ${c.grade_level}` : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
              </div>

              {/* Quick suggestion chips */}
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {[
                  "چطور شب امتحان آرامش فرزندم را حفظ کنم؟",
                  "چطور بدون تذکر مداوم عادت مطالعه بسازم؟",
                  "وقتی نمره پایین می‌گیرد چه واکنشی نشان دهم؟",
                ].map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    className={buttonClass("outline")}
                    style={{ fontSize: 12, padding: "6px 10px" }}
                    onClick={() => void handleAskAdvisor(chip)}
                    disabled={advisorSending}
                  >
                    {chip}
                  </button>
                ))}
              </div>

              {/* Conversation list */}
              <div
                style={{
                  display: "grid",
                  gap: 10,
                  maxHeight: 360,
                  overflowY: "auto",
                  padding: "4px 2px",
                }}
              >
                {advisorMessages.length === 0 ? (
                  <div style={{ fontSize: 13, opacity: 0.7, padding: "12px 0" }}>
                    پرسش تربیتی یا تحصیلی خود را بنویسید. در مواقع بحرانی، شماره‌های اورژانس اجتماعی (۱۲۳) و صدای مشاور (۱۴۸۰) فوری نمایش داده می‌شوند.
                  </div>
                ) : (
                  advisorMessages.map((msg) => {
                    const isCrisis = msg.safety_flag === "crisis_referral";
                    const isAdvisory =
                      msg.safety_flag === "clinical_disclaimer" ||
                      msg.safety_flag === "positive_discipline_reframe" ||
                      msg.safety_flag === "privacy_preserved";
                    return (
                      <div
                        key={msg.id}
                        style={{
                          padding: "12px 14px",
                          borderRadius: 12,
                          border: isCrisis
                            ? "2px solid #dc2626"
                            : isAdvisory
                              ? "1px solid #d97706"
                              : "1px solid var(--border-color, #e5e7eb)",
                          background:
                            msg.role === "user"
                              ? "var(--surface-muted, rgba(37,99,235,0.08))"
                              : isCrisis
                                ? "rgba(220,38,38,0.08)"
                                : isAdvisory
                                  ? "rgba(217,119,6,0.07)"
                                  : "transparent",
                        }}
                      >
                        <div style={{ fontSize: 11, fontWeight: 700, opacity: 0.75, marginBottom: 4 }}>
                          {msg.role === "user" ? "پرسش شما" : "مشاور هوشمند والدین"}
                          {msg.child_label ? ` · بر اساس خلاصهٔ ${msg.child_label}` : ""}
                        </div>
                        {msg.role === "assistant" && (isCrisis || isAdvisory) && msg.safety_notice_fa ? (
                          <div
                            role="alert"
                            style={{
                              display: "flex",
                              alignItems: "flex-start",
                              gap: 8,
                              padding: "8px 10px",
                              borderRadius: 8,
                              marginBottom: 8,
                              fontSize: 12,
                              fontWeight: 600,
                              color: isCrisis ? "var(--color-danger)" : "var(--color-warning)",
                              background: isCrisis
                                ? "color-mix(in srgb, var(--color-danger) 12%, transparent)"
                                : "rgba(217,119,6,0.14)",
                            }}
                          >
                            {isCrisis ? (
                              <ShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                            ) : (
                              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                            )}
                            <span>{msg.safety_notice_fa}</span>
                          </div>
                        ) : null}
                        <div style={{ fontSize: 13 }}>{renderSafeMarkdownBlocks(msg.text)}</div>
                        {msg.hotlines && msg.hotlines.length > 0 ? (
                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              gap: 8,
                              marginTop: 10,
                            }}
                          >
                            {msg.hotlines.map((h) => (
                              <a
                                key={h.number}
                                href={`tel:${h.number}`}
                                style={{
                                  display: "inline-flex",
                                  alignItems: "center",
                                  gap: 6,
                                  padding: "6px 12px",
                                  borderRadius: 8,
                                  fontSize: 12,
                                  fontWeight: 700,
                                  textDecoration: "none",
                                  background: isCrisis ? "var(--color-danger)" : "var(--color-accent)",
                                  color: "#ffffff",
                                }}
                              >
                                <PhoneCall size={14} /> {h.name}: {h.number}
                              </a>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    );
                  })
                )}
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleAskAdvisor();
                }}
                style={{ display: "flex", gap: 8 }}
              >
                <input
                  type="text"
                  value={advisorInput}
                  onChange={(e) => setAdvisorInput(e.target.value)}
                  placeholder="مثلاً: چطور با استرس امتحان ریاضی فرزندم برخورد کنم؟"
                  aria-label="پرسش از مشاور هوشمند والدین"
                  style={{
                    flex: 1,
                    padding: "10px 12px",
                    borderRadius: 10,
                    border: "1px solid var(--border-color, #cbd5e1)",
                  }}
                />
                <button
                  type="submit"
                  className={buttonClass("primary")}
                  disabled={advisorSending || advisorInput.trim().length < 3}
                >
                  <Send size={15} /> {advisorSending ? "در حال بررسی…" : "ارسال"}
                </button>
              </form>
            </section>
          ) : null}

          {error ? (
            <div className={cardClass("account")} role="alert" style={{ color: "var(--color-danger)" }}>
              {error}
            </div>
          ) : null}

          {/* Either Course Reader OR Catalog Grid */}
          {selectedCourse ? (
            <section style={{ display: "grid", gap: 16 }}>
              <div
                className={cardClass("account")}
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                }}
              >
                <div>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    style={{ marginBottom: 8, fontSize: 12 }}
                    onClick={() => {
                      setSelectedCourse(null);
                      setLessons([]);
                      setActiveLessonId(null);
                    }}
                  >
                    <ArrowRight size={14} /> بازگشت به فهرست دوره‌ها
                  </button>
                  <h2 style={{ margin: 0, fontSize: 20 }}>{selectedCourse.title_fa}</h2>
                  {selectedCourse.subtitle_fa ? (
                    <p style={{ margin: "4px 0 0", fontSize: 13, opacity: 0.78 }}>
                      {selectedCourse.subtitle_fa}
                    </p>
                  ) : null}
                </div>
                <div style={{ minWidth: 190 }}>
                  <div style={{ fontSize: 12, marginBottom: 4 }}>
                    پیشرفت دوره: <strong>{selectedCourse.progress_pct}%</strong> (
                    {selectedCourse.completed_lessons} از {selectedCourse.lesson_count} درس)
                  </div>
                  <div
                    style={{
                      height: 8,
                      borderRadius: 999,
                      background: "var(--surface-muted, #e2e8f0)",
                      overflow: "hidden",
                    }}
                  >
                    <div
                      style={{
                        width: `${Math.min(100, selectedCourse.progress_pct)}%`,
                        height: "100%",
                        background: selectedCourse.is_completed ? "var(--color-success)" : "var(--color-info)",
                      }}
                    />
                  </div>
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: 16,
                  alignItems: "flex-start",
                }}
              >
                {/* Syllabus Sidebar */}
                <aside
                  className={cardClass("account")}
                  style={{ flex: "1 1 260px", maxWidth: "100%", display: "grid", gap: 8, padding: 14 }}
                >
                  <h3 style={{ margin: "0 0 4px", fontSize: 14 }}>سرفصل درس‌ها</h3>
                  {lessons.map((ls, idx) => {
                    const isActive = ls.id === activeLesson?.id;
                    const isDone = ls.progress?.status === "completed";
                    return (
                      <button
                        key={ls.id}
                        type="button"
                        onClick={() => handleSelectLesson(ls)}
                        style={{
                          textAlign: "right",
                          padding: "10px 12px",
                          borderRadius: 10,
                          border: isActive
                            ? "2px solid var(--accent-color, #2563eb)"
                            : "1px solid var(--border-color, #e2e8f0)",
                          background: isActive
                            ? "var(--surface-muted, rgba(37,99,235,0.08))"
                            : "transparent",
                          cursor: "pointer",
                          display: "grid",
                          gap: 4,
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600 }}>
                          {ls.locked ? (
                            <Lock size={14} />
                          ) : isDone ? (
                            <CheckCircle2 size={14} color="var(--color-success)" />
                          ) : (
                            <Circle size={14} opacity={0.5} />
                          )}
                          <span>
                            {idx + 1}. {ls.title_fa}
                          </span>
                        </div>
                        <div style={{ fontSize: 11, opacity: 0.72, display: "flex", gap: 8, flexWrap: "wrap" }}>
                          <span>{CONTENT_TYPE_LABELS[ls.content_type] || ls.content_type}</span>
                          <span>• {ls.duration_minutes} دقیقه</span>
                          {ls.is_preview ? <span>• پیش‌نمایش رایگان</span> : null}
                        </div>
                      </button>
                    );
                  })}
                </aside>

                {/* Active Lesson Reader */}
                <article
                  className={cardClass("account")}
                  style={{ flex: "3 1 360px", minWidth: 0, display: "grid", gap: 14 }}
                >
                  {lessonLoading || !activeLesson ? (
                    <div>در حال بارگذاری محتوای درس…</div>
                  ) : activeLesson.locked ? (
                    <div style={{ textAlign: "center", padding: 32, display: "grid", gap: 12 }}>
                      <Lock size={32} style={{ margin: "0 auto" }} />
                      <h3 style={{ margin: 0 }}>{activeLesson.title_fa}</h3>
                      <p style={{ margin: 0, fontSize: 14, opacity: 0.8 }}>
                        {selectedCourse.access_reason_fa ||
                          "برای مطالعهٔ این درس، ارتقای بستهٔ اشتراک لازم است."}
                      </p>
                      <div>
                        <Link href="/app/account/upgrade" className={buttonClass("primary")}>
                          مشاهده و ارتقای بسته‌های اشتراک
                        </Link>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                        <div>
                          <span style={{ fontSize: 12, opacity: 0.72 }}>
                            {CONTENT_TYPE_LABELS[activeLesson.content_type] || activeLesson.content_type} •{" "}
                            {activeLesson.duration_minutes} دقیقه
                          </span>
                          <h3 style={{ margin: "4px 0 0", fontSize: 18 }}>{activeLesson.title_fa}</h3>
                          {activeLesson.summary_fa ? (
                            <p style={{ margin: "4px 0 0", fontSize: 13, opacity: 0.78 }}>
                              {activeLesson.summary_fa}
                            </p>
                          ) : null}
                        </div>
                        {activeLesson.progress?.status === "completed" ? (
                          <span
                            style={{
                              alignSelf: "start",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                              fontSize: 12,
                              fontWeight: 700,
                              color: "var(--color-success)",
                              background: "rgba(22,163,74,0.12)",
                              padding: "4px 10px",
                              borderRadius: 999,
                            }}
                          >
                            <CheckCircle2 size={14} /> تکمیل‌شده
                          </span>
                        ) : null}
                      </div>

                      {/* Safe Media Block */}
                      {isSafeHref(activeLesson.media_url) ? (
                        <div
                          style={{
                            padding: 12,
                            borderRadius: 10,
                            border: "1px solid var(--border-color, #e2e8f0)",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: 10,
                          }}
                        >
                          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
                            {activeLesson.media_kind === "audio" ? (
                              <Volume2 size={18} />
                            ) : (
                              <PlayCircle size={18} />
                            )}
                            <span>
                              {activeLesson.media_kind === "audio"
                                ? "فایل صوتی آموزشی این درس"
                                : "ویدیوی آموزشی این درس"}
                            </span>
                          </div>
                          <a
                            href={activeLesson.media_url as string}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={buttonClass("outline")}
                            style={{ fontSize: 12 }}
                          >
                            پخش / مشاهده
                          </a>
                        </div>
                      ) : null}

                      {/* Lesson Body */}
                      <div style={{ fontSize: 14 }}>{renderSafeMarkdownBlocks(activeLesson.body_md)}</div>

                      {/* Safe Attachment Link */}
                      {isSafeHref(activeLesson.attachment_url) ? (
                        <div
                          style={{
                            padding: 12,
                            borderRadius: 10,
                            border: "1px dashed var(--border-color, #94a3b8)",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: 8,
                          }}
                        >
                          <span style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
                            <FileText size={16} />
                            {activeLesson.attachment_title_fa || "فایل پیوست راهنمای والدین"}
                          </span>
                          <Link
                            href={activeLesson.attachment_url as string}
                            className={buttonClass("outline")}
                            style={{ fontSize: 12 }}
                          >
                            <Download size={14} /> باز کردن فایل
                          </Link>
                        </div>
                      ) : null}

                      {/* Interactive Checklist */}
                      {activeLesson.checklist.length > 0 ? (
                        <div
                          style={{
                            padding: 14,
                            borderRadius: 12,
                            border: "1px solid var(--border-color, #e2e8f0)",
                            display: "grid",
                            gap: 8,
                          }}
                        >
                          <h4 style={{ margin: 0, fontSize: 14 }}>
                            چک‌لیست عملی خانه ({checkedItems.length} از {activeLesson.checklist.length})
                          </h4>
                          {activeLesson.checklist.map((item) => {
                            const checked = checkedItems.includes(item.id);
                            return (
                              <label
                                key={item.id}
                                style={{
                                  display: "flex",
                                  alignItems: "flex-start",
                                  gap: 8,
                                  fontSize: 13,
                                  cursor: "pointer",
                                }}
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => handleToggleChecklist(item.id)}
                                  style={{ marginTop: 3 }}
                                />
                                <span style={{ textDecoration: checked ? "line-through" : "none" }}>
                                  {item.text}
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      ) : null}

                      {/* Interactive Short Quiz */}
                      {activeLesson.quiz.length > 0 ? (
                        <div
                          style={{
                            padding: 14,
                            borderRadius: 12,
                            border: "1px solid var(--border-color, #e2e8f0)",
                            display: "grid",
                            gap: 12,
                          }}
                        >
                          <h4 style={{ margin: 0, fontSize: 14 }}>
                            آزمونک تثبیت مهارت (حد نصاب قبولی: ۶۰٪)
                          </h4>
                          {activeLesson.quiz.map((q, qIdx) => {
                            const fb = quizResult?.feedback.find((f) => f.id === q.id);
                            return (
                              <div key={q.id} style={{ display: "grid", gap: 6 }}>
                                <div style={{ fontSize: 13, fontWeight: 600 }}>
                                  {qIdx + 1}. {q.prompt}
                                </div>
                                {q.options.map((opt, oIdx) => (
                                  <label
                                    key={oIdx}
                                    style={{
                                      display: "flex",
                                      alignItems: "center",
                                      gap: 8,
                                      fontSize: 13,
                                      cursor: "pointer",
                                    }}
                                  >
                                    <input
                                      type="radio"
                                      name={`quiz-${q.id}`}
                                      checked={quizAnswers[q.id] === oIdx}
                                      onChange={() =>
                                        setQuizAnswers((prev) => ({ ...prev, [q.id]: oIdx }))
                                      }
                                    />
                                    <span>{opt}</span>
                                  </label>
                                ))}
                                {fb ? (
                                  <div
                                    style={{
                                      fontSize: 12,
                                      padding: "6px 10px",
                                      borderRadius: 8,
                                      color: fb.is_correct ? "var(--color-success)" : "var(--color-warning)",
                                      background: fb.is_correct
                                        ? "color-mix(in srgb, var(--color-success) 10%, transparent)"
                                        : "rgba(217,119,6,0.12)",
                                    }}
                                  >
                                    {fb.is_correct ? "✓ پاسخ صحیح — " : "✗ نیاز به مرور — "}
                                    {fb.explanation_fa}
                                  </div>
                                ) : null}
                              </div>
                            );
                          })}
                          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className={buttonClass("primary")}
                              onClick={() => void handleSubmitQuiz()}
                              disabled={submittingQuiz}
                            >
                              {submittingQuiz ? "در حال تصحیح…" : "ثبت پاسخ آزمونک"}
                            </button>
                            {quizResult ? (
                              <span
                                style={{
                                  fontSize: 13,
                                  fontWeight: 700,
                                  color: quizResult.passed ? "var(--color-success)" : "var(--color-warning)",
                                }}
                              >
                                نمره شما: {quizResult.score_pct}% ({quizResult.correct_count} از{" "}
                                {quizResult.total_questions}) —{" "}
                                {quizResult.passed ? "قبول و درس تکمیل شد" : "تلاش مجدد"}
                              </span>
                            ) : activeLesson.progress?.quiz_score_pct !== null &&
                              activeLesson.progress?.quiz_score_pct !== undefined ? (
                              <span style={{ fontSize: 12, opacity: 0.78 }}>
                                آخرین نمره ثبت‌شده: {activeLesson.progress.quiz_score_pct}% (تعداد تلاش:{" "}
                                {activeLesson.progress.quiz_attempts})
                              </span>
                            ) : null}
                          </div>
                        </div>
                      ) : null}

                      {/* Personal Reflection Note */}
                      <div style={{ display: "grid", gap: 6 }}>
                        <label htmlFor="ps-reflection" style={{ fontSize: 13, fontWeight: 600 }}>
                          یادداشت شخصی والد (خصوصی)
                        </label>
                        <textarea
                          id="ps-reflection"
                          rows={2}
                          value={reflectionNote}
                          onChange={(e) => setReflectionNote(e.target.value)}
                          placeholder="تجربه یا تصمیم عملی خود از این درس را بنویسید…"
                          style={{
                            width: "100%",
                            padding: 10,
                            borderRadius: 10,
                            border: "1px solid var(--border-color, #cbd5e1)",
                          }}
                        />
                      </div>

                      {progressBanner ? (
                        <div
                          role="status"
                          style={{
                            padding: "8px 12px",
                            borderRadius: 8,
                            fontSize: 13,
                            background: "color-mix(in srgb, var(--color-success) 10%, transparent)",
                            color: "var(--color-success)",
                          }}
                        >
                          {progressBanner}
                        </div>
                      ) : null}

                      <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
                        <button
                          type="button"
                          className={buttonClass("primary")}
                          disabled={savingProgress}
                          onClick={() => void handleSaveProgress("completed")}
                        >
                          <CheckCircle2 size={15} /> تکمیل این درس
                        </button>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          disabled={savingProgress}
                          onClick={() => void handleSaveProgress("in_progress")}
                        >
                          ذخیره چک‌لیست و یادداشت
                        </button>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          onClick={() => setShowAdvisor(true)}
                        >
                          <Bot size={15} /> سؤال از مشاور دربارهٔ این درس
                        </button>
                      </div>
                    </>
                  )}
                </article>
              </div>
            </section>
          ) : (
            <>
              {/* Filter Bar */}
              <div
                className={cardClass("account")}
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: 10,
                  alignItems: "center",
                  padding: 12,
                }}
              >
                <div style={{ flex: "1 1 220px", display: "flex", alignItems: "center", gap: 6 }}>
                  <Search size={16} opacity={0.6} />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="جستجو در عنوان یا موضوع دوره‌ها…"
                    aria-label="جستجوی دوره"
                    style={{
                      width: "100%",
                      padding: "8px 10px",
                      borderRadius: 8,
                      border: "1px solid var(--border-color, #cbd5e1)",
                    }}
                  />
                </div>
                <select
                  aria-label="فیلتر موضوع"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  style={{ padding: "8px 10px", borderRadius: 8 }}
                >
                  {Object.entries(CATEGORY_LABELS).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="فیلتر گروه سنی"
                  value={ageFilter}
                  onChange={(e) => setAgeFilter(e.target.value)}
                  style={{ padding: "8px 10px", borderRadius: 8 }}
                >
                  {Object.entries(AGE_GROUP_LABELS).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Courses Grid */}
              {loading ? (
                <div className={cardClass("account")}>در حال بارگذاری دوره‌های مدرسه والدین…</div>
              ) : courses.length === 0 ? (
                <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
                  دوره‌ای با فیلتر انتخاب‌شده یافت نشد.
                </div>
              ) : (
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))",
                    gap: 14,
                  }}
                >
                  {courses.map((course) => (
                    <article
                      key={course.id}
                      className={cardClass("account")}
                      style={{
                        display: "flex",
                        flexDirection: "column",
                        justifyContent: "space-between",
                        gap: 12,
                      }}
                    >
                      <div style={{ display: "grid", gap: 8 }}>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, fontSize: 11 }}>
                          <span
                            style={{
                              padding: "2px 8px",
                              borderRadius: 999,
                              background: "var(--surface-muted, #e2e8f0)",
                              fontWeight: 600,
                            }}
                          >
                            {CATEGORY_LABELS[course.category] || course.category}
                          </span>
                          <span style={{ padding: "2px 8px", borderRadius: 999, opacity: 0.8 }}>
                            پایه {course.min_grade} تا {course.max_grade}
                          </span>
                          {course.recommended_for_child ? (
                            <span
                              style={{
                                padding: "2px 8px",
                                borderRadius: 999,
                                background: "rgba(22,163,74,0.14)",
                                color: "var(--color-success)",
                                fontWeight: 700,
                              }}
                            >
                              پیشنهادی برای فرزند شما
                            </span>
                          ) : null}
                          {!course.has_access ? (
                            <span
                              style={{
                                padding: "2px 8px",
                                borderRadius: 999,
                                background: "rgba(217,119,6,0.15)",
                                color: "var(--color-warning)",
                                fontWeight: 700,
                                display: "inline-flex",
                                alignItems: "center",
                                gap: 3,
                              }}
                            >
                              <Lock size={11} /> ویژه{" "}
                              {course.allowed_plans.map((p) => PLAN_LABELS[p] || p).join(" / ")}
                            </span>
                          ) : null}
                        </div>

                        <h2 style={{ margin: 0, fontSize: 17 }}>{course.title_fa}</h2>
                        {course.subtitle_fa ? (
                          <p style={{ margin: 0, fontSize: 13, opacity: 0.78, lineHeight: 1.7 }}>
                            {course.subtitle_fa}
                          </p>
                        ) : null}
                        <div style={{ fontSize: 12, opacity: 0.72, display: "flex", gap: 12 }}>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                            <BookOpen size={13} /> {course.lesson_count} درس
                          </span>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                            <Clock size={13} /> {course.estimated_minutes} دقیقه
                          </span>
                        </div>
                      </div>

                      <div style={{ display: "grid", gap: 8 }}>
                        <div>
                          <div
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              fontSize: 11,
                              marginBottom: 4,
                            }}
                          >
                            <span>پیشرفت</span>
                            <strong>{course.progress_pct}%</strong>
                          </div>
                          <div
                            style={{
                              height: 6,
                              borderRadius: 999,
                              background: "var(--surface-muted, #e2e8f0)",
                              overflow: "hidden",
                            }}
                          >
                            <div
                              style={{
                                width: `${Math.min(100, course.progress_pct)}%`,
                                height: "100%",
                                background: course.is_completed ? "var(--color-success)" : "var(--color-info)",
                              }}
                            />
                          </div>
                        </div>
                        <button
                          type="button"
                          className={course.has_access ? buttonClass("primary") : buttonClass("outline")}
                          onClick={() => void openCourse(course.id)}
                        >
                          {!course.has_access
                            ? "مشاهده پیش‌نمایش و سرفصل"
                            : course.is_completed
                              ? "مرور دوره تکمیل‌شده"
                              : course.completed_lessons > 0
                                ? "ادامه دوره"
                                : "شروع دوره"}
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
