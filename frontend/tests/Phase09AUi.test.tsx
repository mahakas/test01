import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import ExamRunner from "@/components/ExamRunner";
import type { Exam, ExamReport } from "@/lib/types";

vi.mock("@/lib/apiClient", async (orig) => ({
  ...(await orig()),
  ensureCsrfToken: async () => "csrf-test",
}));

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

const EXAM: Exam = {
  id: "exam-9a",
  title: "آزمون فاز ۹A",
  book_id: 7,
  grade_number: 10,
  major_code: "math_physics",
  exam_type: "konkoor",
  time_limit_seconds: 600,
  expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
  status: "active",
  questions: [
    { id: "q1", prompt: "سؤال اول", choices: { A: "الف", B: "ب", C: "پ", D: "ت" }, points: 1 },
    { id: "q2", prompt: "سؤال دوم", choices: { A: "الف", B: "ب", C: "پ", D: "ت" }, points: 1 },
  ],
} as unknown as Exam;

const fetchMock = vi.hoisted(() => vi.fn());

beforeEach(() => {
  document.cookie = "iran_tutor_csrf=csrf-test; path=/";
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValue(jsonResponse({ report_card: null, status: "active" }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function reportFor(wrongSourcePdfPage: number | null): ExamReport {
  return {
    score: 50,
    scale: "percent",
    correct: 1,
    wrong: 1,
    unanswered: 0,
    total_questions: 2,
    by_question: [
      { id: "q1", correct: true, answer: "A", correct_option: "A", explanation: "درست", source: { book_title: "کتاب", printed_page_number: 10 } },
      {
        id: "q2",
        correct: false,
        answer: "B",
        correct_option: "C",
        explanation: "غلط",
        source: { book_title: "کتاب", printed_page_number: 14, ...(wrongSourcePdfPage != null ? { pdf_page_index: wrongSourcePdfPage } : {}) },
      },
    ],
  } as unknown as ExamReport;
}

async function submitAndReachReport(report: ExamReport) {
  fetchMock.mockResolvedValueOnce(jsonResponse({ report_card: report }));
  render(<ExamRunner exam={EXAM} onExit={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: /الف/ }));
  await userEvent.click(screen.getByRole("button", { name: /سؤال بعدی/ }));
  await userEvent.click(screen.getByRole("button", { name: /پ/ }));
  await userEvent.click(screen.getByRole("button", { name: /ثبت و دریافت کارنامه/ }));
  await waitFor(() => expect(screen.getByText(/پاسخ درست از/)).toBeTruthy());
}

describe("Phase 09-A — exam report deep link", () => {
  it("deep-links the first wrong question to its PDF page (?page=)", async () => {
    await submitAndReachReport(reportFor(11));
    const link = screen.getByRole("link", { name: /منبع کتاب/ });
    expect(link.getAttribute("href")).toBe("/app/study/7?page=11");
  });

  it("falls back to the book-level link when the wrong question has no pdf page", async () => {
    await submitAndReachReport(reportFor(null));
    const link = screen.getByRole("link", { name: /منبع کتاب/ });
    expect(link.getAttribute("href")).toBe("/app/study/7");
  });
});

describe("Phase 09-A — source pill bidi isolation", () => {
  it("keeps unicode-bidi plaintext on .source-pill and dir=auto in the component", () => {
    const css = readFileSync(join(process.cwd(), "app", "globals.css"), "utf-8");
    expect(css).toMatch(/\.source-pill \{[^}]*unicode-bidi: plaintext/);
    const component = readFileSync(
      join(process.cwd(), "components", "student", "StudentMessageList.tsx"),
      "utf-8"
    );
    // The pill element carries dir="auto"; its class list also names the
    // compact variant, so match the attribute pair independent of order.
    const pill = component.match(/<a\s+className="source-pill[^"]*"[^>]*>/g) ?? [];
    expect(pill.length).toBeGreaterThan(0);
    expect(pill.every((tag) => tag.includes('dir="auto"'))).toBe(true);
  });
});
