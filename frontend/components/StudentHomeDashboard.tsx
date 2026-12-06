"use client";

import {
  AlertTriangle,
  BookOpen,
  CalendarCheck,
  ClipboardCheck,
  Crown,
  Eye,
  GraduationCap,
  Layers,
  NotebookPen,
  PlayCircle,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  fetchDashboardWidgets,
  resetDashboardLayout,
  saveDashboardLayout,
  type ContinueWidgetData,
  type DashboardWidgetRecord,
  type DashboardWidgetsPayload,
  type DueFlashcardsWidgetData,
  type IdentityWidgetData,
  type LayoutSaveItem,
  type MasterySummaryWidgetData,
  type MistakesWidgetData,
  type MyBooksWidgetData,
  type PlanQuotaWidgetData,
  type RecentExamsWidgetData,
  type SavedNotebookWidgetData,
  type SmartSuggestionsWidgetData,
  type TodayWidgetData,
} from "@/lib/dashboardWidgets";
import { pickContinueTarget } from "@/lib/handoffs";
import type { ChatSessionSummary, ExamSummary } from "@/lib/types";
import { useStudentHomeData } from "@/lib/useStudentHomeData";
import ContinueWidget from "@/components/widgets/ContinueWidget";
import DueFlashcardsWidget from "@/components/widgets/DueFlashcardsWidget";
import IdentityWidget from "@/components/widgets/IdentityWidget";
import MasterySummaryWidget from "@/components/widgets/MasterySummaryWidget";
import MistakesWidget from "@/components/widgets/MistakesWidget";
import MyBooksWidget from "@/components/widgets/MyBooksWidget";
import PlanQuotaWidget from "@/components/widgets/PlanQuotaWidget";
import RecentExamsWidget from "@/components/widgets/RecentExamsWidget";
import SavedNotebookWidget from "@/components/widgets/SavedNotebookWidget";
import SmartSuggestionsWidget from "@/components/widgets/SmartSuggestionsWidget";
import TodayWidget from "@/components/widgets/TodayWidget";
import WidgetFrame, { WidgetErrorState } from "@/components/widgets/WidgetFrame";

export type StudentHomeDashboardProps = {
  lang: "fa" | "en";
  isAuthenticated: boolean;
  context: {
    gradeTitle?: string;
    branchTitle?: string;
    majorTitle?: string;
    bookTitle?: string | null;
  };
  /** Capability flags (same registry StudentSideNav uses). */
  capabilities: {
    quiz: boolean;
    flashcards: boolean;
    mistake_bank: boolean;
    learning_notebook: boolean;
  };
  chatSessions: ChatSessionSummary[];
  exams: ExamSummary[];
  onContinueChat: (chatId: string) => void;
  onContinueExam: (examId: string) => void;
  /** Scrolls to the real curriculum picker (#today-class) — the honest start. */
  onStart: () => void;
  onRequireLogin: () => void;
};

function widgetIcon(key: string): ReactNode {
  switch (key) {
    case "academic_identity":
      return <GraduationCap size={15} />;
    case "continue_learning":
      return <PlayCircle size={15} />;
    case "today_plan":
      return <CalendarCheck size={15} />;
    case "my_books":
      return <BookOpen size={15} />;
    case "mastery_summary":
      return <TrendingUp size={15} />;
    case "due_flashcards":
      return <Layers size={15} />;
    case "recent_exams":
      return <ClipboardCheck size={15} />;
    case "unresolved_mistakes":
      return <AlertTriangle size={15} />;
    case "saved_notebook":
      return <NotebookPen size={15} />;
    case "plan_quota":
      return <Crown size={15} />;
    case "smart_suggestions":
      return <Sparkles size={15} />;
    default:
      return <Sparkles size={15} />;
  }
}

function toLayoutItems(list: DashboardWidgetRecord[]): LayoutSaveItem[] {
  return list.map((w, idx) => ({
    key: w.key,
    visible: w.is_pinned ? true : w.visible,
    column: w.column,
    order: (idx + 1) * 10,
  }));
}

