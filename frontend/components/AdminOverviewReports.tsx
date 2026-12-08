"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { api, ApiError } from "@/lib/apiClient";
import {
  BarChart3,
  Download,
  FileText,
  Filter,
  LoaderCircle,
  Printer,
  RefreshCw,
  TriangleAlert,
} from "lucide-react";
import {
  buildOverviewQuery,
  downloadReportBlob,
  EMPTY_OVERVIEW_FILTERS,
  openPrintView,
  reportFilename,
  type EducationReport,
  type FinancialReport,
  type OverviewFilterOptions,
  type OverviewFiltersState,
} from "@/lib/adminOverviewReports";
import JalaliDateHint from "@/components/JalaliDateHint";
import { buttonClass, cardClass, tableClass } from "@/components/ui";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

type OverviewSlice = {
  counts: { tokens_used_total: number; revenue_toman: number };
  filters: { active: boolean; options: OverviewFilterOptions };
  report: { generated_at: string; financial: FinancialReport; education: EducationReport };
};

function fmtNum(value: number) {
  try {
    return new Intl.NumberFormat("fa-IR").format(value);
  } catch {
    return String(value);
  }
}

const FIELD_LABELS: Record<keyof OverviewFiltersState, string> = {
  date_from: "از تاریخ",
  date_to: "تا تاریخ",
  role: "نقش",
  grade: "پایه",
  branch: "شاخه",
  provider: "پروایدر",
  capability: "قابلیت",
};

