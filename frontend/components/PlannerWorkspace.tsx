"use client";

import { useCallback, useEffect, useState } from "react";
import { Calendar, CheckCircle2, Circle, Plus, Sparkles, Target, Trash2 } from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import JalaliDateHint from "@/components/JalaliDateHint";
import { buttonClass, cardClass } from "@/components/ui";

type StudyTask = {
  id: string;
  plan_id: string;
  task_date: string;
  title: string;
  task_type: string;
  duration_minutes: number;
  priority: number;
  status: string;
};

type StudyPlan = {
  id: string;
  title: string;
  week_start_date: string;
  exam_date: string | null;
  exam_title: string | null;
  daily_target_minutes: number;
  notes: string;
  stats: {
    total_tasks: number;
    done_tasks: number;
    completion_pct: number;
    total_minutes: number;
    done_minutes: number;
  };
  tasks: StudyTask[];
};

type ExamTarget = {
  id: string;
  title: string;
  exam_date: string;
  days_left: number;
  target_score: number | null;
};

const TASK_TYPE_LABELS: Record<string, string> = {
  read: "مطالعه",
  flashcards: "فلش‌کارت",
  exam: "آزمون",
  mistakes: "بانک اشتباهات",
  deep_solve: "حل عمیق",
  assignment: "تکلیف کلاس",
  custom: "سفارشی",
};

