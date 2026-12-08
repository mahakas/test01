import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ADMIN_NAV_CATEGORIES, ADMIN_TAB_KEYS } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";
import AdminParentSchoolPanel from "@/components/AdminParentSchoolPanel";
import ParentSchoolWorkspace from "@/components/ParentSchoolWorkspace";
import { DEFAULT_PREFERENCES } from "@/lib/preferences";

type MockUser = {
  id: string;
  role: string;
  full_name: string;
  plan_code: string;
};

let mockUser: MockUser | null = null;
const mockAuthFetch = vi.fn();

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({
    user: mockUser,
    token: null,
    preferences: DEFAULT_PREFERENCES,
    authReady: true,
    authFetch: mockAuthFetch,
    openLoginModal: vi.fn(),
    requestLogout: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/app/parent/school",
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
    back: vi.fn(),
    prefetch: vi.fn(),
  }),
}));

vi.mock("@/components/NotificationBell", () => ({
  default: () => <span data-testid="notif-bell" />,
}));

function stubAdminFetch() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const method = (init?.method || "GET").toUpperCase();
    if (url.includes("/api/v1/admin/parent-school/overview")) {
      return new Response(
        JSON.stringify({
          courses_total: 2,
          courses_published: 2,
          courses_draft: 0,
          courses_archived: 0,
          lessons_total: 5,
          active_learners: 4,
          completed_lessons_total: 11,
          avg_quiz_score_pct: 88.5,
          advisor_sessions_total: 9,
        }),
        { status: 200 },
      );
    }
    if (url.includes("/api/v1/admin/parent-school/courses") && method === "GET") {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              id: "c-exam",
              slug: "exam-calm-support",
              title_fa: "همراهی آرام در فصل امتحانات",
              subtitle_fa: "کاهش اضطراب امتحان",
              description_md: "",
              category: "exam_anxiety",
              age_group: "high_school",
              min_grade: 7,
              max_grade: 12,
              estimated_minutes: 25,
              difficulty: "beginner",
              allowed_plans: [],
              status: "published",
              is_featured: true,
              author_name: "تیم درسیار",
              lesson_count: 3,
              learner_count: 4,
            },
          ],
        }),
        { status: 200 },
      );
    }
    if (url.includes("/api/v1/admin/parent-school/seed-samples") && method === "POST") {
      return new Response(JSON.stringify({ created_courses: 2, created_lessons: 5 }), { status: 200 });
    }
    if (url.includes("/api/v1/admin/parent-school/advisor/safety-test") && method === "POST") {
      return new Response(
        JSON.stringify({
          flag: "crisis_referral",
          severity: "critical",
          bypass_llm: true,
          notice_fa: "نشانهٔ وضعیت بحرانی تشخیص داده شد. فوری با ۱۲۳ تماس بگیرید.",
          hotlines: [
            { name: "اورژانس اجتماعی", number: "123", note: "۲۴ساعته" },
            { name: "صدای مشاور", number: "1480", note: "رایگان" },
          ],
        }),
        { status: 200 },
      );
    }
    return new Response("{}", { status: 200 });
  });
}