export default function AdminOverviewReports({ authHeaders, onUnauthorized }: Props) {
  const [draft, setDraft] = useState<OverviewFiltersState>(EMPTY_OVERVIEW_FILTERS);
  const [applied, setApplied] = useState<OverviewFiltersState>(EMPTY_OVERVIEW_FILTERS);
  const [data, setData] = useState<OverviewSlice | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState("");

  // Keep the latest props in refs so `load` stays referentially stable per
  // `applied` change (React 19 purity: no prop-identity-driven effect loops).
  const authHeadersRef = useRef(authHeaders);
  const onUnauthorizedRef = useRef(onUnauthorized);
  useEffect(() => {
    authHeadersRef.current = authHeaders;
    onUnauthorizedRef.current = onUnauthorized;
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const query = buildOverviewQuery(applied);
      let payload: OverviewSlice;
      try {
        payload = await api.get<OverviewSlice>(`/api/v1/admin/overview${query ? `?${query}` : ""}`, {
          headers: authHeadersRef.current,
          fallbackMessage: "خطا در دریافت گزارش‌ها",
        });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          onUnauthorizedRef.current();
          return;
        }
        throw e;
      }
      setData(payload);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در دریافت گزارش‌ها");
    } finally {
      setLoading(false);
    }
  }, [applied]);

  useEffect(() => {
    // Deferred microtask (same pattern as AdminCatalogVerificationPanel): keeps
    // async state updates out of the synchronous effect body (React 19 lint).
    let cancelled = false;
    void Promise.resolve().then(async () => {
      if (!cancelled) await load();
    });
    return () => {
      cancelled = true;
    };
  }, [load]);

  const onField = (key: keyof OverviewFiltersState) => (event: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setDraft((prev) => ({ ...prev, [key]: event.target.value }));
  };

  const runExport = async (report: "financial" | "education", format: "csv" | "pdf") => {
    setExporting(`${report}-${format}`);
    setError("");
    try {
      const query = buildOverviewQuery(applied);
      const params = new URLSearchParams({ report, format });
      // NOTE (BUG-API-01): the export endpoint returns a CSV blob / printable HTML
      // text — apiRequest is JSON-only, so this call intentionally stays on raw fetch.
      const res = await fetch(`/api/v1/admin/overview/export?${params}${query ? `&${query}` : ""}`, {
        cache: "no-store",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      if (!res.ok) throw new Error("خروجی گزارش ناموفق بود");
      if (format === "csv") {
        downloadReportBlob(await res.blob(), reportFilename(report, "csv"));
      } else {
        const html = await res.text();
        if (!openPrintView(html)) {
          throw new Error("پنجرهٔ چاپ توسط مرورگر مسدود شد؛ اجازهٔ pop-up بدهید و دوباره تلاش کنید.");
        }
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در ساخت خروجی");
    } finally {
      setExporting("");
    }
  };

  const financial = data?.report.financial;
  const education = data?.report.education;
  const options = data?.filters.options;
  const activeFilters = useMemo(
    () => (Object.keys(EMPTY_OVERVIEW_FILTERS) as Array<keyof OverviewFiltersState>).filter((k) => applied[k]),
    [applied],
  );

  return (
    <section className={cardClass("admin", "ovr-card")}>
      <div className="card-heading">
        <div>
          <h2>
            <BarChart3 size={17} /> گزارش‌های مالی و آموزشی داشبورد ERP
          </h2>
          <p>
            فیلترهای بازهٔ زمانی، نقش، پایه، شاخه، پروایدر و قابلیت را اعمال کنید و خروجی CSV یا PDF (چاپ مرورگر) بگیرید.
          </p>
        </div>
        <div className="report-head-actions">
          <button type="button" className={buttonClass("outline")} disabled={loading} onClick={() => void load()}>
            <RefreshCw size={14} className={loading ? "spin" : ""} /> بروزرسانی
          </button>
        </div>
      </div>

      <div className="ovr-filter-bar">
        {(Object.keys(FIELD_LABELS) as Array<keyof OverviewFiltersState>).map((key) => (
          <label key={key} className="ovr-field">
            <span>{FIELD_LABELS[key]}</span>
            {key === "role" && options ? (
              <select value={draft[key]} onChange={onField(key)} data-testid={`ovr-${key}`}>
                <option value="">همه</option>
                {options.roles.map((role) => (
                  <option key={role} value={role}>{role}</option>
                ))}
              </select>
            ) : key === "grade" && options ? (
              <select value={draft[key]} onChange={onField(key)} data-testid={`ovr-${key}`}>
                <option value="">همه</option>
                {options.grades.map((grade) => (
                  <option key={grade.number} value={String(grade.number)}>{grade.title}</option>
                ))}
              </select>
            ) : key === "branch" && options ? (
              <select value={draft[key]} onChange={onField(key)} data-testid={`ovr-${key}`}>
                <option value="">همه</option>
                {options.branches.map((branch) => (
                  <option key={branch.code} value={branch.code}>{branch.title}</option>
                ))}
              </select>
            ) : key === "provider" && options ? (
              <select value={draft[key]} onChange={onField(key)} data-testid={`ovr-${key}`}>
                <option value="">همه</option>
                {options.providers.map((provider) => (
                  <option key={provider} value={provider}>{provider}</option>
                ))}
              </select>
            ) : key === "capability" && options ? (
              <select value={draft[key]} onChange={onField(key)} data-testid={`ovr-${key}`}>
                <option value="">همه</option>
                {options.capabilities.map((capability) => (
                  <option key={capability} value={capability}>{capability}</option>
                ))}
              </select>
            ) : (
              <>
                <input
                  type="date"
                  value={draft[key]}
                  onChange={onField(key)}
                  data-testid={`ovr-${key}`}
                />
                <JalaliDateHint value={String(draft[key] ?? "")} />
              </>
            )}
          </label>
        ))}
        <button type="button" className={buttonClass("primary")} onClick={() => setApplied({ ...draft })}>
          <Filter size={15} /> اعمال فیلترها
        </button>
        <button type="button" className={buttonClass("outline")} onClick={() => setApplied(EMPTY_OVERVIEW_FILTERS)}>
          حذف فیلترها
        </button>
      </div>

      {activeFilters.length > 0 && (
        <div className="review-tip">
          <Filter size={14} />
          <span>
            فیلترهای فعال:{" "}
            {activeFilters.map((key) => (
              <b key={key} className="ovr-chip">{FIELD_LABELS[key]}: {applied[key]}</b>
            ))}
          </span>
        </div>
      )}

      {error && <div className="inline-error">{error}</div>}

      {loading && !data ? (
        <div className="review-loading">
          <LoaderCircle className="spin" size={20} />
          <span>در حال تولید گزارش...</span>
        </div>
      ) : financial && education ? (
        <>
          <div className="ovr-kpi-row">
            <div className={cardClass("kpi")}>
              <span>درآمد بازهٔ انتخابی</span>
              <b>{fmtNum(financial.totals.revenue_toman)} تومان</b>
              <small>پرداخت موفق: {fmtNum(financial.totals.paid_count)}</small>
            </div>
            <div className={cardClass("kpi")}>
              <span>توکن مصرفی بازه</span>
              <b>{fmtNum(data?.counts.tokens_used_total ?? 0)} توکن</b>
              <small>توکن اعطا شده: {fmtNum(financial.totals.tokens_granted)}</small>
            </div>
            <div className={cardClass("kpi")}>
              <span>مصرف آموزشی بازه</span>
              <b>{fmtNum(education.usage_totals.tokens)} توکن</b>
              <small>هزینه: {fmtNum(education.usage_totals.cost_toman)} تومان</small>
            </div>
            <div className={cardClass("kpi")}>
              <span>زمان تولید گزارش</span>
              <b className="ovr-stamp" dir="ltr">{new Date(data.report.generated_at).toLocaleString("fa-IR")}</b>
              <small>{applied.date_from || applied.date_to ? "بازهٔ سفارشی" : "کل بازه"}</small>
            </div>
          </div>

          <section className="ovr-chart-block">
            <h3>
              <BarChart3 size={15} /> روند روزانهٔ درآمد (تومان)
            </h3>
            {financial.daily.length === 0 ? (
              <div className="usage-empty">داده‌ای در این بازه ثبت نشده است.</div>
            ) : (
              <div className="ovr-bar-chart" data-testid="ovr-revenue-chart">
                {financial.daily.map((row) => {
                  const peak = Math.max(...financial.daily.map((d) => d.revenue_toman), 1);
                  return (
                    <div key={row.date} className="ovr-bar-col" title={`${row.date}: ${row.revenue_toman}`}>
                      <div
                        className="ovr-bar"
                        style={{ height: `${Math.max(3, Math.round((row.revenue_toman / peak) * 100))}%` }}
                      />
                      <small>{row.date.slice(5)}</small>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <div className="user-report-split">
            <section>
              <h3>تفکیک پروایدر پرداخت</h3>
              <div className={tableClass("users-wrap")}>
                <table className={tableClass("users", "compact", "ovr-table")}>
                  <thead>
                    <tr><th>پروایدر</th><th>درآمد (تومان)</th><th>تعداد</th></tr>
                  </thead>
                  <tbody>
                    {financial.by_provider.map((row) => (
                      <tr key={row.provider}>
                        <td><b dir="ltr">{row.provider}</b></td>
                        <td>{fmtNum(row.revenue_toman)}</td>
                        <td>{fmtNum(row.paid_count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section>
              <h3>تفکیک پلن</h3>
              <div className={tableClass("users-wrap")}>
                <table className={tableClass("users", "compact", "ovr-table")}>
                  <thead>
                    <tr><th>پلن</th><th>درآمد (تومان)</th><th>توکن اعطا شده</th></tr>
                  </thead>
                  <tbody>
                    {financial.by_plan.map((row) => (
                      <tr key={row.plan_code}>
                        <td><b>{row.plan_name}</b></td>
                        <td>{fmtNum(row.revenue_toman)}</td>
                        <td>{fmtNum(row.tokens_granted)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <section>
            <h3>پوشش و مصرف پایه‌ها</h3>
            <div className={tableClass("users-wrap")}>
              <table className={tableClass("users", "compact", "ovr-table")}>
                <thead>
                  <tr>
                    <th>پایه</th><th>کتاب‌ها</th><th>صفحات آماده</th><th>مصرف (توکن)</th><th>هزینه (تومان)</th>
                  </tr>
                </thead>
                <tbody>
                  {education.by_grade.map((row) => (
                    <tr key={row.grade}>
                      <td><b>{row.title}</b></td>
                      <td>{fmtNum(row.books_total)}</td>
                      <td>{fmtNum(row.pages_done)} / {fmtNum(row.pages_total)}</td>
                      <td>{fmtNum(row.tokens)}</td>
                      <td>{fmtNum(row.cost_toman)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section>
            <h3>پوشش و مصرف شاخه‌ها</h3>
            <div className={tableClass("users-wrap")}>
              <table className={tableClass("users", "compact", "ovr-table")}>
                <thead>
                  <tr>
                    <th>شاخه</th><th>رشته‌ها</th><th>کتاب‌های مرتبط</th><th>مصرف (توکن)</th><th>هزینه (تومان)</th>
                  </tr>
                </thead>
                <tbody>
                  {education.by_branch.map((row) => (
                    <tr key={row.branch_code}>
                      <td><b>{row.title}</b></td>
                      <td>{fmtNum(row.fields_total)}</td>
                      <td>{fmtNum(row.books_linked)}</td>
                      <td>{fmtNum(row.tokens)}</td>
                      <td>{fmtNum(row.cost_toman)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="ovr-export-row">
            <button
              type="button"
              className={buttonClass("primary")}
              disabled={exporting !== ""}
              onClick={() => void runExport("financial", "csv")}
            >
              {exporting === "financial-csv" ? <LoaderCircle className="spin" size={15} /> : <Download size={15} />}
              خروجی CSV گزارش مالی
            </button>
            <button
              type="button"
              className={buttonClass("primary")}
              disabled={exporting !== ""}
              onClick={() => void runExport("education", "csv")}
            >
              {exporting === "education-csv" ? <LoaderCircle className="spin" size={15} /> : <Download size={15} />}
              خروجی CSV گزارش آموزشی
            </button>
            <button
              type="button"
              className={buttonClass("outline")}
              disabled={exporting !== ""}
              onClick={() => void runExport("financial", "pdf")}
            >
              {exporting === "financial-pdf" ? <LoaderCircle className="spin" size={15} /> : <Printer size={15} />}
              خروجی PDF گزارش مالی
            </button>
            <button
              type="button"
              className={buttonClass("outline")}
              disabled={exporting !== ""}
              onClick={() => void runExport("education", "pdf")}
            >
              {exporting === "education-pdf" ? <LoaderCircle className="spin" size={15} /> : <Printer size={15} />}
              خروجی PDF گزارش آموزشی
            </button>
          </div>
          <p className="ovr-hint">
            <FileText size={13} /> خروجی PDF از طریق چاپگر مرورگر (Save as PDF) ساخته می‌شود — گزارش چاپی بهینه در پنجرهٔ جدید باز می‌شود.
          </p>
        </>
      ) : (
        <div className="usage-empty">
          <TriangleAlert size={15} /> گزارشی برای نمایش وجود ندارد؛ دکمهٔ بروزرسانی را بزنید.
        </div>
      )}
    </section>
  );
}