export default function PlannerWorkspace() {
  const { user, authReady, authFetch, openLoginModal } = useAppContext();
  const [plans, setPlans] = useState<StudyPlan[]>([]);
  const [targets, setTargets] = useState<ExamTarget[]>([]);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [dailyMin, setDailyMin] = useState("90");
  const [examTitle, setExamTitle] = useState("");
  const [examDate, setExamDate] = useState("");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [newTaskDate, setNewTaskDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [newTaskMin, setNewTaskMin] = useState("30");
  const [newTaskType, setNewTaskType] = useState("read");
  const [targetTitle, setTargetTitle] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [targetScore, setTargetScore] = useState("19");
  const [banner, setBanner] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    try {
      const [pRes, tRes] = await Promise.all([
        authFetch("/api/v1/planner/plans", { method: "GET" }),
        authFetch("/api/v1/planner/exam-targets", { method: "GET" }),
      ]);
      if (pRes.ok) {
        const list = ((await pRes.json()) as { items?: StudyPlan[] }).items ?? [];
        setPlans(list);
        setSelectedPlanId((prev) => (prev && list.some((p) => p.id === prev) ? prev : list[0]?.id ?? null));
      }
      if (tRes.ok) {
        setTargets(((await tRes.json()) as { items?: ExamTarget[] }).items ?? []);
      }
    } finally {
      setLoading(false);
    }
  }, [authFetch, user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadAll();
    });
    return () => {
      cancelled = true;
    };
  }, [loadAll, user]);

  if (!authReady) return <div className={cardClass("account")}>در حال بررسی نشست…</div>;
  if (!user) {
    return (
      <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
        <Calendar size={30} style={{ margin: "0 auto 12px" }} />
        <h1>برنامه‌ریز مطالعهٔ هفتگی</h1>
        <p style={{ opacity: 0.75, marginBottom: 16 }}>
          برای تولید برنامهٔ هوشمند هفتگی متصل به فلش‌کارت، BKT و تاریخ امتحانات وارد شوید.
        </p>
        <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
          ورود به حساب
        </button>
      </div>
    );
  }

  const activePlan = plans.find((p) => p.id === selectedPlanId) ?? null;

  const handleGenerate = async () => {
    setBanner(null);
    const res = await authFetch("/api/v1/planner/plans/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        daily_target_minutes: Number(dailyMin) || 90,
        exam_title: examTitle.trim() || null,
        exam_date: examDate || null,
      }),
    });
    if (res.ok) {
      const data = (await res.json()) as { plan: StudyPlan };
      setSelectedPlanId(data.plan.id);
      setBanner("برنامهٔ هوشمند ۷روزه بر اساس داده‌های واقعی مطالعهٔ شما ساخته شد و به ویجت «برنامه امروز» متصل گردید.");
      void loadAll();
    }
  };

  const handleToggleTask = async (task: StudyTask) => {
    const nextStatus = task.status === "done" ? "pending" : "done";
    const res = await authFetch(`/api/v1/planner/tasks/${encodeURIComponent(task.id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: nextStatus }),
    });
    if (res.ok) void loadAll();
  };

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activePlan || !newTaskTitle.trim()) return;
    const res = await authFetch(`/api/v1/planner/plans/${encodeURIComponent(activePlan.id)}/tasks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        task_date: newTaskDate,
        title: newTaskTitle.trim(),
        task_type: newTaskType,
        duration_minutes: Number(newTaskMin) || 30,
      }),
    });
    if (res.ok) {
      setNewTaskTitle("");
      void loadAll();
    }
  };

  const handleDeleteTask = async (taskId: string) => {
    const res = await authFetch(`/api/v1/planner/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
    if (res.ok) void loadAll();
  };

  const handleAddTarget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetTitle.trim() || !targetDate) return;
    const res = await authFetch("/api/v1/planner/exam-targets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: targetTitle.trim(),
        exam_date: targetDate,
        target_score: targetScore ? Number(targetScore) : null,
      }),
    });
    if (res.ok) {
      setTargetTitle("");
      setTargetDate("");
      setBanner("هدف امتحانی ثبت شد و شمارش معکوس آن در داشبورد نمایش داده می‌شود.");
      void loadAll();
    }
  };

  const handleDeleteTarget = async (id: string) => {
    const res = await authFetch(`/api/v1/planner/exam-targets/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (res.ok) void loadAll();
  };

  // Group tasks by date
  const tasksByDate = new Map<string, StudyTask[]>();
  for (const t of activePlan?.tasks ?? []) {
    const list = tasksByDate.get(t.task_date) ?? [];
    list.push(t);
    tasksByDate.set(t.task_date, list);
  }

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <section className={cardClass("account")} style={{ display: "grid", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Sparkles size={18} />
          <h1 style={{ margin: 0, fontSize: 19 }}>تولید برنامهٔ هوشمند هفتگی</h1>
        </div>
        <p style={{ margin: 0, fontSize: 13, opacity: 0.78 }}>
          برنامه بر اساس فلش‌کارت‌های سررسید (FSRS)، اشتباهات باز، ضعیف‌ترین مهارت‌های BKT و تکالیف
          کلاسی واقعی شما تنظیم می‌شود.
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <label style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
            هدف روزانه (دقیقه):
            <input
              type="number"
              min={30}
              max={480}
              value={dailyMin}
              onChange={(e) => setDailyMin(e.target.value)}
              style={{ width: 80, padding: "6px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            />
          </label>
          <input
            value={examTitle}
            onChange={(e) => setExamTitle(e.target.value)}
            placeholder="عنوان امتحان هدف (اختیاری)"
            style={{ flex: "1 1 180px", padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <span className="jalali-date-field">
            <input
              type="date"
              aria-label="تاریخ امتحان"
              value={examDate}
              onChange={(e) => setExamDate(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            />
            <JalaliDateHint value={examDate} />
          </span>
          <button type="button" className={buttonClass("primary")} onClick={() => void handleGenerate()}>
            <Sparkles size={15} /> ساخت برنامهٔ ۷روزه
          </button>
        </div>
      </section>

      {banner ? (
        <div
          role="status"
          style={{
            padding: "10px 14px",
            borderRadius: 10,
            background: "color-mix(in srgb, var(--color-info) 10%, transparent)",
            border: "1px solid rgba(37,99,235,0.28)",
            fontSize: 13,
          }}
        >
          {banner}
        </div>
      ) : null}

      <section className={cardClass("account")} style={{ display: "grid", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Target size={17} />
          <h2 style={{ margin: 0, fontSize: 15.5 }}>تاریخ امتحانات پیشِ‌رو</h2>
        </div>
        <form onSubmit={(e) => void handleAddTarget(e)} style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <input
            value={targetTitle}
            onChange={(e) => setTargetTitle(e.target.value)}
            placeholder="مثلاً امتحان نهایی فیزیک"
            required
            style={{ flex: "2 1 200px", padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <span className="jalali-date-field">
            <input
              type="date"
              required
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            />
            <JalaliDateHint value={targetDate} />
          </span>
          <input
            type="number"
            step="0.25"
            min={0}
            max={100}
            value={targetScore}
            onChange={(e) => setTargetScore(e.target.value)}
            placeholder="نمره هدف"
            style={{ width: 95, padding: "6px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <button type="submit" className={buttonClass("outline")}>
            <Plus size={14} /> افزودن امتحان
          </button>
        </form>
        {targets.length > 0 ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {targets.map((tg) => (
              <div
                key={tg.id}
                style={{
                  padding: "6px 12px",
                  borderRadius: 999,
                  background: tg.days_left <= 7 ? "rgba(220,38,38,0.1)" : "color-mix(in srgb, var(--color-info) 8%, transparent)",
                  fontSize: 12.5,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <strong>{tg.title}</strong>
                <span>{tg.days_left >= 0 ? `${tg.days_left} روز مانده` : "گذشته"}</span>
                <button
                  type="button"
                  aria-label="حذف هدف امتحانی"
                  onClick={() => void handleDeleteTarget(tg.id)}
                  style={{ background: "none", border: 0, cursor: "pointer", padding: 0 }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      {loading ? (
        <div className={cardClass("account")}>در حال بارگذاری برنامه‌ها…</div>
      ) : plans.length === 0 ? (
        <div className={cardClass("account")} style={{ textAlign: "center", padding: 28, opacity: 0.75 }}>
          هنوز برنامه‌ای ساخته نشده است. دکمهٔ «ساخت برنامهٔ ۷روزه» را بزنید.
        </div>
      ) : (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {plans.map((p) => (
              <button
                key={p.id}
                type="button"
                className={p.id === selectedPlanId ? buttonClass("primary") : buttonClass("outline")}
                onClick={() => setSelectedPlanId(p.id)}
              >
                {p.title} ({p.stats.completion_pct}٪)
              </button>
            ))}
          </div>

          {activePlan ? (
            <section className={cardClass("account")} style={{ display: "grid", gap: 14 }}>
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 10 }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: 17 }}>{activePlan.title}</h2>
                  {activePlan.notes ? (
                    <p style={{ margin: "4px 0 0", fontSize: 12.5, opacity: 0.75 }}>{activePlan.notes}</p>
                  ) : null}
                </div>
                <div style={{ fontSize: 13 }}>
                  <strong>
                    {activePlan.stats.done_tasks} از {activePlan.stats.total_tasks}
                  </strong>{" "}
                  فعالیت انجام‌شده ({activePlan.stats.done_minutes}/{activePlan.stats.total_minutes} دقیقه)
                </div>
              </div>

              <form onSubmit={(e) => void handleAddTask(e)} style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <input
                  value={newTaskTitle}
                  onChange={(e) => setNewTaskTitle(e.target.value)}
                  placeholder="افزودن فعالیت دستی…"
                  required
                  style={{ flex: "2 1 200px", padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                />
                <span className="jalali-date-field">
                  <input
                    type="date"
                    value={newTaskDate}
                    onChange={(e) => setNewTaskDate(e.target.value)}
                    style={{ padding: "6px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                  />
                  <JalaliDateHint value={newTaskDate} />
                </span>
                <select
                  value={newTaskType}
                  onChange={(e) => setNewTaskType(e.target.value)}
                  style={{ padding: "6px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                >
                  {Object.entries(TASK_TYPE_LABELS).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  min={5}
                  max={360}
                  value={newTaskMin}
                  onChange={(e) => setNewTaskMin(e.target.value)}
                  style={{ width: 72, padding: "6px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                />
                <button type="submit" className={buttonClass("outline")}>
                  <Plus size={14} /> افزودن
                </button>
              </form>

              <div style={{ display: "grid", gap: 12 }}>
                {Array.from(tasksByDate.entries()).map(([day, list]) => (
                  <div
                    key={day}
                    style={{
                      border: "1px solid rgba(0,0,0,0.08)",
                      borderRadius: 10,
                      padding: 12,
                      display: "grid",
                      gap: 8,
                    }}
                  >
                    <strong style={{ fontSize: 13.5 }} dir="ltr">
                      {day}
                    </strong>
                    {list.map((t) => (
                      <div
                        key={t.id}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 8,
                          opacity: t.status === "done" ? 0.65 : 1,
                        }}
                      >
                        <button
                          type="button"
                          onClick={() => void handleToggleTask(t)}
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 8,
                            background: "none",
                            border: 0,
                            cursor: "pointer",
                            textAlign: "right",
                            textDecoration: t.status === "done" ? "line-through" : "none",
                            font: "inherit",
                          }}
                        >
                          {t.status === "done" ? (
                            <CheckCircle2 size={17} color="var(--color-success)" />
                          ) : (
                            <Circle size={17} />
                          )}
                          <span>{t.title}</span>
                        </button>
                        <div style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 12 }}>
                          <span style={{ opacity: 0.75 }}>
                            {TASK_TYPE_LABELS[t.task_type] ?? t.task_type} · {t.duration_minutes}د
                          </span>
                          <button
                            type="button"
                            aria-label="حذف فعالیت"
                            onClick={() => void handleDeleteTask(t.id)}
                            style={{ background: "none", border: 0, cursor: "pointer", opacity: 0.65 }}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}
