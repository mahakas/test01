"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Download,
  ExternalLink,
  FileSpreadsheet,
  LoaderCircle,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TriangleAlert,
  Upload,
} from "lucide-react";
import AdminGate from "@/components/AdminGate";
import { isSafeHttpUrl } from "@/lib/adminCatalog";
import { buttonClass, cardClass, tableClass } from "@/components/ui";

type ImportRunRow = {
  id: number;
  catalog_key: string;
  academic_year_code: string | null;
  source_key: string | null;
  source_title: string | null;
  source_url: string | null;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  stats: Record<string, unknown>;
  notes: string | null;
};

type VerificationSummary = {
  academic_year: { id: number; code: string; title: string; is_active: boolean };
  textbooks: {
    total: number;
    with_national_code: number;
    missing_national_code: number;
    code_coverage_pct: number;
    with_source_url: number;
    missing_source_url: number;
    url_coverage_pct: number;
    official_domain_urls: number;
    active: number;
    needs_verification: number;
    unknown: number;
    needs_verification_pct: number;
    vocational_specialist_count: number;
    branch_common_count: number;
    unassigned_grade_count: number;
  };
  programs: {
    total: number;
    theoretical_total: number;
    tvo_total: number;
    kardanesh_total: number;
    tracked_availability: number;
    missing_availability: number;
    active: number;
    needs_verification: number;
    stopped_development: number;
    redesigned: number;
    unknown: number;
    needs_verification_pct: number;
    with_source_url: number;
    official_domain_urls: number;
    tvo_with_specialist_books: number;
    kardanesh_with_specialist_books: number;
  };
  grade_coverage: {
    grade_id: number | null;
    grade_number: number | null;
    title: string;
    textbooks_total: number;
    with_national_code: number;
    missing_national_code: number;
    with_source_url: number;
    needs_verification: number;
  }[];
  branch_coverage: {
    branch_id: number;
    code: string;
    title: string;
    programs_total: number;
    programs_active: number;
    programs_needs_verification: number;
    programs_untracked: number;
    common_textbooks: number;
    program_textbooks: number;
    programs_with_specialist_books: number;
  }[];
  ground_coverage: {
    ground_id: number;
    branch_code: string | null;
    branch_title: string | null;
    code: string;
    title: string;
    programs_total: number;
    programs_active: number;
    programs_needs_verification: number;
    programs_with_specialist_books: number;
  }[];
  duplicate_national_codes: {
    academic_year_code: string;
    national_code: string;
    count: number;
    slugs: string[];
  }[];
  recent_import_runs: ImportRunRow[];
  ready_for_zero_gap: boolean;
  official_domains: string[];
  official_portals: { key: string; title: string; authority: string; url: string; scope: string }[];
};

type ImportValidationError = {
  section: string;
  index: number | null;
  ref: string | null;
  field: string;
  message: string;
};

type ImportResult = {
  valid: boolean;
  dry_run: boolean;
  academic_year_code: string;
  catalog_key: string;
  stats: Record<string, unknown>;
  errors: ImportValidationError[];
  import_run: ImportRunRow | null;
};

type BodyProps = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

const SAMPLE_JSON = JSON.stringify(
  {
    academic_year_code: "1405-1406",
    source: {
      key: "chap_sch_ir_1405-1406",
      title: "جداول رسمی پایگاه کتاب‌های درسی ۱۴۰۵–۱۴۰۶",
      authority: "سازمان پژوهش و برنامه‌ریزی آموزشی",
      url: "https://chap.sch.ir/",
    },
    notes: "بستهٔ راستی‌آزمایی نمونه — پیش از ثبت نهایی با مقادیر رسمی chap.sch.ir جایگزین شود",
    textbooks: [],
    program_availability: [],
  },
  null,
  2
);

function formatStatSummary(stats: Record<string, unknown>): string {
  const num = (key: string) => Number(stats[key] ?? 0);
  const parts: string[] = [];
  if (num("textbooks_created")) parts.push(`+${num("textbooks_created")} کتاب`);
  if (num("textbooks_updated")) parts.push(`~${num("textbooks_updated")} کتاب`);
  if (num("links_created")) parts.push(`+${num("links_created")} ارتباط`);
  if (num("programs_created")) parts.push(`+${num("programs_created")} رشته`);
  if (num("programs_updated")) parts.push(`~${num("programs_updated")} رشته`);
  if (parts.length === 0) {
    const legacyBooks = num("textbooks");
    const legacyAvail = num("availability_rows");
    if (legacyBooks || legacyAvail) {
      return `کتاب: ${legacyBooks} · اعتبار رشته: ${legacyAvail}`;
    }
    return "بدون تغییر";
  }
  return parts.join(" · ");
}

