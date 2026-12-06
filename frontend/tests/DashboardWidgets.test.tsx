import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import StudentHomeDashboard from "@/components/StudentHomeDashboard";
import type { DashboardWidgetsPayload } from "@/lib/dashboardWidgets";

vi.mock("@/lib/useStudentHomeData", () => ({
  useStudentHomeData: () => ({
    dueFlashcards: null,
    decks: null,
    notebooks: null,
    openMistakes: null,
    loading: false,
    errors: { due: false, decks: false, notebooks: false, mistakes: false },
  }),
}));

vi.mock("@/lib/apiClient", async (orig) => {
  const actual = (await orig()) as Record<string, unknown>;
  return {
    ...actual,
    ensureCsrfToken: async () => "csrf-test",
  };
});

function buildFullPayload(overrides: Partial<DashboardWidgetsPayload> = {}): DashboardWidgetsPayload {
  return {
    role: "student",
    plan_code: "pro",
    customized: false,
    hidden_keys: [],
    active_capabilities: {
      quiz: true,
      flashcards: true,
      mistake_bank: true,
      mastery_path: true,
      learning_notebook: true,
      audio_podcast: true,
    },
    generated_at: "2026-12-06T12:00:00Z",
    widgets: [
      {
        key: "academic_identity",
        title_fa: "هویت تحصیلی",
        title_en: "Academic identity",
        description_fa: "",
        icon: "GraduationCap",
        category: "profile",
        required_capability: null,
        is_pinned: true,
        visible: true,
        column: 1,
        span: 1,
        order: 10,
        data: {
          has_profile: true,
          grade_number: 10,
          grade_title: "پایهٔ دهم",
          branch_code: "nazari",
          branch_title: "نظری",
          field_code: "riazi",
          field_title: "ریاضی و فیزیک",
          academic_year_title: "۱۴۰۵-۱۴۰۶",
          full_name: "سارا محمدی",
        },
      },
      {
        key: "continue_learning",
        title_fa: "ادامه بده",
        title_en: "Continue",
        description_fa: "",
        icon: "PlayCircle",
        category: "core",
        required_capability: null,
        is_pinned: true,
        visible: true,
        column: 2,
        span: 1,
        order: 20,
        data: { target: { kind: "chat", id: "c-9", title: "سینماتیک فصل ۱" } },
      },
      {
        key: "today_plan",
        title_fa: "برنامهٔ امروز",
        title_en: "Today",
        description_fa: "",
        icon: "CalendarCheck",
        category: "core",
        required_capability: null,
        is_pinned: false,
        visible: true,
        column: 3,
        span: 1,
        order: 30,
        data: {
          due_flashcards: 4,
          unresolved_mistakes: 2,
          active_exams: 1,
          first_active_exam_id: "ex-live",
          flashcards_enabled: true,
          mistake_bank_enabled: true,
          quiz_enabled: true,
        },
      },
      {
        key: "my_books",
        title_fa: "کتاب‌های درسی من",
        title_en: "My books",
        description_fa: "",
        icon: "BookOpen",
        category: "curriculum",
        required_capability: null,
        is_pinned: false,
        visible: true,
        column: 1,
        span: 1,
        order: 40,
        data: {
          grade_number: 10,
          field_code: "riazi",
          count: 1,
          items: [{ id: 12, title: "فیزیک ۱ دهم", total_pages: 132, edition_label: "۱۴۰۵", grade_number: 10, grade_title: "دهم", major_code: "riazi", major_title: "ریاضی" }],
        },
      },
      {
        key: "mastery_summary",
        title_fa: "پیشرفت و تسلط دروس",
        title_en: "Mastery",
        description_fa: "",
        icon: "TrendingUp",
        category: "progress",
        required_capability: "mastery_path",
        is_pinned: false,
        visible: true,
        column: 2,
        span: 1,
        order: 50,
        data: {
          overall_pct: 78,
          chapters_tracked: 3,
          total_attempts: 25,
          books: [{ book_id: 12, book_title: "فیزیک ۱ دهم", chapters_tracked: 3, attempts: 25, mastery_pct: 78 }],
        },
      },
      {
        key: "due_flashcards",
        title_fa: "فلش‌کارت‌های موعددار",
        title_en: "Due flashcards",
        description_fa: "",
        icon: "Layers",
        category: "practice",
        required_capability: "flashcards",
        is_pinned: false,
        visible: true,
        column: 3,
        span: 1,
        order: 60,
        data: {
          due_count: 4,
          total_cards: 18,
          mastered_cards: 6,
          deck_count: 1,
          decks: [{ id: 1, title: "کارت‌های حرکت‌شناسی", book_id: 12, due: 4, new: 1, total: 18, mastered: 6 }],
        },
      },
      {
        key: "recent_exams",
        title_fa: "آزمون‌های اخیر و آمادگی",
        title_en: "Recent exams",
        description_fa: "",
        icon: "ClipboardCheck",
        category: "practice",
        required_capability: "quiz",
        is_pinned: false,
        visible: true,
        column: 1,
        span: 1,
        order: 70,
        data: {
          active_count: 1,
          submitted_count: 1,
          total_count: 2,
          avg_readiness_pct: 85,
          items: [{ id: "ex-live", title: "آزمون میان‌ترم فیزیک", book_id: 12, exam_type: "final", status: "active", score: null, scale: 20, created_at: null, submitted_at: null }],
        },
      },
      {
        key: "unresolved_mistakes",
        title_fa: "بانک اشتباهات حل‌نشده",
        title_en: "Mistakes",
        description_fa: "",
        icon: "AlertTriangle",
        category: "practice",
        required_capability: "mistake_bank",
        is_pinned: false,
        visible: true,
        column: 2,
        span: 1,
        order: 80,
        data: {
          unresolved_count: 2,
          open_count: 2,
          practiced_count: 0,
          mastered_count: 1,
          items: [{ id: 7, book_id: 12, book_title: "فیزیک ۱ دهم", chapter_title: "فصل ۱", topic_tag: "شتاب متوسط", error_tag: "formula", status: "open", printed_page_number: 24 }],
        },
      },
      {
        key: "saved_notebook",
        title_fa: "دفترچه و ذخیره‌شده‌ها",
        title_en: "Notebook",
        description_fa: "",
        icon: "NotebookPen",
        category: "workspace",
        required_capability: "learning_notebook",
        is_pinned: false,
        visible: true,
        column: 3,
        span: 1,
        order: 90,
        data: {
          notebook_count: 1,
          recent_blocks_count: 5,
          items: [{ id: 3, title: "خلاصهٔ فرمول‌های دهم", book_id: 12, block_count: 5 }],
        },
      },
      {
        key: "plan_quota",
        title_fa: "اشتراک و سهمیهٔ توکن",
        title_en: "Plan & quota",
        description_fa: "",
        icon: "Crown",
        category: "account",
        required_capability: null,
        is_pinned: false,
        visible: true,
        column: 1,
        span: 1,
        order: 100,
        data: {
          plan_code: "pro",
          plan_title: "طلایی",
          tokens_total: 50000,
          tokens_remaining: 35000,
          tokens_used_total: 15000,
          tokens_used_today: 450,
          remaining_pct: 70,
          expires_at: "2026-12-20T00:00:00Z",
          days_left: 14,
        },
      },
      {
        key: "smart_suggestions",
        title_fa: "پیشنهاد هوشمند و استریک",
        title_en: "Smart suggestions",
        description_fa: "",
        icon: "Sparkles",
        category: "insights",
        required_capability: null,
        is_pinned: false,
        visible: true,
        column: 2,
        span: 2,
        order: 110,
        data: {
          streak: { current_days: 5, active_last_7_days: 5, last_active_date: "2026-12-06", active_today: true },
          podcast_enabled: true,
          recent_podcasts: [{ id: 9, title: "پادکست حرکت یکنواخت", status: "ready", duration_seconds: 240, book_id: 12 }],
          suggestions: [{ kind: "review_flashcards", label_fa: "مرور ۴ فلش‌کارت سررسید", label_en: "Review 4", href: "/app/flashcards", action: "link", target_id: null }],
        },
      },
    ],
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Phase 3 Modular 11-Widget Dashboard (T3.2 & T3.3)", () => {
  it("renders all 11 real-data widgets with working links and actions", async () => {
    const user = userEvent.setup();
    const onContinueChat = vi.fn();
    const onContinueExam = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(buildFullPayload()), { status: 200 }))
    );

    render(
      <StudentHomeDashboard
        lang="fa"
        isAuthenticated
        context={{ gradeTitle: "پایهٔ دهم" }}
        capabilities={{ quiz: true, flashcards: true, mistake_bank: true, learning_notebook: true }}
        chatSessions={[]}
        exams={[]}
        onContinueChat={onContinueChat}
        onContinueExam={onContinueExam}
        onStart={vi.fn()}
        onRequireLogin={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(document.querySelectorAll("[data-widget-key]")).toHaveLength(11);
    });

    // Identity, books link, mistake page deep-link, notebook, plan quota, streak, podcast
    expect(screen.getByText("سارا محمدی")).toBeInTheDocument();
    expect(screen.getByText("۱۴۰۵-۱۴۰۶")).toBeInTheDocument();
    expect(screen.getAllByText("فیزیک ۱ دهم")[0].closest("a")).toHaveAttribute("href", "/app/study/12");
    expect(screen.getByText("شتاب متوسط").closest("a")).toHaveAttribute("href", "/app/study/12?page=24");
    expect(screen.getByText("خلاصهٔ فرمول‌های دهم").closest("a")).toHaveAttribute("href", "/app/notebook");
    expect(screen.getByText("طلایی")).toBeInTheDocument();
    expect(screen.getByText(/۵ روز فعالیت متوالی/)).toBeInTheDocument();
    expect(screen.getByText("پادکست حرکت یکنواخت").closest("a")).toHaveAttribute("href", "/app/podcast");

    await user.click(screen.getByRole("button", { name: /ادامهٔ گفت‌وگو/ }));
    expect(onContinueChat).toHaveBeenCalledWith("c-9");
    await user.click(screen.getByText("آزمون میان‌ترم فیزیک"));
    expect(onContinueExam).toHaveBeenCalledWith("ex-live");
  });

  it("enforces is_pinned lock, hides/restores non-pinned widgets, saves layout and resets to default", async () => {
    const user = userEvent.setup();
    let current = buildFullPayload();
    const calls: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        calls.push(`${method} ${url}`);
        if (method === "GET" && url === "/api/v1/dashboard/widgets") {
          return new Response(JSON.stringify(current), { status: 200 });
        }
        if (method === "PUT" && url === "/api/v1/dashboard/layout") {
          const parsed = JSON.parse(String(init?.body)) as {
            items: Array<{ key: string; visible: boolean; column: 1 | 2 | 3; order: number }>;
          };
          const map = new Map(parsed.items.map((it) => [it.key, it]));
          current = {
            ...current,
            customized: true,
            widgets: current.widgets
              .map((w) => {
                const s = map.get(w.key);
                return s ? { ...w, visible: w.is_pinned ? true : s.visible, column: s.column, order: s.order } : w;
              })
              .sort((a, b) => a.order - b.order),
          };
          return new Response(JSON.stringify(current), { status: 200 });
        }
        if (method === "POST" && url === "/api/v1/dashboard/layout/reset") {
          current = buildFullPayload();
          return new Response(JSON.stringify(current), { status: 200 });
        }
        return new Response("{}", { status: 404 });
      })
    );

    render(
      <StudentHomeDashboard
        lang="fa"
        isAuthenticated
        context={{}}
        capabilities={{ quiz: true, flashcards: true, mistake_bank: true, learning_notebook: true }}
        chatSessions={[]}
        exams={[]}
        onContinueChat={vi.fn()}
        onContinueExam={vi.fn()}
        onStart={vi.fn()}
        onRequireLogin={vi.fn()}
      />
    );

    await waitFor(() => expect(screen.getByRole("button", { name: /شخصی‌سازی داشبورد/ })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /شخصی‌سازی داشبورد/ }));

    // Pinned widget hide button is disabled
    expect(screen.getByRole("button", { name: /مخفی‌کردن هویت تحصیلی/ })).toBeDisabled();

    // Non-pinned widget can be hidden -> triggers PUT /layout and shows restore chip
    await user.click(screen.getByRole("button", { name: /مخفی‌کردن کتاب‌های درسی من/ }));
    await waitFor(() => {
      expect(calls).toContain("PUT /api/v1/dashboard/layout");
      expect(screen.getByText("ویجت‌های مخفی:")).toBeInTheDocument();
      expect(document.querySelectorAll("[data-widget-key]")).toHaveLength(10);
    });

    // Reset restores all 11 widgets
    await user.click(screen.getByRole("button", { name: /بازنشانی پیش‌فرض/ }));
    await waitFor(() => {
      expect(calls).toContain("POST /api/v1/dashboard/layout/reset");
      expect(document.querySelectorAll("[data-widget-key]")).toHaveLength(11);
    });
  });

  it("hides podcast column when podcast_enabled is false and supports retry on server error", async () => {
    const user = userEvent.setup();
    let failOnce = true;
    const payload = buildFullPayload();
    const smart = payload.widgets.find((w) => w.key === "smart_suggestions")!;
    smart.data = {
      streak: { current_days: 0, active_last_7_days: 0, last_active_date: null, active_today: false },
      podcast_enabled: false,
      recent_podcasts: [],
      suggestions: [],
    };
    const mastery = payload.widgets.find((w) => w.key === "mastery_summary")!;
    mastery.data = { overall_pct: null, chapters_tracked: 0, total_attempts: 0, books: [] };

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        if (failOnce) {
          failOnce = false;
          return new Response(JSON.stringify({ detail: "خطای موقت سرور" }), { status: 503 });
        }
        return new Response(JSON.stringify(payload), { status: 200 });
      })
    );

    render(
      <StudentHomeDashboard
        lang="fa"
        isAuthenticated
        context={{}}
        capabilities={{ quiz: true, flashcards: true, mistake_bank: true, learning_notebook: true }}
        chatSessions={[]}
        exams={[]}
        onContinueChat={vi.fn()}
        onContinueExam={vi.fn()}
        onStart={vi.fn()}
        onRequireLogin={vi.fn()}
      />
    );

    await waitFor(() => expect(screen.getByText("خطای موقت سرور")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /تلاش مجدد/ }));

    await waitFor(() => expect(document.querySelectorAll("[data-widget-key]")).toHaveLength(11));
    expect(screen.queryByText("استودیو پادکست")).not.toBeInTheDocument();
    expect(screen.getByText(/هنوز فعالیت پیوسته‌ای ثبت نشده است/)).toBeInTheDocument();
    expect(screen.getByText(/هنوز تمرینی برای محاسبهٔ تسلط ثبت نشده است/)).toBeInTheDocument();
  });

  it("renders honest empty-state CTAs across all widgets when user has zero history and persists Move Up order", async () => {
    const user = userEvent.setup();
    const emptyPayload = buildFullPayload();
    for (const w of emptyPayload.widgets) {
      if (w.key === "academic_identity") {
        w.data = { has_profile: false, grade_number: null, grade_title: null, branch_code: null, branch_title: null, field_code: null, field_title: null, academic_year_title: null, full_name: null };
      } else if (w.key === "continue_learning") {
        w.data = { target: null };
      } else if (w.key === "today_plan") {
        w.data = { due_flashcards: 0, unresolved_mistakes: 0, active_exams: 0, first_active_exam_id: null, flashcards_enabled: true, mistake_bank_enabled: true, quiz_enabled: true };
      } else if (w.key === "my_books") {
        w.data = { grade_number: null, field_code: null, count: 0, items: [] };
      } else if (w.key === "mastery_summary") {
        w.data = { overall_pct: null, chapters_tracked: 0, total_attempts: 0, books: [] };
      } else if (w.key === "due_flashcards") {
        w.data = { due_count: 0, total_cards: 0, mastered_cards: 0, deck_count: 0, decks: [] };
      } else if (w.key === "recent_exams") {
        w.data = { active_count: 0, submitted_count: 0, total_count: 0, avg_readiness_pct: null, items: [] };
      } else if (w.key === "unresolved_mistakes") {
        w.data = { unresolved_count: 0, open_count: 0, practiced_count: 0, mastered_count: 0, items: [] };
      } else if (w.key === "saved_notebook") {
        w.data = { notebook_count: 0, recent_blocks_count: 0, items: [] };
      } else if (w.key === "plan_quota") {
        w.data = { plan_code: "trial", plan_title: "آزمایشی", tokens_total: 0, tokens_remaining: 0, tokens_used_total: 0, tokens_used_today: 0, remaining_pct: null, expires_at: null, days_left: 0 };
      } else if (w.key === "smart_suggestions") {
        w.data = { streak: { current_days: 0, active_last_7_days: 0, last_active_date: null, active_today: false }, podcast_enabled: false, recent_podcasts: [], suggestions: [] };
      }
    }

    let savedOrder: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          const parsed = JSON.parse(String(init.body)) as { items: Array<{ key: string; order: number }> };
          savedOrder = [...parsed.items].sort((a, b) => a.order - b.order).map((i) => i.key);
          return new Response(JSON.stringify({ ...emptyPayload, customized: true }), { status: 200 });
        }
        return new Response(JSON.stringify(emptyPayload), { status: 200 });
      })
    );

    render(
      <StudentHomeDashboard
        lang="fa"
        isAuthenticated
        context={{}}
        capabilities={{ quiz: true, flashcards: true, mistake_bank: true, learning_notebook: true }}
        chatSessions={[]}
        exams={[]}
        onContinueChat={vi.fn()}
        onContinueExam={vi.fn()}
        onStart={vi.fn()}
        onRequireLogin={vi.fn()}
      />
    );

    await waitFor(() => expect(screen.getByText("تکمیل هویت تحصیلی")).toBeInTheDocument());
    expect(screen.getByText("تکمیل هویت تحصیلی").closest("a")).toHaveAttribute("href", "/app/account/profile");
    expect(screen.getByText("ساخت فلش‌کارت").closest("a")).toHaveAttribute("href", "/app/flashcards");
    expect(screen.getByText("شروع آزمون")).toBeInTheDocument();
    expect(screen.getByText("ورود به بانک اشتباهات").closest("a")).toHaveAttribute("href", "/app/mistakes");
    expect(screen.getByText("بازکردن دفترچه").closest("a")).toHaveAttribute("href", "/app/notebook");
    expect(screen.getByText("منقضی‌شده")).toBeInTheDocument();
    expect(screen.queryByText(/٪/)).not.toBeInTheDocument();

    // Move 2nd widget (continue_learning) up -> swaps with academic_identity
    await user.click(screen.getByRole("button", { name: /شخصی‌سازی داشبورد/ }));
    await user.click(screen.getByRole("button", { name: /جابه‌جایی ادامه بده به بالا/ }));
    await waitFor(() => {
      expect(savedOrder[0]).toBe("continue_learning");
      expect(savedOrder[1]).toBe("academic_identity");
    });
  });
});
