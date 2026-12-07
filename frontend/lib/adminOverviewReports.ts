/**
 * Admin overview report helpers (Phase 14 — T14.1): filter state, query builder,
 * CSV download & browser print-to-PDF pipeline. All network/DOM work happens in
 * AdminOverviewReports.tsx; this module stays framework-free and unit-testable.
 */

export type OverviewFiltersState = {
  date_from: string;
  date_to: string;
  role: string;
  grade: string;
  branch: string;
  provider: string;
  capability: string;
};

export const EMPTY_OVERVIEW_FILTERS: OverviewFiltersState = {
  date_from: "",
  date_to: "",
  role: "",
  grade: "",
  branch: "",
  provider: "",
  capability: "",
};

export type OverviewFilterOptions = {
  roles: string[];
  providers: string[];
  capabilities: string[];
  branches: Array<{ code: string; title: string }>;
  grades: Array<{ number: number; title: string }>;
};

export type FinancialReport = {
  totals: { revenue_toman: number; paid_count: number; tokens_granted: number };
  daily: Array<{ date: string; revenue_toman: number; paid_count: number; tokens_granted: number }>;
  by_provider: Array<{ provider: string; revenue_toman: number; paid_count: number }>;
  by_plan: Array<{ plan_code: string; plan_name: string; revenue_toman: number; paid_count: number; tokens_granted: number }>;
};

export type EducationReport = {
  by_grade: Array<{
    grade: number;
    title: string;
    books_total: number;
    pages_total: number;
    pages_done: number;
    usage_count: number;
    tokens: number;
    cost_toman: number;
  }>;
  by_branch: Array<{
    branch_code: string;
    title: string;
    fields_total: number;
    books_linked: number;
    usage_count: number;
    tokens: number;
    cost_toman: number;
  }>;
  usage_totals: { usage_count: number; tokens: number; cost_toman: number };
};

export type OverviewReportPayload = {
  generated_at: string;
  filters: Record<string, unknown>;
  financial: FinancialReport;
  education: EducationReport;
};

export function buildOverviewQuery(filters: OverviewFiltersState): string {
  const params = new URLSearchParams();
  (Object.keys(EMPTY_OVERVIEW_FILTERS) as Array<keyof OverviewFiltersState>).forEach((key) => {
    const value = (filters[key] ?? "").trim();
    if (value) params.set(key, value);
  });
  return params.toString();
}

export function reportFilename(
  report: "financial" | "education",
  format: "csv" | "pdf",
  now: Date = new Date(),
): string {
  const stamp = now.toISOString().slice(0, 16).replace(/[:T]/g, "");
  return `darsyar-${report}-${stamp}.${format === "csv" ? "csv" : "html"}`;
}

export function downloadReportBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/**
 * Open the server-rendered print-optimized report and hand it to the browser
 * print pipeline (Save as PDF). Returns false when pop-ups are blocked.
 */
export function openPrintView(html: string): boolean {
  const win = window.open("", "_blank");
  if (!win) return false;
  win.document.open();
  win.document.write(html);
  win.document.close();
  win.focus();
  win.print();
  return true;
}
