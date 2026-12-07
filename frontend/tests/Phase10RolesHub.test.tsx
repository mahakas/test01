import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdminClassroomsPanel from "@/components/AdminClassroomsPanel";
import InteractiveWhiteboard from "@/components/InteractiveWhiteboard";
import NotificationBell from "@/components/NotificationBell";
import NotificationsWorkspace from "@/components/NotificationsWorkspace";
import TeacherWorkspace from "@/components/TeacherWorkspace";
import TodayWidget from "@/components/widgets/TodayWidget";

const mockAuthFetch = vi.fn();
const mockOpenLoginModal = vi.fn();
let mockUser: { id: string; full_name: string; role: string } | null = null;

vi.mock("@/components/AppProvider", () => ({
  useApp: () => ({
    user: mockUser,
    authReady: true,
    authFetch: mockAuthFetch,
    openLoginModal: mockOpenLoginModal,
  }),
  useAppContext: () => ({
    user: mockUser,
    authReady: true,
    authFetch: mockAuthFetch,
    openLoginModal: mockOpenLoginModal,
  }),
}));

describe("Phase 10 — Roles, Planner, Whiteboard & Notifications UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUser = null;
  });

  it("NotificationBell shows unread badge and loads preview on click", async () => {
    mockUser = { id: "u1", full_name: "سارا", role: "student" };
    mockAuthFetch.mockImplementation(async (url: string) => {
      if (url.includes("/unread-count")) {
        return new Response(JSON.stringify({ unread_count: 3 }), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          unread_count: 3,
          items: [
            {
              id: "n1",
              category: "classroom",
              title: "تکلیف مثلثات",
              body: "در کلاس ریاضی ثبت شد.",
              severity: "info",
              action_url: "/app/classes",
              is_read: false,
              created_at: "2026-12-06T12:00:00Z",
            },
          ],
        }),
        { status: 200 },
      );
    });

    render(<NotificationBell />);
    await waitFor(() => {
      expect(screen.getByTestId("notification-unread-badge")).toHaveTextContent("3");
    });

    fireEvent.click(screen.getByRole("button", { name: "مرکز اعلان‌ها" }));
    await waitFor(() => {
      expect(screen.getByText("تکلیف مثلثات")).toBeInTheDocument();
    });
  });

  it("NotificationsWorkspace renders channel opt-out badge and submits 2-way parent code", async () => {
    mockUser = { id: "st1", full_name: "سارا", role: "student" };
    mockAuthFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/notifications?")) {
        return new Response(
          JSON.stringify({
            unread_count: 1,
            items: [
              {
                id: "n1",
                category: "usage_alerts",
                title: "هشدار مصرف",
                body: "مصرف شما به ۸۰٪ رسید",
                severity: "warning",
                action_url: null,
                is_read: false,
                created_at: "2026-12-06T12:00:00Z",
                deliveries: [
                  { id: "d1", channel: "in_app", status: "sent", detail: null },
                  { id: "d2", channel: "email", status: "skipped_preference", detail: "preference_off:email_updates" },
                ],
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/parent/student/links") {
        return new Response(
          JSON.stringify({
            items: [
              {
                link_id: "lnk-1",
                guardian_name: "مریم احمدی",
                guardian_phone_masked: "0912***3001",
                relationship_label: "مادر",
                status: "pending_student",
                daily_credit_limit: null,
                monthly_credit_limit: null,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/respond") && init?.method === "POST") {
        return new Response(JSON.stringify({ link: { status: "active" } }), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    });

    render(<NotificationsWorkspace />);
    await waitFor(() => {
      expect(screen.getByText(/ایمیل: خاموش در تنظیمات/)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("کد تأیید ۶ رقمی اتصال والد"), {
      target: { value: "482910" },
    });
    fireEvent.click(screen.getByRole("button", { name: /تأیید/ }));

    await waitFor(() => {
      expect(mockAuthFetch).toHaveBeenCalledWith(
        "/api/v1/parent/student/links/lnk-1/respond",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ action: "approve", code: "482910" }),
        }),
      );
    });
  });

  it("TeacherWorkspace blocks student role cleanly and renders teacher classrooms", async () => {
    mockUser = { id: "st1", full_name: "سارا", role: "student" };
    const { rerender } = render(<TeacherWorkspace />);
    expect(screen.getByRole("alert")).toHaveTextContent(/معلم/);

    mockUser = { id: "t1", full_name: "استاد رضایی", role: "teacher" };
    mockAuthFetch.mockImplementation(async (url: string) => {
      if (url === "/api/v1/teacher/me") {
        return new Response(
          JSON.stringify({
            classrooms: [
              {
                id: "rm1",
                title: "فیزیک دهم — الف",
                description: "",
                subject_title: "فیزیک ۱",
                grade_number: 10,
                book_id: 1,
                book_title: "فیزیک ۱",
                join_code: "DR-XYZ123",
                is_active: true,
                is_archived: false,
                max_members: 40,
                member_count: 12,
                assignment_count: 3,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/report")) {
        return new Response(
          JSON.stringify({
            summary: {
              active_students: 12,
              assignments_count: 3,
              submissions_count: 30,
              submission_rate_pct: 83.3,
              class_avg_out_of_20: 17.4,
            },
            weak_skills: [{ skill_key: "chapter:2", avg_p_know: 0.41, student_count: 10 }],
            students: [],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });

    rerender(<TeacherWorkspace />);
    await waitFor(() => {
      expect(screen.getByText("DR-XYZ123")).toBeInTheDocument();
    });
  });

  it("InteractiveWhiteboard exports PNG Blob to /api/v1/tutor/ask-image", async () => {
    const onAnswer = vi.fn();
    const fetchSpy = vi.fn(async () =>
      new Response(JSON.stringify({ answer: "پاسخ: x = 4" }), { status: 200 }),
    );
    const proto = HTMLCanvasElement.prototype;
    const origCtx = proto.getContext;
    const origToBlob = proto.toBlob;
    proto.getContext = vi.fn(() => ({
      save: vi.fn(),
      restore: vi.fn(),
      fillRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      lineCap: "round",
      lineJoin: "round",
      globalAlpha: 1,
    })) as unknown as typeof proto.getContext;
    proto.toBlob = vi.fn((cb: BlobCallback) => {
      cb(new Blob([new Uint8Array([137, 80, 78, 71])], { type: "image/png" }));
    });

    try {
      render(
        <InteractiveWhiteboard
          bookId={7}
          gradeNumber={10}
          majorCode="math"
          authFetch={fetchSpy}
          onAnswer={onAnswer}
        />,
      );
      const canvas = screen.getByTestId("interactive-whiteboard").querySelector("canvas")!;
      fireEvent.pointerDown(canvas, { clientX: 10, clientY: 10, pointerId: 1 });
      fireEvent.pointerMove(canvas, { clientX: 50, clientY: 50, pointerId: 1 });
      fireEvent.pointerUp(canvas, { pointerId: 1 });

      const sendBtn = screen.getByRole("button", { name: /ارسال به حلّال تصویری/ });
      expect(sendBtn).not.toBeDisabled();
      fireEvent.click(sendBtn);

      await waitFor(() => {
        expect(fetchSpy).toHaveBeenCalledWith(
          "/api/v1/tutor/ask-image",
          expect.objectContaining({ method: "POST" }),
        );
        expect(onAnswer).toHaveBeenCalledWith("پاسخ: x = 4", expect.stringContaining("تخته سفید"));
      });
    } finally {
      proto.getContext = origCtx;
      proto.toBlob = origToBlob;
    }
  });

  it("TodayWidget renders planner task summary and exam countdown linking to /app/planner", () => {
    render(
      <TodayWidget
        lang="fa"
        isAuthenticated
        dueFlashcards={0}
        unresolvedMistakes={0}
        activeExamsCount={0}
        firstActiveExamId={null}
        flashcardsEnabled={true}
        mistakeBankEnabled={true}
        plannedTasksTotal={4}
        plannedTasksDone={2}
        plannedMinutesToday={90}
        nextExam={{ title: "امتحان ریاضی", exam_date: "2026-12-16", days_left: 10 }}
        onContinueExam={() => {}}
      />,
    );
    const links = screen.getAllByRole("link");
    expect(links.some((l) => l.getAttribute("href") === "/app/planner")).toBe(true);
    expect(screen.getByText(/امتحان ریاضی/)).toBeInTheDocument();
  });

  it("AdminClassroomsPanel loads overview KPIs and classroom supervision table", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/overview")) {
        return new Response(
          JSON.stringify({
            classrooms_total: 4,
            classrooms_active: 3,
            active_members: 48,
            assignments_total: 12,
            submissions_total: 90,
            graded_submissions: 72,
            parent_links_active: 15,
            parent_links_pending: 2,
            notifications_total: 120,
            deliveries_sent: 105,
            deliveries_skipped: 15,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/parent-links")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          items: [
            {
              id: "c1",
              title: "شیمی یازدهم",
              teacher_name: "استاد نادری",
              join_code: "DR-CHM111",
              grade_number: 11,
              member_count: 18,
              assignment_count: 4,
              is_active: true,
              is_archived: false,
            },
          ],
        }),
        { status: 200 },
      );
    });
    try {
      render(<AdminClassroomsPanel authHeaders={{ Authorization: "Bearer adm" }} />);
      await waitFor(() => {
        expect(screen.getByText("شیمی یازدهم")).toBeInTheDocument();
        expect(screen.getByText("DR-CHM111")).toBeInTheDocument();
      });
    } finally {
      fetchMock.mockRestore();
    }
  });
});
