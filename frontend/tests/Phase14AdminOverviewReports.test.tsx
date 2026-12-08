/**
 * Phase 14 (T14.1) — AdminOverviewReports: filter bar, report tables, CSS bar
 * chart, CSV download & PDF (browser print) export pipeline.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AdminOverviewReports from "@/components/AdminOverviewReports";

const overviewPayload = {
  counts: { tokens_used_total: 40, revenue_toman: 120000 },
  filters: {
    active: false,
    options: {
      roles: ["student", "teacher"],
      providers: ["zarinpal"],
      capabilities: ["tutor_ask"],
      branches: [{ code: "sci-test", title: "شاخهٔ آزمایشی" }],
      grades: [{ number: 12, title: "پایهٔ دوازدهم" }],
    },
  },
  report: {
    generated_at: "2026-12-06T10:00:00+00:00",
    financial: {
      totals: { revenue_toman: 120000, paid_count: 2, tokens_granted: 3000 },
      daily: [
        { date: "2026-11-01", revenue_toman: 70000, paid_count: 1, tokens_granted: 2000 },
        { date: "2026-12-01", revenue_toman: 50000, paid_count: 1, tokens_granted: 1000 },
      ],
      by_provider: [{ provider: "zarinpal", revenue_toman: 120000, paid_count: 2 }],
      by_plan: [{ plan_code: "basic", plan_name: "پایه", revenue_toman: 120000, paid_count: 2, tokens_granted: 3000 }],
    },
    education: {
      by_grade: [
        { grade: 12, title: "پایهٔ دوازدهم", books_total: 3, pages_total: 9, pages_done: 6, usage_count: 2, tokens: 40, cost_toman: 4 },
      ],
      by_branch: [
        { branch_code: "sci-test", title: "شاخهٔ آزمایشی", fields_total: 1, books_linked: 1, usage_count: 2, tokens: 40, cost_toman: 4 },
      ],
      usage_totals: { usage_count: 2, tokens: 40, cost_toman: 4 },
    },
  },
};

function mockFetch(handler: (url: string) => { status?: number; json?: unknown; text?: string; blob?: Blob }) {
  const calls: string[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    const out = handler(url);
    const status = out.status ?? 200;
    // apiRequest reads response.text()/headers — the mock must return a REAL Response.
    const body =
      out.blob !== undefined ? out.blob : out.text !== undefined ? out.text : JSON.stringify(out.json ?? {});
    const contentType =
      out.blob !== undefined ? "application/octet-stream" : out.text !== undefined ? "text/html" : "application/json";
    return new Response(body, { status, headers: { "Content-Type": contentType } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AdminOverviewReports (Phase 14 — T14.1)", () => {
  it("renders filters, KPIs, chart bars and report tables from the overview API", async () => {
    mockFetch(() => ({ json: overviewPayload }));
    render(<AdminOverviewReports authHeaders={{ "X-Admin-Token": "t" }} onUnauthorized={() => {}} />);

    await waitFor(() => expect(screen.getByText("گزارش‌های مالی و آموزشی داشبورد ERP")).toBeTruthy());
    expect(screen.getByTestId("ovr-role")).toBeTruthy();
    expect(screen.getByTestId("ovr-date_from")).toBeTruthy();
    expect(screen.getByTestId("ovr-branch")).toBeTruthy();
    expect(screen.getByText(/درآمد بازهٔ انتخابی/)).toBeTruthy();
    expect(screen.getByText(/تفکیک پروایدر پرداخت/)).toBeTruthy();
    expect(screen.getAllByText("zarinpal").length).toBeGreaterThan(0);
    expect(screen.getAllByText("شاخهٔ آزمایشی").length).toBeGreaterThan(0);
    const chart = screen.getByTestId("ovr-revenue-chart");
    expect(chart.querySelectorAll(".ovr-bar").length).toBe(2);
  });

  it("sends applied filters as query params and shows active chips", async () => {
    const { calls } = mockFetch(() => ({ json: overviewPayload }));
    render(<AdminOverviewReports authHeaders={{ "X-Admin-Token": "t" }} onUnauthorized={() => {}} />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));

    fireEvent.change(screen.getByTestId("ovr-date_from"), { target: { value: "2026-11-15" } });
    fireEvent.change(screen.getByTestId("ovr-provider"), { target: { value: "zarinpal" } });
    fireEvent.click(screen.getByText("اعمال فیلترها"));

    await waitFor(() => {
      const last = calls[calls.length - 1];
      expect(last).toContain("date_from=2026-11-15");
      expect(last).toContain("provider=zarinpal");
    });
    expect(screen.getByText(/فیلترهای فعال/)).toBeTruthy();
  });

  it("downloads the CSV export with the report filename", async () => {
    mockFetch((url) =>
      url.includes("/export")
        ? { blob: new Blob(["\ufeffa,b"], { type: "text/csv" }) }
        : { json: overviewPayload },
    );
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<AdminOverviewReports authHeaders={{ "X-Admin-Token": "t" }} onUnauthorized={() => {}} />);
    await waitFor(() => expect(screen.getByText(/تفکیک پلن/)).toBeTruthy());
    fireEvent.click(screen.getByText("خروجی CSV گزارش مالی"));

    await waitFor(() => expect(createObjectURL).toHaveBeenCalled());
    expect(clickSpy).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalled();
  });

  it("opens the print-optimized PDF export and triggers window.print", async () => {
    mockFetch((url) =>
      url.includes("/export")
        ? { text: "<!doctype html><html><body>گزارش</body></html>" }
        : { json: overviewPayload },
    );
    const write = vi.fn();
    const close = vi.fn();
    const focus = vi.fn();
    const print = vi.fn();
    const openSpy = vi
      .spyOn(window, "open")
      .mockReturnValue({ document: { open: vi.fn(), write, close }, focus, print } as unknown as Window & typeof globalThis);

    render(<AdminOverviewReports authHeaders={{ "X-Admin-Token": "t" }} onUnauthorized={() => {}} />);
    await waitFor(() => expect(screen.getByText("خروجی PDF گزارش آموزشی")).toBeTruthy());
    fireEvent.click(screen.getByText("خروجی PDF گزارش آموزشی"));

    await waitFor(() => expect(openSpy).toHaveBeenCalled());
    expect(write).toHaveBeenCalledWith(expect.stringContaining("<!doctype html>"));
    expect(print).toHaveBeenCalled();
  });

  it("locks the panel when the API answers 401", async () => {
    mockFetch(() => ({ status: 401, json: { detail: "unauthorized" } }));
    const onUnauthorized = vi.fn();
    render(<AdminOverviewReports authHeaders={{}} onUnauthorized={onUnauthorized} />);
    await waitFor(() => expect(onUnauthorized).toHaveBeenCalled());
  });
});