export default function StudentHomeDashboard({
  lang,
  isAuthenticated,
  context,
  capabilities,
  chatSessions,
  exams,
  onContinueChat,
  onContinueExam,
  onStart,
  onRequireLogin,
}: StudentHomeDashboardProps) {
  const en = lang === "en";
  const [serverPayload, setServerPayload] = useState<DashboardWidgetsPayload | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [savingLayout, setSavingLayout] = useState(false);
  const [layoutMessage, setLayoutMessage] = useState<string | null>(null);

  const loadWidgets = useCallback(
    async (signal?: AbortSignal) => {
      if (!isAuthenticated || typeof fetch !== "function") {
        setServerPayload(null);
        setServerError(null);
        return;
      }
      try {
        const res = await fetchDashboardWidgets(signal);
        setServerPayload(res);
        setServerError(null);
      } catch (err) {
        if ((err as { name?: string })?.name === "AbortError") return;
        // Preserve honest fallback mode when endpoint is offline or unmocked in isolated tests.
        setServerPayload(null);
        setServerError(err instanceof Error ? err.message : "خطا در بارگذاری ویجت‌های داشبورد.");
      }
    },
    [isAuthenticated]
  );

  useEffect(() => {
    if (!isAuthenticated) {
      return;
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      void loadWidgets(ctrl.signal);
    }, 0);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [isAuthenticated, loadWidgets]);

  const activePayload = isAuthenticated ? serverPayload : null;
  const activeError = isAuthenticated ? serverError : null;
  const activeEditing = isAuthenticated && editing;

  // Fallback prop-backed data hook (stays active only when server registry has not loaded yet).
  const homeData = useStudentHomeData({
    flashcardsEnabled: isAuthenticated && !activePayload && capabilities.flashcards,
    mistakeBankEnabled: isAuthenticated && !activePayload && capabilities.mistake_bank,
    notebookEnabled: isAuthenticated && !activePayload && capabilities.learning_notebook,
  });

  const activeExams = useMemo(() => exams.filter((exam) => exam.status === "active"), [exams]);
  const submittedExams = useMemo(() => exams.filter((exam) => exam.status !== "active"), [exams]);

  const fallbackContinue = useMemo(() => {
    if (!isAuthenticated) return null;
    const raw = pickContinueTarget({
      activeExams,
      chatSessions,
      dueFlashcards: capabilities.flashcards ? homeData.dueFlashcards : null,
      openMistakes: capabilities.mistake_bank ? homeData.openMistakes : null,
      submittedExams,
    });
    if (!raw) return null;
    if (raw.kind === "flashcards") return { kind: "flashcards" as const, due_count: raw.dueCount };
    if (raw.kind === "mistakes") return { kind: "mistakes" as const, open_count: raw.openCount };
    return raw;
  }, [activeExams, capabilities.flashcards, capabilities.mistake_bank, chatSessions, homeData.dueFlashcards, homeData.openMistakes, isAuthenticated, submittedExams]);

  const persistWidgets = useCallback(async (nextList: DashboardWidgetRecord[]) => {
    setSavingLayout(true);
    setLayoutMessage(null);
    try {
      const updated = await saveDashboardLayout(toLayoutItems(nextList));
      setServerPayload(updated);
      setLayoutMessage(null);
    } catch (err) {
      setLayoutMessage(err instanceof Error ? err.message : "ذخیرهٔ چیدمان ناموفق بود.");
    } finally {
      setSavingLayout(false);
    }
  }, []);

  const handleMove = useCallback(
    (key: string, delta: -1 | 1) => {
      if (!serverPayload) return;
      const list = [...serverPayload.widgets];
      const visibleIndices = list
        .map((w, idx) => (w.visible ? idx : -1))
        .filter((idx) => idx >= 0);
      const pos = visibleIndices.findIndex((idx) => list[idx].key === key);
      const swapPos = pos + delta;
      if (pos < 0 || swapPos < 0 || swapPos >= visibleIndices.length) return;
      const a = visibleIndices[pos];
      const b = visibleIndices[swapPos];
      [list[a], list[b]] = [list[b], list[a]];
      void persistWidgets(list);
    },
    [persistWidgets, serverPayload]
  );

  const handleChangeColumn = useCallback(
    (key: string, nextColumn: 1 | 2 | 3) => {
      if (!serverPayload) return;
      const list = serverPayload.widgets.map((w) =>
        w.key === key ? { ...w, column: nextColumn } : w
      );
      void persistWidgets(list);
    },
    [persistWidgets, serverPayload]
  );

  const handleToggleVisible = useCallback(
    (key: string, visible: boolean) => {
      if (!serverPayload) return;
      const target = serverPayload.widgets.find((w) => w.key === key);
      if (!target || (target.is_pinned && !visible)) return;
      const list = serverPayload.widgets.map((w) =>
        w.key === key ? { ...w, visible } : w
      );
      void persistWidgets(list);
    },
    [persistWidgets, serverPayload]
  );

  const handleResetLayout = useCallback(async () => {
    setSavingLayout(true);
    setLayoutMessage(null);
    try {
      const reset = await resetDashboardLayout();
      setServerPayload(reset);
    } catch (err) {
      setLayoutMessage(err instanceof Error ? err.message : "بازنشانی چیدمان ناموفق بود.");
    } finally {
      setSavingLayout(false);
    }
  }, []);

  const renderWidgetBody = (w: DashboardWidgetRecord): ReactNode => {
    switch (w.key) {
      case "academic_identity":
        return (
          <IdentityWidget
            lang={lang}
            data={w.data as unknown as IdentityWidgetData}
            fallbackContext={context}
          />
        );
      case "continue_learning": {
        const cw = w.data as unknown as ContinueWidgetData;
        return (
          <ContinueWidget
            lang={lang}
            isAuthenticated={isAuthenticated}
            target={cw.target ?? null}
            onContinueChat={onContinueChat}
            onContinueExam={onContinueExam}
            onStart={onStart}
            onRequireLogin={onRequireLogin}
          />
        );
      }
      case "today_plan": {
        const td = w.data as unknown as TodayWidgetData;
        return (
          <TodayWidget
            lang={lang}
            isAuthenticated={isAuthenticated}
            dueFlashcards={td.due_flashcards}
            unresolvedMistakes={td.unresolved_mistakes}
            activeExamsCount={td.active_exams}
            firstActiveExamId={td.first_active_exam_id}
            flashcardsEnabled={td.flashcards_enabled}
            mistakeBankEnabled={td.mistake_bank_enabled}
            plannedTasksTotal={td.planned_tasks_total ?? 0}
            plannedTasksDone={td.planned_tasks_done ?? 0}
            plannedMinutesToday={td.planned_minutes_today ?? 0}
            nextExam={td.next_exam ?? null}
            onContinueExam={onContinueExam}
          />
        );
      }
      case "my_books":
        return (
          <MyBooksWidget
            lang={lang}
            data={w.data as unknown as MyBooksWidgetData}
            onStart={onStart}
          />
        );
      case "mastery_summary":
        return (
          <MasterySummaryWidget
            lang={lang}
            data={w.data as unknown as MasterySummaryWidgetData}
          />
        );
      case "due_flashcards":
        return (
          <DueFlashcardsWidget
            lang={lang}
            data={w.data as unknown as DueFlashcardsWidgetData}
          />
        );
      case "recent_exams":
        return (
          <RecentExamsWidget
            lang={lang}
            data={w.data as unknown as RecentExamsWidgetData}
            onContinueExam={onContinueExam}
            onStart={onStart}
          />
        );
      case "unresolved_mistakes":
        return (
          <MistakesWidget
            lang={lang}
            data={w.data as unknown as MistakesWidgetData}
          />
        );
      case "saved_notebook": {
        const nb = w.data as unknown as SavedNotebookWidgetData;
        return (
          <SavedNotebookWidget
            lang={lang}
            notebooks={nb.items ?? []}
            notebookCount={nb.notebook_count}
          />
        );
      }
      case "plan_quota":
        return (
          <PlanQuotaWidget
            lang={lang}
            data={w.data as unknown as PlanQuotaWidgetData}
          />
        );
      case "smart_suggestions":
        return (
          <SmartSuggestionsWidget
            lang={lang}
            data={w.data as unknown as SmartSuggestionsWidgetData}
            onContinueChat={onContinueChat}
            onContinueExam={onContinueExam}
            onStart={onStart}
          />
        );
      default:
        return null;
    }
  };

  const contextLine = [
    context.gradeTitle,
    context.branchTitle,
    context.majorTitle,
    context.bookTitle,
  ]
    .filter(Boolean)
    .join(" · ");

  // Server-driven 11-widget modular 3-column RTL dashboard (Phase 3 — T3.2 & T3.3)
  if (activePayload) {
    const visibleWidgets = activePayload.widgets.filter((w) => w.visible);
    const hiddenWidgets = activePayload.widgets.filter((w) => !w.visible && !w.is_pinned);

    return (
      <section
        className="home-dashboard authenticated widget-dashboard"
        aria-label={en ? "Student dashboard" : "داشبورد یادگیری"}
      >
        <div className="home-dashboard-head widget-dashboard-head">
          <div>
            <b>{en ? "Continue learning" : "ادامهٔ یادگیری"}</b>
            {contextLine && <span>{contextLine}</span>}
          </div>
          <div className="widget-dashboard-actions">
            {activePayload.customized && (
              <button
                type="button"
                className="widget-toolbar-btn"
                onClick={() => void handleResetLayout()}
                disabled={savingLayout}
              >
                <RotateCcw size={13} />
                <span>{en ? "Reset default" : "بازنشانی پیش‌فرض"}</span>
              </button>
            )}
            <button
              type="button"
              className={`widget-toolbar-btn ${activeEditing ? "active" : ""}`}
              onClick={() => setEditing((prev) => !prev)}
              aria-pressed={activeEditing}
            >
              <SlidersHorizontal size={13} />
              <span>
                {activeEditing
                  ? en
                    ? "Done"
                    : "پایان ویرایش"
                  : en
                    ? "Customize"
                    : "شخصی‌سازی داشبورد"}
              </span>
            </button>
          </div>
        </div>

        {layoutMessage && (
          <WidgetErrorState message={layoutMessage} lang={lang} />
        )}

        {hiddenWidgets.length > 0 && (
          <div className="widget-hidden-bar" aria-label={en ? "Hidden widgets" : "ویجت‌های مخفی"}>
            <span className="widget-hidden-label">
              {en ? "Hidden widgets:" : "ویجت‌های مخفی:"}
            </span>
            {hiddenWidgets.map((w) => (
              <button
                key={w.key}
                type="button"
                className="widget-restore-chip"
                disabled={savingLayout}
                onClick={() => handleToggleVisible(w.key, true)}
              >
                <Eye size={12} />
                <span>{en ? w.title_en : w.title_fa}</span>
              </button>
            ))}
          </div>
        )}

        <div className="home-grid widget-grid">
          {visibleWidgets.map((w, idx) => (
            <WidgetFrame
              key={w.key}
              widgetKey={w.key}
              title={en ? w.title_en : w.title_fa}
              icon={widgetIcon(w.key)}
              span={w.span}
              column={w.column}
              isPinned={w.is_pinned}
              editing={activeEditing}
              canMoveUp={idx > 0}
              canMoveDown={idx < visibleWidgets.length - 1}
              busy={savingLayout}
              lang={lang}
              onMoveUp={() => handleMove(w.key, -1)}
              onMoveDown={() => handleMove(w.key, 1)}
              onChangeColumn={(col) => handleChangeColumn(w.key, col)}
              onHide={() => handleToggleVisible(w.key, false)}
            >
              {renderWidgetBody(w)}
            </WidgetFrame>
          ))}
        </div>
      </section>
    );
  }

  // Anonymous visitor or graceful offline/prop-backed fallback using the same honest widgets
  const showFallbackSaved =
    isAuthenticated &&
    ((homeData.decks !== null && homeData.decks.length > 0) ||
      (homeData.notebooks !== null && homeData.notebooks.length > 0));

  return (
    <section
      className={`home-dashboard ${isAuthenticated ? "authenticated" : "guest"}`}
      aria-label={en ? "Continue learning" : "ادامهٔ یادگیری"}
    >
      <div className="home-dashboard-head">
        <div>
          <b>{en ? "Continue learning" : "ادامهٔ یادگیری"}</b>
          {contextLine && <span>{contextLine}</span>}
        </div>
      </div>

      {activeError && (
        <WidgetErrorState
          message={activeError}
          onRetry={() => void loadWidgets()}
          lang={lang}
        />
      )}

      <div className="home-grid">
        <WidgetFrame
          widgetKey="continue_learning"
          title={en ? "Pick up where you left off" : "ادامه بده"}
          icon={<PlayCircle size={15} />}
          lang={lang}
        >
          <ContinueWidget
            lang={lang}
            isAuthenticated={isAuthenticated}
            target={fallbackContinue}
            onContinueChat={onContinueChat}
            onContinueExam={onContinueExam}
            onStart={onStart}
            onRequireLogin={onRequireLogin}
          />
        </WidgetFrame>

        <WidgetFrame
          widgetKey="today_plan"
          title={en ? "Today" : "برنامهٔ امروز"}
          icon={<Sparkles size={15} />}
          lang={lang}
        >
          <TodayWidget
            lang={lang}
            isAuthenticated={isAuthenticated}
            loading={homeData.loading}
            dueFlashcards={homeData.dueFlashcards}
            unresolvedMistakes={homeData.openMistakes}
            activeExamsCount={activeExams.length}
            firstActiveExamId={activeExams[0]?.id ?? null}
            flashcardsEnabled={capabilities.flashcards}
            mistakeBankEnabled={capabilities.mistake_bank}
            errors={{ due: homeData.errors.due, mistakes: homeData.errors.mistakes }}
            onContinueExam={onContinueExam}
          />
        </WidgetFrame>

        {showFallbackSaved && (
          <WidgetFrame
            widgetKey="saved_notebook"
            title={en ? "Saved items" : "ذخیره‌شده‌ها"}
            icon={<Layers size={15} />}
            lang={lang}
          >
            <SavedNotebookWidget
              lang={lang}
              decks={homeData.decks ?? []}
              notebooks={homeData.notebooks ?? []}
            />
          </WidgetFrame>
        )}
      </div>
    </section>
  );
}
