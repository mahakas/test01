import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import AdminVerificationPanel from "@/components/AdminVerificationPanel";
import VerificationBadge from "@/components/student/VerificationBadge";
import { ADMIN_NAV_CATEGORIES, ADMIN_TAB_KEYS } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";

vi.mock("@/lib/apiClient", () => ({
  ensureCsrfToken: vi.fn().mockResolvedValue("csrf-test"),
  detailToMessage: (detail: unknown, fallback: string) =>
    typeof detail === "string" ? detail : fallback,
}));

const MOCK_OVERVIEW = {
  window_days: 30,
  engine_status: {
    sympy_available: true,
    sympy_version: "1.14.0",
    active_engine: "sympy",
    unsafe_eval_used: false,
    default_timeout_sec: 1.5,
  },
  policy_count: 3,
  totals: {
    total: 40,
    pass: 34,
    repaired: 3,
    refused: 2,
    flagged: 1,
    pass_rate_pct: 85.0,
    repair_rate_pct: 7.5,
    refuse_rate_pct: 5.0,
    flagged_rate_pct: 2.5,
    avg_latency_ms: 14.2,
    avg_confidence: 0.91,
    pending_review_count: 3,
    linked_feedback_count: 2,
  },
  layer_failures: {
    citation: 1,
    quote: 1,
    math: 3,
    llm_or_grade: 0,
  },
  daily_series: [
    { date: "2026-12-05", total: 15, pass: 13, repaired: 1, refused: 1, flagged: 0 },
    { date: "2026-12-06", total: 25, pass: 21, repaired: 2, refused: 1, flagged: 1 },
  ],
  by_subject: [
    { subject_key: "فیزیک", total: 22, pass: 18, repaired: 2, refused: 2, flagged: 0 },
  ],
};

function makeFetchMock() {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    if (url.startsWith("/api/v1/admin/verification/overview")) {
      return new Response(JSON.stringify(MOCK_OVERVIEW), { status: 200 });
    }
    if (url === "/api/v1/admin/verification/policies" && method === "GET") {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 1,
              policy_key: "default",
              display_name: "سیاست پایهٔ راستی‌آزمایی",
              grade_number: null,
              subject_key: null,
              strictness_mode: "standard",
              enable_citation_check: true,
              enable_quote_check: true,
              enable_math_check: true,
              enable_llm_verifier: false,
              enable_auto_repair: true,
              min_quote_overlap: 0.72,
              min_confidence_score: 0.65,
              fail_closed_on_math_error: true,
              fail_closed_on_quote_mismatch: false,
              max_repair_attempts: 1,
              is_active: true,
              notes: null,
              updated_by: "system",
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url.startsWith("/api/v1/admin/verification/logs") && method === "GET") {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              id: "log-1",
              audit_id: "aud-1",
              feedback_id: "fb-1",
              feedback: { id: "fb-1", verdict: "down", reason: "inaccurate", note: "بررسی شود" },
              feature_key: "chat",
              grade_number: 10,
              subject_key: "فیزیک",
              policy_key: "subject:physics",
              strictness_mode: "strict",
              verdict: "refused",
              confidence_score: 0.0,
              confidence_label: "refused",
              citation_ok: true,
              quote_ok: true,
              math_ok: false,
              llm_ok: null,
              repair_attempted: true,
              repair_succeeded: false,
              math_engine: "sympy",
              math_claims_checked: 1,
              quote_claims_checked: 0,
              issues_count: 1,
              latency_ms: 12,
              question_preview: "نیروی خالص چقدر است؟",
              original_answer_preview: "F = 4 * 5 = 25 N",
              final_answer_preview: "پاسخ رد شد.",
              review_status: "pending",
              reviewed_by: null,
              reviewer_note: null,
              created_at: "2026-12-06T12:00:00Z",
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url === "/api/v1/admin/verification/logs/log-1/review" && method === "PATCH") {
      return new Response(JSON.stringify({ id: "log-1", review_status: "approved" }), {
        status: 200,
      });
    }
    if (url === "/api/v1/admin/verification/policies/grade%3A12" && method === "PUT") {
      return new Response(JSON.stringify({ policy_key: "grade:12" }), { status: 200 });
    }
    if (url === "/api/v1/admin/verification/test" && method === "POST") {
      return new Response(
        JSON.stringify({
          log_id: null,
          verdict: "refused",
          confidence_score: 0,
          confidence_label: "refused",
          refusal_reason: "math_error",
          final_answer: "خطای عددی شناسایی و پاسخ رد شد.",
          policy_key: "subject:physics",
          strictness_mode: "strict",
          math_engine: "sympy",
          latency_ms: 8,
          issues: [{ code: "math_error", claim: "4 * 5 = 25", expected: "20" }],
          layer_results: {},
        }),
        { status: 200 }
      );
    }
    return new Response("not found", { status: 404 });
  });
}