describe("Phase 12 — Parent School CMS, Guardian Learning & Safety Guard", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    mockAuthFetch.mockReset();
    mockUser = null;
  });

  it("registers parent_school as the 26th admin tab synced 1:1 across nav and metadata", () => {
    const navKeys = ADMIN_NAV_CATEGORIES.flatMap((c) => c.items.map((i) => i.key));
    expect(ADMIN_TAB_KEYS).toContain("parent_school");
    expect(ADMIN_TAB_KEYS).toHaveLength(26);
    expect(new Set(navKeys)).toEqual(new Set(ADMIN_TAB_KEYS));
    expect(new Set(Object.keys(ADMIN_TAB_METADATA))).toEqual(new Set(ADMIN_TAB_KEYS));
  });

  it("renders AdminParentSchoolPanel KPIs, seeds sample courses, and evaluates crisis safety lab", async () => {
    stubAdminFetch();
    render(
      <AdminParentSchoolPanel authHeaders={{ "X-Admin-Username": "admin" }} onUnauthorized={vi.fn()} />,
    );

    await waitFor(() => {
      expect(screen.getByText("همراهی آرام در فصل امتحانات")).toBeInTheDocument();
      expect(screen.getByText("88.5%")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /درج دوره‌های نمونه/ }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/2 دوره نمونه/);
    });

    fireEvent.click(screen.getByRole("button", { name: /آزمایشگاه ایمنی مشاور والدین/ }));
    fireEvent.click(screen.getByRole("button", { name: /سناریوی بحران/ }));

    await waitFor(() => {
      expect(screen.getByText("crisis_referral")).toBeInTheDocument();
      expect(screen.getByText(/اورژانس اجتماعی \(123\)/)).toBeInTheDocument();
    });
  });

  it("blocks student role from ParentSchoolWorkspace with Persian role guard", () => {
    mockUser = { id: "u-stu", role: "student", full_name: "دانش‌آموز", plan_code: "premium" };
    render(<ParentSchoolWorkspace />);
    expect(screen.getByRole("alert")).toHaveTextContent(/دسترسی ویژهٔ حساب والد/);
  });

  it("lets guardian open a course, complete a checklist lesson, and receive crisis hotlines in Parent Advisor", async () => {
    mockUser = { id: "u-grd", role: "guardian", full_name: "والد نمونه", plan_code: "basic" };
    mockAuthFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.startsWith("/api/v1/parent/school/courses?")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      if (url === "/api/v1/parent/school/courses") {
        return new Response(
          JSON.stringify({
            total: 2,
            items: [
              {
                id: "c1",
                slug: "exam-calm-support",
                title_fa: "همراهی آرام در فصل امتحانات",
                subtitle_fa: "کاهش استرس شب امتحان",
                description_md: "",
                cover_image_url: null,
                category: "exam_anxiety",
                age_group: "high_school",
                min_grade: 7,
                max_grade: 12,
                estimated_minutes: 25,
                difficulty: "beginner",
                allowed_plans: [],
                status: "published",
                is_featured: true,
                author_name: "درسیار",
                safety_disclaimer_fa: "جنبه آموزشی دارد.",
                lesson_count: 1,
                completed_lessons: 0,
                progress_pct: 0,
                is_completed: false,
                has_access: true,
                access_reason_fa: null,
                recommended_for_child: true,
              },
              {
                id: "c2",
                slug: "independent-study-habits",
                title_fa: "ساخت عادت مطالعه مستقل",
                subtitle_fa: "ویژه بسته‌های بالاتر",
                description_md: "",
                cover_image_url: null,
                category: "study_habits",
                age_group: "elementary",
                min_grade: 1,
                max_grade: 9,
                estimated_minutes: 20,
                difficulty: "intermediate",
                allowed_plans: ["professional", "premium"],
                status: "published",
                is_featured: false,
                author_name: "درسیار",
                safety_disclaimer_fa: "جنبه آموزشی دارد.",
                lesson_count: 2,
                completed_lessons: 0,
                progress_pct: 0,
                is_completed: false,
                has_access: false,
                access_reason_fa: "نیاز به ارتقای بسته",
                recommended_for_child: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/parent/school/progress/summary") {
        return new Response(
          JSON.stringify({
            courses_published: 2,
            courses_started: 0,
            courses_completed: 0,
            completed_courses: [],
            lessons_completed: 0,
            total_study_minutes: 0,
            avg_quiz_score_pct: null,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/parent/me") {
        return new Response(JSON.stringify({ linked_students: [] }), { status: 200 });
      }
      if (url === "/api/v1/parent/school/courses/c1") {
        return new Response(
          JSON.stringify({
            course: {
              id: "c1",
              slug: "exam-calm-support",
              title_fa: "همراهی آرام در فصل امتحانات",
              subtitle_fa: "کاهش استرس شب امتحان",
              description_md: "",
              cover_image_url: null,
              category: "exam_anxiety",
              age_group: "high_school",
              min_grade: 7,
              max_grade: 12,
              estimated_minutes: 25,
              difficulty: "beginner",
              allowed_plans: [],
              status: "published",
              is_featured: true,
              author_name: "درسیار",
              safety_disclaimer_fa: "جنبه آموزشی دارد.",
              lesson_count: 1,
              completed_lessons: 0,
              progress_pct: 0,
              is_completed: false,
              has_access: true,
              access_reason_fa: null,
              recommended_for_child: true,
            },
            lessons: [
              {
                id: "l1",
                course_id: "c1",
                title_fa: "تشخیص نشانه‌های اضطراب",
                summary_fa: "مرز نگرانی طبیعی",
                content_type: "checklist",
                body_md: "ابتدا احساس فرزندتان را بشنوید.",
                media_url: null,
                media_kind: null,
                attachment_url: null,
                attachment_title_fa: null,
                checklist: [{ id: "k1", text: "خواب کافی در هفته امتحان" }],
                quiz: [],
                quiz_count: 0,
                checklist_count: 1,
                duration_minutes: 8,
                sort_order: 1,
                is_preview: true,
                locked: false,
                progress: null,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/parent/school/lessons/l1/progress" && method === "PUT") {
        return new Response(
          JSON.stringify({
            lesson: {
              id: "l1",
              course_id: "c1",
              title_fa: "تشخیص نشانه‌های اضطراب",
              summary_fa: "مرز نگرانی طبیعی",
              content_type: "checklist",
              body_md: "ابتدا احساس فرزندتان را بشنوید.",
              media_url: null,
              media_kind: null,
              attachment_url: null,
              attachment_title_fa: null,
              checklist: [{ id: "k1", text: "خواب کافی در هفته امتحان" }],
              quiz: [],
              quiz_count: 0,
              checklist_count: 1,
              duration_minutes: 8,
              sort_order: 1,
              is_preview: true,
              locked: false,
              progress: {
                status: "completed",
                checked_items: ["k1"],
                quiz_answers: {},
                quiz_score_pct: null,
                quiz_attempts: 0,
                time_spent_seconds: 120,
                reflection_note: null,
                completed_at: "2026-12-06T20:00:00Z",
              },
            },
            course_progress: {
              lesson_count: 1,
              completed_lessons: 1,
              progress_pct: 100,
              is_completed: true,
            },
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/parent/school/advisor/ask" && method === "POST") {
        return new Response(
          JSON.stringify({
            agent_key: "parent_advisor",
            trace_id: "t-1",
            mode: "safety_guard",
            safety_flag: "crisis_referral",
            safety_severity: "critical",
            safety_notice_fa: "لطفاً همین حالا با خطوط امدادی تماس بگیرید.",
            hotlines: [
              { name: "اورژانس اجتماعی", number: "123", note: "۲۴ساعته" },
              { name: "صدای مشاور", number: "1480", note: "رایگان" },
            ],
            child_label: null,
            answer_fa: "لطفاً با اورژانس اجتماعی ۱۲۳ تماس بگیرید.",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(<ParentSchoolWorkspace />);

    await waitFor(() => {
      expect(screen.getByText("همراهی آرام در فصل امتحانات")).toBeInTheDocument();
      expect(screen.getByText("پیشنهادی برای فرزند شما")).toBeInTheDocument();
      expect(screen.getByText(/ویژه حرفه‌ای \/ ویژه/)).toBeInTheDocument();
      const courseRatio = screen.getByText("0 / 2");
      expect(courseRatio.tagName.toLowerCase()).toBe("bdi");
      expect(courseRatio).toHaveAttribute("dir", "ltr");
    });

    // Open course and complete checklist lesson
    fireEvent.click(screen.getByRole("button", { name: "شروع دوره" }));
    await waitFor(() => {
      expect(screen.getByText("خواب کافی در هفته امتحان")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /تکمیل این درس/ }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/با موفقیت تکمیل/);
      expect(screen.getByText("100%")).toBeInTheDocument();
    });

    // Open Parent Advisor and verify crisis safety alert + hotlines
    fireEvent.click(screen.getByRole("button", { name: /مشاور هوشمند والدین/ }));
    const input = screen.getByLabelText("پرسش از مشاور هوشمند والدین");
    fireEvent.change(input, { target: { value: "فرزندم درباره خودکشی حرف زد" } });
    fireEvent.click(screen.getByRole("button", { name: /ارسال/ }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/خطوط امدادی/);
      expect(screen.getByRole("link", { name: /اورژانس اجتماعی: 123/ })).toHaveAttribute("href", "tel:123");
      expect(screen.getByRole("link", { name: /صدای مشاور: 1480/ })).toHaveAttribute("href", "tel:1480");
    });
  });
});