function AdminCatalogVerificationBody({ authHeaders, onUnauthorized }: BodyProps) {
  const [yearCode, setYearCode] = useState("1405-1406");
  const [summary, setSummary] = useState<VerificationSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Import workbench state
  const [importMode, setImportMode] = useState<"json" | "csv_textbooks" | "csv_programs">("json");
  const [strictDomain, setStrictDomain] = useState(false);
  const [importText, setImportText] = useState(SAMPLE_JSON);
  const [importNotes, setImportNotes] = useState("");
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);

  const loadSummary = useCallback(
    async (targetYear: string) => {
      const params = new URLSearchParams();
      if (targetYear.trim()) params.set("academic_year_code", targetYear.trim());
      const res = await fetch(`/api/v1/admin/catalog/verification/summary?${params.toString()}`, {
        cache: "no-store",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized();
        return null;
      }
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "دریافت گزارش راستی‌آزمایی ناموفق بود.");
      }
      return (await res.json()) as VerificationSummary;
    },
    [authHeaders, onUnauthorized]
  );

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await loadSummary(yearCode);
      if (data) setSummary(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بارگذاری گزارش.");
    } finally {
      setLoading(false);
    }
  }, [loadSummary, yearCode]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(async () => {
      try {
        const data = await loadSummary(yearCode);
        if (!cancelled && data) {
          setSummary(data);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "خطا در بارگذاری گزارش.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [loadSummary, yearCode]);

  const downloadTemplate = async (format: "json" | "csv", scope: "all" | "missing_only" | "textbooks" | "programs") => {
    setError(null);
    const params = new URLSearchParams({
      academic_year_code: yearCode,
      format,
      scope,
    });
    const res = await fetch(`/api/v1/admin/catalog/verification/template?${params.toString()}`, {
      cache: "no-store",
      credentials: "same-origin",
      headers: authHeaders,
    });
    if (res.status === 401 || res.status === 403) {
      onUnauthorized();
      return;
    }
    if (!res.ok) {
      setError("دریافت قالب خروجی ناموفق بود.");
      return;
    }
    const text = await res.text();
    const blob = new Blob([text], {
      type: format === "csv" ? "text/csv;charset=utf-8" : "application/json;charset=utf-8",
    });
    const href = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.download = `darsyar-catalog-${yearCode}-${scope}.${format}`;
    anchor.click();
    URL.revokeObjectURL(href);
    setNotice(`قالب ${format.toUpperCase()} (${scope}) دانلود شد.`);
  };

  const handleFileUpload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setImportText(text);
    setImportResult(null);
    if (file.name.toLowerCase().endsWith(".csv") && importMode === "json") {
      setImportMode("csv_textbooks");
    } else if (file.name.toLowerCase().endsWith(".json")) {
      setImportMode("json");
    }
  };

  const runImport = async (dryRun: boolean) => {
    setImporting(true);
    setError(null);
    setNotice(null);
    setImportResult(null);
    try {
      let res: Response;
      if (importMode === "json") {
        let parsed: Record<string, unknown>;
        try {
          parsed = JSON.parse(importText) as Record<string, unknown>;
        } catch {
          setError("ساختار JSON معتبر نیست؛ لطفاً سینتکس را بررسی کنید.");
          return;
        }
        const body = {
          ...parsed,
          academic_year_code: String(parsed.academic_year_code || yearCode),
          dry_run: dryRun,
          strict_official_domain: strictDomain,
          ...(importNotes.trim() ? { notes: importNotes.trim() } : {}),
        };
        res = await fetch("/api/v1/admin/catalog/import", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", ...authHeaders },
          body: JSON.stringify(body),
        });
      } else {
        const dataset = importMode === "csv_textbooks" ? "textbooks" : "programs";
        res = await fetch("/api/v1/admin/catalog/import-csv", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", ...authHeaders },
          body: JSON.stringify({
            dataset,
            academic_year_code: yearCode,
            dry_run: dryRun,
            strict_official_domain: strictDomain,
            csv_text: importText,
            notes: importNotes.trim() || undefined,
          }),
        });
      }
      if (res.status === 401 || res.status === 403) {
        onUnauthorized();
        return;
      }
      const data = (await res.json().catch(() => null)) as
        | ImportResult
        | { detail?: string | { message?: string; errors?: ImportValidationError[] } }
        | null;
      if (!res.ok) {
        if (data && "detail" in data && data.detail && typeof data.detail === "object") {
          setError(data.detail.message || "خطای اعتبارسنجی در ورود رسمی کاتالوگ.");
          if (Array.isArray(data.detail.errors)) {
            setImportResult({
              valid: false,
              dry_run: dryRun,
              academic_year_code: yearCode,
              catalog_key: "",
              stats: {},
              errors: data.detail.errors,
              import_run: null,
            });
          }
        } else {
          const msg =
            data && "detail" in data && typeof data.detail === "string"
              ? data.detail
              : "عملیات ورود کاتالوگ ناموفق بود.";
          setError(msg);
        }
        return;
      }
      const result = data as ImportResult;
      setImportResult(result);
      if (dryRun) {
        setNotice(
          result.valid
            ? "پیش‌نمایش آزمایشی (Dry-Run) بدون خطا انجام شد؛ هیچ تغییری در پایگاه داده ثبت نشده است."
            : `پیش‌نمایش آزمایشی ${result.errors.length} خطای اعتبارسنجی شناسایی کرد.`
        );
      } else {
        setNotice(
          `ورود رسمی با موفقیت ثبت شد (شناسهٔ اجرا: #${result.import_run?.id ?? "—"}).`
        );
        await refresh();
      }
    } finally {
      setImporting(false);
    }
  };

  return (
    <main className="admin-main admin-education-page" dir="rtl">
      <div className="admin-education-breadcrumb">
        <Link href="/admin/education" className={buttonClass("outline")}>
          <ArrowRight size={14} /> بازگشت به فهرست مدیریت آموزشی
        </Link>
        <Link href="/admin/education/textbooks" className={buttonClass("outline")}>
          کتاب‌های درسی
        </Link>
        <Link href="/admin/education/validity" className={buttonClass("outline")}>
          وضعیت اعتبار رشته‌ها
        </Link>
      </div>

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>
              <ShieldCheck size={18} /> راستی‌آزمایی و پایپ‌لاین ورود رسمی کاتالوگ آموزشی
            </h2>
            <p className="admin-muted">
              تطبیق کد رسمی کتاب (<code>national_code</code> یکتا در هر سال تحصیلی)، لینک رسمی{" "}
              <code>chap.sch.ir</code> و تأیید ۴۴ رشتهٔ فنی‌وحرفه‌ای + ۷۴ رشتهٔ کاردانش بدون ساخت
              داده‌های ساختگی.
            </p>
          </div>
          <div className="report-head-actions" style={{ flexWrap: "wrap" }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "0.85rem" }}>
              <span>سال تحصیلی:</span>
              <input
                type="text"
                dir="ltr"
                value={yearCode}
                onChange={(e) => setYearCode(e.target.value)}
                style={{ width: "110px" }}
                aria-label="کد سال تحصیلی"
              />
            </label>
            <button type="button" className={buttonClass("outline")} onClick={() => void refresh()} disabled={loading}>
              <RefreshCw size={14} className={loading ? "spin" : ""} /> بروزرسانی
            </button>
          </div>
        </div>

        {error && (
          <div className="inline-error" role="alert">
            <TriangleAlert size={14} /> {error}
          </div>
        )}
        {notice && (
          <div className="success-note" role="status">
            <CheckCircle2 size={14} /> {notice}
          </div>
        )}

        {loading && !summary ? (
          <p className="admin-muted" style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
            <LoaderCircle size={15} className="spin" /> در حال محاسبهٔ گزارش راستی‌آزمایی…
          </p>
        ) : (
          summary && (
            <>
              {/* Status banner */}
              <div
                style={{
                  padding: "10px 14px",
                  borderRadius: "10px",
                  marginBottom: "14px",
                  display: "flex",
                  alignItems: "center",
                  gap: "10px",
                  flexWrap: "wrap",
                  background: summary.ready_for_zero_gap
                    ? "rgba(16, 185, 129, 0.12)"
                    : "rgba(245, 158, 11, 0.12)",
                  color: summary.ready_for_zero_gap ? "#065f46" : "var(--color-warning)",
                }}
              >
                {summary.ready_for_zero_gap ? <CheckCircle2 size={17} /> : <ShieldAlert size={17} />}
                <span>
                  {summary.ready_for_zero_gap
                    ? `کاتالوگ سال ${summary.academic_year.code} به‌طور کامل راستی‌آزمایی شده است (۰٪ needs_verification، صفر کد تکراری).`
                    : `برای رسیدن به ۰٪ needs_verification در سال ${summary.academic_year.code}: ${summary.textbooks.missing_national_code} کتاب بدون کد رسمی، ${summary.textbooks.needs_verification} کتاب در انتظار تأیید، و ${summary.programs.needs_verification} رشته در انتظار تأیید باقی مانده است.`}
                </span>
              </div>

              {summary.duplicate_national_codes.length > 0 && (
                <div className="inline-error" role="alert" style={{ marginBottom: "12px" }}>
                  <TriangleAlert size={14} />
                  <span>
                    کد رسمی تکراری شناسایی شد:{" "}
                    {summary.duplicate_national_codes
                      .map((d) => `${d.national_code} (${d.slugs.join("، ")})`)
                      .join(" | ")}
                  </span>
                </div>
              )}

              {/* KPI strip */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
                  gap: "10px",
                  marginBottom: "18px",
                }}
              >
                <div className="admin-education-card" style={{ flexDirection: "column", alignItems: "flex-start" }}>
                  <small className="admin-muted">پوشش کد رسمی کتاب (T13.2)</small>
                  <strong>
                    {summary.textbooks.with_national_code} / {summary.textbooks.total} (
                    {summary.textbooks.code_coverage_pct}%)
                  </strong>
                  <small className="admin-muted">
                    فاقد کد (NULL): {summary.textbooks.missing_national_code}
                  </small>
                </div>
                <div className="admin-education-card" style={{ flexDirection: "column", alignItems: "flex-start" }}>
                  <small className="admin-muted">پوشش لینک رسمی (T13.1)</small>
                  <strong>
                    {summary.textbooks.with_source_url} / {summary.textbooks.total} (
                    {summary.textbooks.url_coverage_pct}%)
                  </strong>
                  <small className="admin-muted">
                    دامنهٔ رسمی آموزش‌وپرورش: {summary.textbooks.official_domain_urls}
                  </small>
                </div>
                <div className="admin-education-card" style={{ flexDirection: "column", alignItems: "flex-start" }}>
                  <small className="admin-muted">نرخ needs_verification کتاب‌ها</small>
                  <strong>{summary.textbooks.needs_verification_pct}%</strong>
                  <small className="admin-muted">
                    فعال: {summary.textbooks.active} · تخصصی هنرستان:{" "}
                    {summary.textbooks.vocational_specialist_count}
                  </small>
                </div>
                <div className="admin-education-card" style={{ flexDirection: "column", alignItems: "flex-start" }}>
                  <small className="admin-muted">رشته‌ها (T13.3)</small>
                  <strong>
                    {summary.programs.active} / {summary.programs.total} فعال (
                    {summary.programs.needs_verification_pct}% بررسی‌نشده)
                  </strong>
                  <small className="admin-muted">
                    فنی‌وحرفه‌ای: {summary.programs.tvo_total} · کاردانش:{" "}
                    {summary.programs.kardanesh_total} · نظری: {summary.programs.theoretical_total}
                  </small>
                </div>
              </div>

              {/* Template downloads */}
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "18px" }}>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void downloadTemplate("json", "all")}
                >
                  <Download size={14} /> دانلود قالب کامل JSON
                </button>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void downloadTemplate("json", "missing_only")}
                >
                  <Download size={14} /> دانلود JSON موارد ناقص
                </button>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void downloadTemplate("csv", "textbooks")}
                >
                  <FileSpreadsheet size={14} /> دانلود CSV کتاب‌ها (Excel)
                </button>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void downloadTemplate("csv", "programs")}
                >
                  <FileSpreadsheet size={14} /> دانلود CSV رشته‌ها (Excel)
                </button>
              </div>

              {/* Branch & Ground coverage */}
              <h3 style={{ marginTop: "8px", marginBottom: "8px" }}>پوشش شاخه‌ها و کتاب‌های تخصصی</h3>
              <div className={tableClass("admin-wrap")} style={{ marginBottom: "16px" }}>
                <table className={tableClass("admin")}>
                  <thead>
                    <tr>
                      <th>شاخه</th>
                      <th>کل رشته‌ها</th>
                      <th>رشته‌های فعال</th>
                      <th>در انتظار بررسی</th>
                      <th>کتاب‌های مشترک</th>
                      <th>کتاب‌های اختصاصی/رشته‌ای</th>
                      <th>رشته‌های دارای کتاب تخصصی</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.branch_coverage.map((b) => (
                      <tr key={b.code}>
                        <td>{b.title}</td>
                        <td>{b.programs_total}</td>
                        <td>{b.programs_active}</td>
                        <td>{b.programs_needs_verification}</td>
                        <td>{b.common_textbooks}</td>
                        <td>{b.program_textbooks}</td>
                        <td>{b.programs_with_specialist_books}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Grade coverage 1-12 */}
              <h3 style={{ marginBottom: "8px" }}>پوشش پایه‌های ۱ تا ۱۲</h3>
              <div className={tableClass("admin-wrap")} style={{ marginBottom: "16px" }}>
                <table className={tableClass("admin")}>
                  <thead>
                    <tr>
                      <th>پایه</th>
                      <th>کل کتاب‌ها</th>
                      <th>دارای کد رسمی</th>
                      <th>بدون کد (NULL)</th>
                      <th>دارای لینک رسمی</th>
                      <th>نیازمند راستی‌آزمایی</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.grade_coverage.map((g) => (
                      <tr key={g.grade_number ?? "unassigned"}>
                        <td>{g.title}</td>
                        <td>{g.textbooks_total}</td>
                        <td>{g.with_national_code}</td>
                        <td>{g.missing_national_code}</td>
                        <td>{g.with_source_url}</td>
                        <td>{g.needs_verification}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Official portals */}
              {summary.official_portals.length > 0 && (
                <div style={{ marginBottom: "18px" }}>
                  <h3 style={{ marginBottom: "6px" }}>مراجع رسمی مصوب وزارت آموزش‌وپرورش</h3>
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    {summary.official_portals.map((portal) =>
                      isSafeHttpUrl(portal.url) ? (
                        <a
                          key={portal.key}
                          href={portal.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={buttonClass("outline")}
                          title={portal.scope}
                        >
                          {portal.title} <ExternalLink size={12} />
                        </a>
                      ) : null
                    )}
                  </div>
                </div>
              )}
            </>
          )
        )}
      </section>

      {/* Interactive Official Import Pipeline */}
      <section className={cardClass("admin")} style={{ marginTop: "16px" }}>
        <div className="card-heading">
          <div>
            <h3>
              <Upload size={16} /> ورود رسمی کاتالوگ (<code>POST /api/v1/admin/catalog/import</code>)
            </h3>
            <p className="admin-muted">
              پشتیبانی از JSON (تکمیل کد رسمی، لینک، اعتبار رشته‌ها و کتاب‌های تخصصی چندرشته‌ای بدون
              تکرار) و CSV اکسل (UTF-8). ابتدا پیش‌نمایش آزمایشی (Dry-Run) اجرا کنید.
            </p>
          </div>
        </div>

        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center", marginBottom: "10px" }}>
          <select
            aria-label="قالب ورود"
            value={importMode}
            onChange={(e) => setImportMode(e.target.value as "json" | "csv_textbooks" | "csv_programs")}
          >
            <option value="json">JSON کامل (کتاب‌ها + ارتباط تخصصی + اعتبار رشته‌ها)</option>
            <option value="csv_textbooks">CSV کتاب‌ها (تکمیل کد/لینک و کتاب تخصصی)</option>
            <option value="csv_programs">CSV وضعیت اعتبار رشته‌ها (۴۴ فنی + ۷۴ کاردانش)</option>
          </select>

          <label className={buttonClass("outline")} style={{ cursor: "pointer" }}>
            <Upload size={14} /> انتخاب فایل JSON/CSV
            <input
              type="file"
              accept=".json,.csv,text/csv,application/json"
              onChange={(e) => void handleFileUpload(e)}
              style={{ display: "none" }}
            />
          </label>

          <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "0.84rem" }}>
            <input
              type="checkbox"
              checked={strictDomain}
              onChange={(e) => setStrictDomain(e.target.checked)}
            />
            <span>الزام دامنهٔ رسمی آموزش‌وپرورش (<code>chap.sch.ir</code> / <code>oerp.ir</code> / …)</span>
          </label>
        </div>

        <label className="form-field" style={{ marginBottom: "10px" }}>
          <span>یادداشت ممیزی (ذخیره در <code>catalog_import_runs</code>)</span>
          <input
            type="text"
            value={importNotes}
            onChange={(e) => setImportNotes(e.target.value)}
            placeholder="مثلاً: ورود کدهای رسمی پایه ۱۰–۱۲ مطابق جدول chap.sch.ir ۱۴۰۵–۱۴۰۶"
          />
        </label>

        <label className="form-field">
          <span>محتوای بستهٔ ورودی ({importMode === "json" ? "JSON" : "CSV"})</span>
          <textarea
            dir="ltr"
            rows={10}
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            style={{ fontFamily: "monospace", fontSize: "0.82rem" }}
          />
        </label>

        <div style={{ display: "flex", gap: "8px", marginTop: "10px", flexWrap: "wrap" }}>
          <button
            type="button"
            className={buttonClass("outline")}
            disabled={importing || !importText.trim()}
            onClick={() => void runImport(true)}
          >
            {importing ? <LoaderCircle size={14} className="spin" /> : <Play size={14} />}
            پیش‌نمایش آزمایشی (Dry-Run)
          </button>
          <button
            type="button"
            className={buttonClass("primary")}
            disabled={importing || !importText.trim()}
            onClick={() => void runImport(false)}
          >
            {importing ? <LoaderCircle size={14} className="spin" /> : <CheckCircle2 size={14} />}
            ثبت نهایی و ثبت گزارش اجرا
          </button>
        </div>

        {importResult && (
          <div style={{ marginTop: "14px" }} data-testid="import-result-box">
            <p style={{ fontWeight: 600 }}>
              نتیجه ({importResult.dry_run ? "آزمایشی — بدون تغییر در DB" : "ثبت نهایی"}):{" "}
              {importResult.valid ? "معتبر ✔" : `دارای ${importResult.errors.length} خطا ✖`} —{" "}
              {formatStatSummary(importResult.stats)}
            </p>
            {importResult.errors.length > 0 && (
              <div className={tableClass("admin-wrap")}>
                <table className={tableClass("admin")}>
                  <thead>
                    <tr>
                      <th>بخش</th>
                      <th>ردیف</th>
                      <th>مرجع</th>
                      <th>فیلد</th>
                      <th>پیام خطا</th>
                    </tr>
                  </thead>
                  <tbody>
                    {importResult.errors.map((err, i) => (
                      <tr key={`${err.section}-${err.index ?? "all"}-${err.field}-${i}`}>
                        <td>{err.section}</td>
                        <td>{err.index !== null ? err.index + 1 : "—"}</td>
                        <td dir="ltr">{err.ref ?? "—"}</td>
                        <td dir="ltr">{err.field}</td>
                        <td>{err.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Recent catalog_import_runs audit log */}
      {summary && (
        <section className={cardClass("admin")} style={{ marginTop: "16px" }}>
          <h3 style={{ marginBottom: "8px" }}>تاریخچهٔ اجراهای ورود کاتالوگ (<code>catalog_import_runs</code>)</h3>
          <div className={tableClass("admin-wrap")}>
            <table className={tableClass("admin")}>
              <thead>
                <tr>
                  <th>شناسه</th>
                  <th>وضعیت</th>
                  <th>منبع</th>
                  <th>خلاصهٔ تغییرات</th>
                  <th>یادداشت</th>
                  <th>زمان پایان</th>
                </tr>
              </thead>
              <tbody>
                {summary.recent_import_runs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="admin-muted">
                      هنوز اجرایی ثبت نشده است.
                    </td>
                  </tr>
                ) : (
                  summary.recent_import_runs.map((run) => (
                    <tr key={run.id}>
                      <td>#{run.id}</td>
                      <td>{run.status === "success" ? "موفق" : run.status}</td>
                      <td>
                        {run.source_url && isSafeHttpUrl(run.source_url) ? (
                          <a href={run.source_url} target="_blank" rel="noopener noreferrer">
                            {run.source_title || run.source_key || "منبع"}
                          </a>
                        ) : (
                          run.source_title || run.catalog_key
                        )}
                      </td>
                      <td>{formatStatSummary(run.stats)}</td>
                      <td>{run.notes || "—"}</td>
                      <td dir="ltr" style={{ fontSize: "0.78rem" }}>
                        {run.finished_at ? run.finished_at.slice(0, 19).replace("T", " ") : "—"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}

export default function AdminCatalogVerificationPanel() {
  return (
    <AdminGate
      title="راستی‌آزمایی و ورود رسمی کاتالوگ آموزشی"
      description="تکمیل کدهای رسمی کتاب‌ها، لینک‌های chap.sch.ir، تأیید رشته‌های فنی‌وحرفه‌ای و کاردانش و مشاهدهٔ گزارش catalog_import_runs."
    >
      {({ authHeaders, onUnauthorized }) => (
        <AdminCatalogVerificationBody authHeaders={authHeaders} onUnauthorized={onUnauthorized} />
      )}
    </AdminGate>
  );
}