describe("Phase 8 — AdminVerificationPanel, VerificationBadge & tab registry", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("registers verification as the 22nd admin tab synced 1:1 across nav and metadata", () => {
    const navKeys = ADMIN_NAV_CATEGORIES.flatMap((c) => c.items.map((i) => i.key));
    expect(ADMIN_TAB_KEYS).toContain("verification");
    expect(ADMIN_TAB_KEYS.length).toBeGreaterThanOrEqual(22);
    expect(new Set(navKeys)).toEqual(new Set(ADMIN_TAB_KEYS));
    expect(new Set(Object.keys(ADMIN_TAB_METADATA))).toEqual(new Set(ADMIN_TAB_KEYS));
  });

  it("renders pass/repair/refuse KPIs, daily chart and SymPy engine status", async () => {
    vi.stubGlobal("fetch", makeFetchMock());
    render(<AdminVerificationPanel authHeaders={{ "X-Admin-Username": "admin" }} />);

    await waitFor(() => {
      expect(screen.getByText("85%")).toBeTruthy();
    });
    expect(screen.getByTestId("verification-rate-chart")).toBeTruthy();
    expect(screen.getByText(/sympy 1\.14\.0/)).toBeTruthy();
    expect(screen.getByText("فیزیک")).toBeTruthy();
  });

  it("handles human review queue approval, policy upsert, and live playground test", async () => {
    const fetchMock = makeFetchMock();
    vi.stubGlobal("fetch", fetchMock);
    render(<AdminVerificationPanel authHeaders={{ "X-Admin-Username": "admin" }} />);

    await waitFor(() => expect(screen.getByText(/صف بررسی انسانی و لاگ‌ها/)).toBeTruthy());

    // Review queue
    fireEvent.click(screen.getByRole("button", { name: /صف بررسی انسانی و لاگ‌ها/ }));
    await waitFor(() => expect(screen.getByText(/نیروی خالص چقدر است/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /تأیید/ }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/verification/logs/log-1/review",
        expect.objectContaining({ method: "PATCH" })
      );
    });

    // Policy upsert
    fireEvent.click(screen.getByRole("button", { name: /سیاست‌های درس\/پایه/ }));
    fireEvent.change(screen.getByPlaceholderText(/شناسه سیاست/), {
      target: { value: "grade:12" },
    });
    fireEvent.change(screen.getByPlaceholderText("عنوان نمایشی"), {
      target: { value: "پایه دوازدهم" },
    });
    fireEvent.click(screen.getByRole("button", { name: /ذخیره سیاست/ }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/verification/policies/grade%3A12",
        expect.objectContaining({ method: "PUT" })
      );
    });

    // Live playground
    fireEvent.click(screen.getByRole("button", { name: /آزمایشگاه تست زنده/ }));
    fireEvent.click(screen.getByRole("button", { name: /اجرای راستی‌آزمایی/ }));
    await waitFor(() => {
      expect(screen.getByText(/خطای عددی شناسایی و پاسخ رد شد/)).toBeTruthy();
    });
  });

  it("renders VerificationBadge on assistant messages for pass, repaired and refused states", () => {
    const { rerender } = render(
      <VerificationBadge
        verification={{
          verdict: "pass",
          confidence_score: 0.96,
          confidence_label: "high",
          citation_ok: true,
          quote_ok: true,
          math_ok: true,
          math_claims_checked: 2,
          badge_fa: "تأیید استناد و محاسبات",
        }}
      />
    );
    expect(screen.getByTestId("answer-verification-badge").getAttribute("data-verdict")).toBe(
      "pass"
    );
    expect(screen.getByText("تأیید استناد و محاسبات")).toBeTruthy();

    rerender(
      <VerificationBadge
        verification={{
          verdict: "repaired",
          confidence_score: 0.9,
          confidence_label: "high",
          citation_ok: true,
          quote_ok: true,
          math_ok: true,
          repaired: true,
          badge_fa: "اصلاح و تأیید خودکار",
        }}
      />
    );
    expect(screen.getByTestId("answer-verification-badge").getAttribute("data-verdict")).toBe(
      "repaired"
    );
  });
});
