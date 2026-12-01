import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LearningProgressWorkspace from "@/components/LearningProgressWorkspace";
import type { LearningProgressChapterOverview, LearningProgressOverview } from "@/lib/learningProgress";

const authFetchMock = vi.hoisted(() => vi.fn());

vi.mock("@/components/AppProvider", () => ({
  // stable reference: AppProvider's real authFetch is a useCallback — an
  // unstable mock would retrigger the data-loading effect on every render
  useAppContext: () => ({ authFetch: authFetchMock }),
}));

vi.mock("@/components/BookGradePicker", () => ({
  default: ({ onChange }: { onChange: (bookId: number) => void }) => (
    <button type="button" onClick={() => onChange(7)}>
      انتخاب کتاب آزمایشی
    </button>
  ),
}));

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const OVERVIEW: LearningProgressOverview = {
  book: { id: 7, title: "فیزیک دهم" },
  academic_year_code: null,
  eligible_objectives: 4,
  objectives_with_evidence: 2,
  objectives_without_evidence: 2,
  evidence_records: 3,
  unverifiable_evidence_records: 0,
  coverage_percent: 50,
  coverage_available: true,
  chapters: [
    {
      chapter_id: 11,
      code: "ch-1",
      title: "فصل یکم: نوسان‌گرها",
      unit_type: "chapter",
      eligible_objectives: 4,
      objectives_with_evidence: 2,
      evidence_records: 3,
      coverage_percent: 50,
    },
  ],
  unverifiable_objectives: [],
};

const CHAPTER: LearningProgressChapterOverview = {
  book: { id: 7, title: "فیزیک دهم" },
  chapter: { chapter_id: 11, code: "ch-1", title: "فصل یکم: نوسان‌گرها" },
  eligible_objectives: 4,
  objectives_with_evidence: 2,
  objectives_without_evidence: 2,
  evidence_records: 3,
  coverage_percent: 50,
  objectives: [
    {
      id: 1,
      code: "obj-1",
      title: "توصیف حرکت نوسانی",
      competency_type: "knowledge",
      assessment_profile: "mixed",
      unit: { id: 11, code: "ch-1", title: "فصل یکم", type: "chapter" },
      subject: { code: "phys", title: "فیزیک" },
      status: "evidence_recorded",
      evidence_count: 2,
      latest_observed_at: "2026-11-25T09:00:00+00:00",
      source_summary: [
        { source_type: "reading", count: 1 },
        { source_type: "self_assessment", count: 1 },
      ],
    },
    {
      id: 2,
      code: "obj-2",
      title: "تحلیل انرژی نوسان‌گر",
      competency_type: "performance",
      assessment_profile: "performance",
      unit: { id: 12, code: "le-1", title: "درس اول", type: "lesson" },
      subject: { code: "phys", title: "فیزیک" },
      status: "no_evidence",
      evidence_count: 0,
      latest_observed_at: null,
      source_summary: [],
    },
  ],
  pagination: { limit: 20, offset: 0, total: 2, has_more: false },
};

beforeEach(() => {
  authFetchMock.mockReset();
});

describe("LearningProgressWorkspace", () => {
  it("loads the overview after a book is picked and renders coverage counters", async () => {
    authFetchMock.mockResolvedValueOnce(jsonResponse(OVERVIEW));
    render(<LearningProgressWorkspace />);
    await userEvent.click(screen.getByRole("button", { name: "انتخاب کتاب آزمایشی" }));
    await waitFor(() => expect(authFetchMock).toHaveBeenCalledWith("/api/v1/learning-progress/books/7"));
    expect(await screen.findByText("فیزیک دهم")).toBeInTheDocument();
    expect(screen.getByText(/پوشش شواهد: ۵۰٪/)).toBeInTheDocument();
    expect(screen.getAllByText(/اهداف دارای شاهد: ۲/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/اهداف بدون شاهد: ۲/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/رکوردهای شواهد: ۳/).length).toBeGreaterThanOrEqual(1);
    // the mastery disclaimer is explicit and no mastery percentage appears
    expect(screen.getByText(/به معنی «تسلط تأییدشده» نیست/)).toBeInTheDocument();
    expect(screen.queryByText(/تسلط:/)).not.toBeInTheDocument();
  });

  it("opens a chapter and lists objectives with evidence states and safe sources", async () => {
    authFetchMock
      .mockResolvedValueOnce(jsonResponse(OVERVIEW))
      .mockResolvedValueOnce(jsonResponse(CHAPTER));
    render(<LearningProgressWorkspace />);
    await userEvent.click(screen.getByRole("button", { name: "انتخاب کتاب آزمایشی" }));
    const openButtons = await screen.findAllByRole("button", { name: "مشاهدهٔ اهداف آموزشی" });
    await userEvent.click(openButtons[0]);
    expect(authFetchMock).toHaveBeenCalledWith(
      "/api/v1/learning-progress/books/7/chapters/11?limit=20&offset=0",
    );
    expect(await screen.findByText("توصیف حرکت نوسانی")).toBeInTheDocument();
    expect(screen.getByText(/شاهد ثبت‌شده · ۲/)).toBeInTheDocument();
    expect(screen.getByText("بدون شاهد")).toBeInTheDocument();
    expect(screen.getByText(/خودارزیابی: ۱/)).toBeInTheDocument();
    expect(screen.queryByText(/امتیاز|نمره|rubric/i)).not.toBeInTheDocument();
  });

  it("shows an error with retry when the API fails", async () => {
    authFetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: "کتاب آماده و منتشرشده یافت نشد." }, 404),
    );
    render(<LearningProgressWorkspace />);
    await userEvent.click(screen.getByRole("button", { name: "انتخاب کتاب آزمایشی" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("کتاب آماده و منتشرشده یافت نشد.");
    expect(screen.getByRole("button", { name: "تلاش دوباره" })).toBeInTheDocument();
  });

  it("shows the no-structure empty state without a percentage", async () => {
    authFetchMock.mockResolvedValueOnce(
      jsonResponse({
        ...OVERVIEW,
        eligible_objectives: 0,
        objectives_with_evidence: 0,
        objectives_without_evidence: 0,
        evidence_records: 0,
        coverage_percent: null,
        coverage_available: false,
        message: "برای این کتاب هنوز درس یا پیوند هدف یادگیری وارد نشده است.",
        chapters: [],
      }),
    );
    render(<LearningProgressWorkspace />);
    await userEvent.click(screen.getByRole("button", { name: "انتخاب کتاب آزمایشی" }));
    expect(
      await screen.findByText(/هنوز درس یا پیوند هدف یادگیری وارد نشده است/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/پوشش شواهد:/)).not.toBeInTheDocument();
    expect(await screen.findByText(/هنوز فصلی با هدف آموزشی/)).toBeInTheDocument();
  });
});
