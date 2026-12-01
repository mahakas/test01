import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LearningAnalyticsWorkspace from "@/components/LearningAnalyticsWorkspace";
import type { LearningAnalyticsPayload } from "@/lib/learningAnalytics";

const authFetchMock = vi.hoisted(() => vi.fn());

vi.mock("@/components/AppProvider", () => ({
  // stable reference: AppProvider's real authFetch is a useCallback — an
  // unstable mock would retrigger the data-loading effect on every render
  useAppContext: () => ({ authFetch: authFetchMock }),
}));

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const PAYLOAD: LearningAnalyticsPayload = {
  range: { days: 30, start: "2026-10-27T20:30:00+00:00", end: "2026-11-26T20:30:00+00:00", timezone: "Asia/Tehran" },
  summary: {
    total_events: 7,
    flashcard_reviews: 3,
    exam_submissions: 2,
    exercise_answers: 2,
    active_days: 3,
    distinct_reviewed_cards: 2,
  },
  daily: [
    { date: "2026-11-23", flashcard_reviews: 2, exam_submissions: 0, exercise_answers: 0, other_activities: 1, total: 3 },
    { date: "2026-11-24", flashcard_reviews: 0, exam_submissions: 0, exercise_answers: 0, other_activities: 0, total: 0 },
    { date: "2026-11-25", flashcard_reviews: 1, exam_submissions: 2, exercise_answers: 2, other_activities: 0, total: 5 },
  ],
  timeline: [
    {
      event_id: "evt-1",
      event_type: "exam_submitted",
      event_label: "ثبت آزمون",
      occurred_at: "2026-11-25T17:00:00+00:00",
      source: "exam_service",
      entity_type: "exam_session",
      entity_id: "exam-uuid-1",
    },
    {
      event_id: "evt-2",
      event_type: "flashcard_reviewed",
      event_label: "مرور فلش‌کارت",
      occurred_at: "2026-11-25T09:00:00+00:00",
      source: "flashcard_service",
      entity_type: "flashcard",
      entity_id: "33",
    },
    {
      event_id: "evt-3",
      event_type: "mistake_created",
      event_label: "ایجاد اشتباه",
      occurred_at: "2026-11-24T10:00:00+00:00",
      source: "mistake_bank_service",
      entity_type: "mistake",
      entity_id: "77",
    },
    {
      event_id: "evt-5",
      event_type: "learning_evidence_recorded",
      event_label: "ثبت شاهد یادگیری",
      occurred_at: "2026-11-23T12:00:00+00:00",
      source: "mastery_service",
      entity_type: "learning_evidence",
      entity_id: "12",
    },
  ],
  timeline_has_more: true,
  timeline_next_before: "2026-11-24T10:00:00+00:00",
  timeline_next_before_id: "row-3",
};

const NEXT_PAGE = {
  items: [
    {
      event_id: "evt-4",
      event_type: "flashcard_reviewed",
      event_label: "مرور فلش‌کارت",
      occurred_at: "2026-11-23T08:00:00+00:00",
      source: "flashcard_service",
      entity_type: "flashcard",
      entity_id: "34",
    },
  ],
  has_more: false,
  next_before: null,
  next_before_id: null,
};

beforeEach(() => {
  authFetchMock.mockReset();
  authFetchMock.mockImplementation(async (input: string) => {
    const url = String(input);
    if (url.startsWith("/api/v1/learning-analytics/events")) return jsonResponse(NEXT_PAGE);
    return jsonResponse(PAYLOAD);
  });
});

