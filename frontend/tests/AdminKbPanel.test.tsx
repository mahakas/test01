import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminKbPanel from "@/components/AdminKbPanel";

/**
 * Phase 07 admin view over the durable ingestion jobs: the panel shows the
 * real durable state (status incl. retrying, attempt budget, stage, heartbeat,
 * safe error codes) and offers audited manual ops (retry / cancel / stale
 * recovery) — no fabricated numbers anywhere.
 */

type Handler = (init: RequestInit, url: string) => unknown;

function installFetch(handlers: Record<string, Handler>) {
  const calls: { method: string; url: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      calls.push({ method, url });
      const handler = handlers[`${method} ${url.split("?")[0]}`];
      if (!handler) {
        return new Response(JSON.stringify({ detail: `unhandled ${method} ${url}` }), { status: 404 });
      }
      const result = handler(init, url);
      if (result instanceof Response) return result;
      return new Response(JSON.stringify(result), { status: 200, headers: { "Content-Type": "application/json" } });
    })
  );
  return calls;
}

const BOOK = { id: 7, title: "کتاب فاز ۰۷", grade_number: 12, major_code: "math_physics", total_pdf_pages: 4, status: "ingesting" };

const JOBS = [
  {
    id: "job-a",
    book_id: 7,
    job_type: "book_ingest",
    status: "running",
    total_pages: 4,
    processed_pages: 2,
    failed_pages: 1,
    start_page: 1,
    end_page: 4,
    current_stage: "در حال استخراج صفحات",
    attempt_count: 2,
    max_attempts: 3,
    heartbeat_at: new Date().toISOString(),
    claimed_by: "ingestion-worker@test:123",
    safe_error_code: null,
    error_log: null,
    created_at: new Date().toISOString(),
  },
  {
    id: "job-b",
    book_id: 7,
    status: "retrying",
    total_pages: 4,
    processed_pages: 0,
    failed_pages: 0,
    start_page: 1,
    end_page: 4,
    current_stage: "در انتظار تلاش مجدد",
    attempt_count: 1,
    max_attempts: 3,
    heartbeat_at: null,
    safe_error_code: "worker_lost",
    error_log: "پردازش ایندکس نیمه‌کاره ماند",
    created_at: new Date().toISOString(),
  },
  {
    id: "job-c",
    book_id: 7,
    status: "failed",
    total_pages: 4,
    processed_pages: 1,
    failed_pages: 3,
    start_page: 1,
    end_page: 4,
    attempt_count: 3,
    max_attempts: 3,
    safe_error_code: "processing_error",
    error_log: "RuntimeError: provider down",
    created_at: new Date().toISOString(),
  },
];

const handlers = (): Record<string, Handler> => ({
  "GET /api/v1/admin/books": () => [BOOK],
  "GET /api/v1/admin/kb/jobs": () => ({ jobs: JOBS }),
  "GET /api/v1/admin/kb/books/7/figures": () => ({ figures: [] }),
  "POST /api/v1/admin/kb/jobs/job-b/retry": () => ({ job: { ...JOBS[1], status: "retrying" } }),
  "POST /api/v1/admin/kb/jobs/job-c/retry": () => ({ job: { ...JOBS[2], status: "retrying", attempt_count: 0 } }),
  "POST /api/v1/admin/kb/jobs/job-a/cancel": () => ({ job: { ...JOBS[0], status: "cancelled" } }),
  "POST /api/v1/admin/kb/jobs/recover-stale": () => ({ recovered: 1 }),
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AdminKbPanel — Phase 07 durable job view", () => {
  it("renders real durable fields: retrying status, attempt budget, stage, heartbeat, safe error", async () => {
    installFetch(handlers());
    render(<AdminKbPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    expect(await screen.findByText(/کتاب فاز ۰۷/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(/در حال ایندکس/).length).toBeGreaterThan(0));
    // retrying state is a first-class status
    expect(screen.getAllByText(/در انتظار تلاش مجدد/).length).toBeGreaterThan(0);
    // attempt budget is visible (2/3 on the running job)
    expect(screen.getByText("تلاش 2/3")).toBeInTheDocument();
    // safe error code rendered in Persian (worker_lost)
    expect(screen.getByText("قطع Worker یا ری‌استارت سرور")).toBeInTheDocument();
    // stage + heartbeat line
    expect(screen.getByText(/مرحله: در حال استخراج صفحات/)).toBeInTheDocument();
    expect(screen.getByText(/آخرین تپش قلب:/)).toBeInTheDocument();
  });

  it("retry on a failed job calls the audited retry endpoint", async () => {
    const calls = installFetch(handlers());
    render(<AdminKbPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    const user = userEvent.setup();
    const retryButtons = await screen.findAllByRole("button", { name: "تلاش مجدد" });
    // job-b (retrying) counts as active → its button is لغو; failed job-c gets تلاش مجدد
    await user.click(retryButtons[0]);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/jobs/job-c/retry"))).toBe(true));
  });

  it("cancel stays available for active jobs (running/retrying)", async () => {
    const calls = installFetch(handlers());
    render(<AdminKbPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    const user = userEvent.setup();
    const cancelButtons = await screen.findAllByRole("button", { name: "لغو" });
    expect(cancelButtons.length).toBe(2); // running job-a + retrying job-b
    await user.click(cancelButtons[0]);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/jobs/job-a/cancel"))).toBe(true));
  });

  it("stale recovery is a manual one-shot action reporting the recovered count", async () => {
    const calls = installFetch(handlers());
    render(<AdminKbPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "بازیابی جاب‌های رهاشده" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/jobs/recover-stale"))).toBe(true));
    expect(await screen.findByText(/جاب رهاشده به صف تلاش مجدد رفت/)).toBeInTheDocument();
  });
});