describe("LearningAnalyticsWorkspace", () => {
  it("renders summary cards from the real API payload", async () => {
    render(<LearningAnalyticsWorkspace />);
    // unique per-card test ids avoid ambiguous "مرور فلش‌کارت" matches
    expect(await screen.findByTestId("summary-مجموع فعالیت‌ها")).toHaveTextContent("۷");
    expect(screen.getByTestId("summary-روزهای فعال").textContent).toBe("۳");
    expect(screen.getByTestId("summary-کارت مرورشده (متمایز)").textContent).toBe("۲");
    expect(screen.getByTestId("summary-مرور فلش‌کارت").textContent).toBe("۳");
    expect(screen.getByTestId("summary-آزمون ثبت‌شده").textContent).toBe("۲");
    // Phase 12: the new practice-answer card renders from the additive field
    expect(screen.getByTestId("summary-پاسخ تمرین").textContent).toBe("۲");
    // only ONE combined request, with default range 30
    expect(authFetchMock).toHaveBeenCalledTimes(1);
    expect(authFetchMock.mock.calls[0][0]).toBe("/api/v1/learning-analytics?days=30");
  });

  it("changes the range without a page reload and re-queries the API", async () => {
    const user = userEvent.setup();
    render(<LearningAnalyticsWorkspace />);
    await screen.findByTestId("summary-مجموع فعالیت‌ها");
    await user.click(screen.getByRole("button", { name: "۷ روز" }));
    await waitFor(() => {
      expect(authFetchMock).toHaveBeenLastCalledWith("/api/v1/learning-analytics?days=7");
    });
  });

  it("maps chart data including zero days", async () => {
    render(<LearningAnalyticsWorkspace />);
    await screen.findByText("فعالیت‌های اخیر");
    const svg = document.querySelector('svg[role="img"]');
    expect(svg).not.toBeNull();
    const day24 = document.querySelector('[data-testid="chart-day-2026-11-24"]');
    expect(day24?.getAttribute("data-total")).toBe("0"); // missing day = zero
    const day25 = document.querySelector('[data-testid="chart-day-2026-11-25"]');
    expect(day25?.getAttribute("data-total")).toBe("5");
  });

  it("shows the loading state before the API resolves", async () => {
    authFetchMock.mockImplementation(() => new Promise(() => undefined)); // never settles
    render(<LearningAnalyticsWorkspace />);
    expect(screen.getByText(/در حال بارگذاری تحلیل یادگیری/)).toBeInTheDocument();
  });

  it("shows the empty state for an empty ledger window", async () => {
    authFetchMock.mockImplementation(async () =>
      jsonResponse({
        ...PAYLOAD,
        summary: { total_events: 0, flashcard_reviews: 0, exam_submissions: 0, exercise_answers: 0, active_days: 0, distinct_reviewed_cards: 0 },
        timeline: [],
        timeline_has_more: false,
        timeline_next_before: null,
        timeline_next_before_id: null,
      }),
    );
    render(<LearningAnalyticsWorkspace />);
    expect(await screen.findByText(/هنوز فعالیتی در/)).toBeInTheDocument();
  });

  it("shows the error state with a retry button on API failure", async () => {
    authFetchMock.mockImplementation(async () =>
      jsonResponse({ detail: "بازهٔ زمانی باید یکی از مقادیر ۷، ۳۰ یا ۹۰ روز باشد." }, 422),
    );
    const user = userEvent.setup();
    render(<LearningAnalyticsWorkspace />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/بازهٔ زمانی/);
    await user.click(screen.getByRole("button", { name: /تلاش دوباره/ }));
    expect(authFetchMock).toHaveBeenCalledTimes(2);
  });

  it("paginates the timeline via the keyset cursor without duplicates", async () => {
    const user = userEvent.setup();
    render(<LearningAnalyticsWorkspace />);
    expect(await screen.findByText("فعالیت‌های اخیر")).toBeInTheDocument();
    expect(document.body.textContent).toContain("کارت مرور · ۳۳");
    const loadMore = screen.getByRole("button", { name: /نمایش فعالیت‌های بیشتر/ });
    await user.click(loadMore);
    await waitFor(() => expect(document.body.textContent).toContain("کارت مرور · ۳۴"));
    // second page call used the cursor from the first response
    const pageCall = authFetchMock.mock.calls.find((c) => String(c[0]).includes("events"))![0] as string;
    expect(pageCall).toContain("before=");
    expect(pageCall).toContain("before_id=");
    // no cross-user data: only event ids from the API payload appear
    expect(document.body.textContent).not.toContain("user-");
    expect(authFetchMock.mock.calls.every((c) => !(String(c[0]).includes("user_id")))).toBe(true);
  });

  it("never renders private payloads (provenance / idempotency keys)", async () => {
    render(<LearningAnalyticsWorkspace />);
    await screen.findByText("فعالیت‌های اخیر");
    expect(document.body.textContent).not.toContain("provenance");
    expect(document.body.textContent).not.toContain("idempotency");
    expect(document.body.textContent).not.toContain("source_reference");
  });
});
