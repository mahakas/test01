"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  FlaskConical,
  ListChecks,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Trash2,
} from "lucide-react";
import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized?: () => void;
};

type SubTab = "overview" | "queue" | "policies" | "playground";

type OverviewData = {
  window_days: number;
  engine_status: {
    sympy_available: boolean;
    sympy_version: string | null;
    active_engine: string;
    unsafe_eval_used: boolean;
    default_timeout_sec: number;
  };
  policy_count: number;
  totals: {
    total: number;
    pass: number;
    repaired: number;
    refused: number;
    flagged: number;
    pass_rate_pct: number;
    repair_rate_pct: number;
    refuse_rate_pct: number;
    flagged_rate_pct: number;
    avg_latency_ms: number;
    avg_confidence: number;
    pending_review_count: number;
    linked_feedback_count: number;
  };
  layer_failures: {
    citation: number;
    quote: number;
    math: number;
    llm_or_grade: number;
  };
  daily_series: Array<{
    date: string;
    total: number;
    pass: number;
    repaired: number;
    refused: number;
    flagged: number;
  }>;
  by_subject: Array<{
    subject_key: string;
    total: number;
    pass: number;
    repaired: number;
    refused: number;
    flagged: number;
  }>;
};

type PolicyRow = {
  id: number;
  policy_key: string;
  display_name: string;
  grade_number: number | null;
  subject_key: string | null;
  strictness_mode: "off" | "advisory" | "standard" | "strict";
  enable_citation_check: boolean;
  enable_quote_check: boolean;
  enable_math_check: boolean;
  enable_llm_verifier: boolean;
  enable_auto_repair: boolean;
  min_quote_overlap: number;
  min_confidence_score: number;
  fail_closed_on_math_error: boolean;
  fail_closed_on_quote_mismatch: boolean;
  max_repair_attempts: number;
  is_active: boolean;
  notes: string | null;
  updated_by: string | null;
};

type LogRow = {
  id: string;
  audit_id: string | null;
  feedback_id: string | null;
  feedback: {
    id: string;
    verdict: string;
    reason: string | null;
    note: string | null;
  } | null;
  feature_key: string;
  grade_number: number | null;
  subject_key: string | null;
  policy_key: string;
  strictness_mode: string;
  verdict: string;
  confidence_score: number;
  confidence_label: string;
  citation_ok: boolean;
  quote_ok: boolean;
  math_ok: boolean;
  llm_ok: boolean | null;
  repair_attempted: boolean;
  repair_succeeded: boolean;
  math_engine: string | null;
  math_claims_checked: number;
  quote_claims_checked: number;
  issues_count: number;
  latency_ms: number;
  question_preview: string | null;
  original_answer_preview: string | null;
  final_answer_preview: string | null;
  review_status: string;
  reviewed_by: string | null;
  reviewer_note: string | null;
  created_at: string | null;
};

type PlaygroundResult = {
  log_id: string | null;
  verdict: string;
  confidence_score: number;
  confidence_label: string;
  refusal_reason: string | null;
  final_answer: string;
  policy_key: string;
  strictness_mode: string;
  math_engine: string;
  latency_ms: number;
  issues: Array<Record<string, unknown>>;
  layer_results: Record<string, unknown>;
};

const VERDICT_FA: Record<string, string> = {
  pass: "تأییدشده",
  repaired: "اصلاح خودکار",
  refused: "ردشده (fail-closed)",
  flagged: "نیازمند بررسی",
};

const MODE_FA: Record<string, string> = {
  off: "حداقلی (فقط استناد)",
  advisory: "هشداری (advisory)",
  standard: "استاندارد",
  strict: "سخت‌گیرانه (strict)",
};

const REVIEW_FA: Record<string, string> = {
  none: "بدون نیاز",
  pending: "در صف بررسی",
  approved: "تأیید انسانی",
  rejected: "رد انسانی",
  escalated: "ارجاع به تیم علمی",
};

export default function AdminVerificationPanel({ authHeaders, onUnauthorized }: Props) {
  const [subTab, setSubTab] = useState<SubTab>("overview");
  const [days, setDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [policies, setPolicies] = useState<PolicyRow[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [logsTotal, setLogsTotal] = useState(0);

  // Queue filters
  const [verdictFilter, setVerdictFilter] = useState("");
  const [reviewFilter, setReviewFilter] = useState("");
  const [onlyFeedback, setOnlyFeedback] = useState(false);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});

  // Policy form
  const [pKey, setPKey] = useState("");
  const [pName, setPName] = useState("");
  const [pGrade, setPGrade] = useState("");
  const [pSubject, setPSubject] = useState("");
  const [pMode, setPMode] = useState<"off" | "advisory" | "standard" | "strict">("strict");
  const [pMinQuote, setPMinQuote] = useState("0.75");
  const [pLlm, setPLlm] = useState(false);
  const [pRepair, setPRepair] = useState(true);
  const [pFailMath, setPFailMath] = useState(true);
  const [pFailQuote, setPFailQuote] = useState(true);

  // Playground form
  const [pgQuestion, setPgQuestion] = useState("نیروی خالص جسم ۴ کیلوگرمی با شتاب ۵ چقدر است؟");
  const [pgAnswer, setPgAnswer] = useState("طبق صفحهٔ ۱۰، داریم $F = 4 \\times 5 = 25\\ \\text{N}$.");
  const [pgSource, setPgSource] = useState(
    "قانون دوم نیوتن بیان می‌کند که شتاب جسم با نیروی خالص وارد بر آن نسبت مستقیم دارد: F = m * a."
  );
  const [pgPages, setPgPages] = useState("10, 14");
  const [pgGrade, setPgGrade] = useState("10");
  const [pgSubject, setPgSubject] = useState("فیزیک");
  const [pgMode, setPgMode] = useState<"" | "advisory" | "standard" | "strict">("strict");
  const [pgResult, setPgResult] = useState<PlaygroundResult | null>(null);

  const mutateHeaders = useCallback(async (): Promise<Record<string, string>> => {
    const csrf = await ensureCsrfToken();
    return {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    };
  }, [authHeaders]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "60" });
      if (verdictFilter) qs.set("verdict", verdictFilter);
      if (reviewFilter) qs.set("review_status", reviewFilter);
      if (onlyFeedback) qs.set("only_with_feedback", "true");

      const [ovRes, polRes, logRes] = await Promise.all([
        fetch(`/api/v1/admin/verification/overview?days=${days}`, { headers: authHeaders }),
        fetch("/api/v1/admin/verification/policies", { headers: authHeaders }),
        fetch(`/api/v1/admin/verification/logs?${qs.toString()}`, { headers: authHeaders }),
      ]);
      if (ovRes.status === 401 || ovRes.status === 403 || polRes.status === 401) {
        onUnauthorized?.();
        return;
      }
      if (!ovRes.ok) {
        const b = await ovRes.json().catch(() => null);
        throw new Error(detailToMessage(b?.detail, "دریافت آمار راستی‌آزمایی ناموفق بود."));
      }
      setOverview((await ovRes.json()) as OverviewData);
      if (polRes.ok) {
        const pData = (await polRes.json()) as { items?: PolicyRow[] };
        setPolicies(pData.items ?? []);
      }
      if (logRes.ok) {
        const lData = (await logRes.json()) as { total?: number; items?: LogRow[] };
        setLogs(lData.items ?? []);
        setLogsTotal(Number(lData.total ?? 0));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بارگذاری مرکز راستی‌آزمایی");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, days, onUnauthorized, onlyFeedback, reviewFilter, verdictFilter]);

  useEffect(() => {
    let active = true;
    (async () => {
      if (!active) return;
      await loadAll();
    })();
    return () => {
      active = false;
    };
  }, [loadAll]);

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pKey.trim() || !pName.trim()) {
      setError("شناسهٔ سیاست و عنوان نمایشی الزامی است.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const encoded = pKey
        .trim()
        .split("/")
        .map((s) => encodeURIComponent(s))
        .join("/");
      const res = await fetch(`/api/v1/admin/verification/policies/${encoded}`, {
        method: "PUT",
        headers,
        body: JSON.stringify({
          display_name: pName.trim(),
          grade_number: pGrade.trim() ? Number.parseInt(pGrade, 10) : null,
          subject_key: pSubject.trim() || null,
          strictness_mode: pMode,
          enable_citation_check: true,
          enable_quote_check: true,
          enable_math_check: true,
          enable_llm_verifier: pLlm,
          enable_auto_repair: pRepair,
          min_quote_overlap: Number.parseFloat(pMinQuote) || 0.72,
          min_confidence_score: pMode === "strict" ? 0.72 : 0.65,
          fail_closed_on_math_error: pFailMath,
          fail_closed_on_quote_mismatch: pFailQuote,
          max_repair_attempts: 1,
          is_active: true,
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "ذخیرهٔ سیاست ناموفق بود."));
      }
      setNotice(`سیاست «${pKey.trim()}» ذخیره شد.`);
      setPKey("");
      setPName("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ذخیرهٔ سیاست");
    } finally {
      setBusy(false);
    }
  };

  const handleDeletePolicy = async (key: string) => {
    setBusy(true);
    setError(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch(`/api/v1/admin/verification/policies/${encodeURIComponent(key)}`, {
        method: "DELETE",
        headers,
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(detailToMessage(data?.detail, "حذف سیاست ناموفق بود."));
      setNotice(`سیاست «${key}» حذف شد.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در حذف سیاست");
    } finally {
      setBusy(false);
    }
  };

  const handleReview = async (
    logId: string,
    status: "approved" | "rejected" | "escalated"
  ) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch(`/api/v1/admin/verification/logs/${encodeURIComponent(logId)}/review`, {
        method: "PATCH",
        headers,
        body: JSON.stringify({
          review_status: status,
          reviewer_note: reviewNotes[logId]?.trim() || null,
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(detailToMessage(data?.detail, "ثبت تصمیم ناموفق بود."));
      setNotice(`وضعیت لاگ به «${REVIEW_FA[status]}» تغییر یافت.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ثبت تصمیم بررسی انسانی");
    } finally {
      setBusy(false);
    }
  };

  const handleRunPlayground = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const headers = await mutateHeaders();
      const citations = pgPages
        .split(/[,،\s]+/)
        .map((x) => Number.parseInt(x.trim(), 10))
        .filter((n) => Number.isFinite(n) && n > 0)
        .map((p) => ({ book_id: 1, printed_page_number: p, pdf_page_index: p }));
      const res = await fetch("/api/v1/admin/verification/test", {
        method: "POST",
        headers,
        body: JSON.stringify({
          question: pgQuestion,
          answer: pgAnswer,
          source_texts: pgSource.trim() ? [pgSource] : [],
          citations,
          grade_number: pgGrade.trim() ? Number.parseInt(pgGrade, 10) : null,
          subject_key: pgSubject.trim() || null,
          strictness_override: pgMode || null,
          run_llm_verifier: false,
          persist_log: false,
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(detailToMessage(data?.detail, "اجرای تست ۵لایه ناموفق بود."));
      setPgResult(data as PlaygroundResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در آزمایشگاه راستی‌آزمایی");
    } finally {
      setBusy(false);
    }
  };

  const maxDaily = Math.max(
    1,
    ...(overview?.daily_series ?? []).map((d) => d.total)
  );

  return (
    <div className="space-y-5" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900 dark:text-slate-100">
            <ShieldCheck size={20} className="text-emerald-600" />
            مرکز راستی‌آزمایی پاسخ (Answer Verification Center)
          </h2>
          <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
            پایپ‌لاین ۵لایه ضدتوهم: استناد صفحه چاپی · تطابق نقل‌قول فارسی · راستی‌آزمای نمادین SymPy/AST (بدون eval) · Verifier مستقل · اصلاح خودکار / fail-closed.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="بازه آماری"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2.5 py-1.5 text-xs"
          >
            <option value={7}>۷ روز اخیر</option>
            <option value={30}>۳۰ روز اخیر</option>
            <option value={90}>۹۰ روز اخیر</option>
          </select>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-xs font-medium disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            به‌روزرسانی
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {overview && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">نرخ تأیید (Pass)</div>
            <div className="mt-1 text-lg font-bold text-emerald-600">
              {overview.totals.pass_rate_pct}%
            </div>
            <div className="text-[11px] text-slate-500">
              {overview.totals.pass} از {overview.totals.total} پاسخ
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">نرخ اصلاح خودکار (Repair)</div>
            <div className="mt-1 text-lg font-bold text-sky-600">
              {overview.totals.repair_rate_pct}%
            </div>
            <div className="text-[11px] text-slate-500">{overview.totals.repaired} مورد</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">نرخ رد شفاف (Refuse)</div>
            <div className="mt-1 text-lg font-bold text-rose-600">
              {overview.totals.refuse_rate_pct}%
            </div>
            <div className="text-[11px] text-slate-500">{overview.totals.refused} مورد</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">صف بررسی انسانی</div>
            <div className="mt-1 text-lg font-bold text-amber-600">
              {overview.totals.pending_review_count}
            </div>
            <div className="text-[11px] text-slate-500">
              متصل به بازخورد: {overview.totals.linked_feedback_count}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">موتور ریاضی و تأخیر</div>
            <div className="mt-1 text-sm font-bold font-mono">
              {overview.engine_status.active_engine}
              {overview.engine_status.sympy_version ? ` ${overview.engine_status.sympy_version}` : ""}
            </div>
            <div className="text-[11px] text-slate-500">
              میانگین: {overview.totals.avg_latency_ms}ms · بدون eval
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-700 pb-2">
        {(
          [
            ["overview", "نمودار نرخ‌ها و لایه‌ها", Activity],
            ["queue", `صف بررسی انسانی و لاگ‌ها (${logsTotal})`, ListChecks],
            ["policies", `سیاست‌های درس/پایه (${policies.length})`, Sliders],
            ["playground", "آزمایشگاه تست زنده", FlaskConical],
          ] as const
        ).map(([key, label, Icon]) => (
          <button
            key={key}
            type="button"
            onClick={() => setSubTab(key)}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold ${
              subTab === key
                ? "bg-emerald-600 text-white"
                : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
            }`}
          >
            <Icon size={14} />
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: Overview Chart & Layer Breakdown */}
      {subTab === "overview" && overview && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
            <div className="flex items-center justify-between text-xs font-bold">
              <span>نمودار روزانه pass / repair / refuse</span>
              <span className="flex items-center gap-2 text-[10px] font-normal">
                <span className="text-emerald-600">● Pass</span>
                <span className="text-sky-600">● Repair</span>
                <span className="text-amber-600">● Flag</span>
                <span className="text-rose-600">● Refuse</span>
              </span>
            </div>
            {overview.daily_series.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-500">
                هنوز لاگ راستی‌آزمایی در این بازه ثبت نشده است.
              </div>
            ) : (
              <div className="space-y-2" data-testid="verification-rate-chart">
                {overview.daily_series.slice(-14).map((d) => {
                  const pct = (n: number) => `${Math.round((n / maxDaily) * 100)}%`;
                  return (
                    <div key={d.date} className="flex items-center gap-2 text-[11px]">
                      <span className="w-20 shrink-0 font-mono text-slate-500">{d.date}</span>
                      <div className="flex h-4 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                        {d.pass > 0 && (
                          <div
                            style={{ width: pct(d.pass) }}
                            className="bg-emerald-500"
                            title={`Pass: ${d.pass}`}
                          />
                        )}
                        {d.repaired > 0 && (
                          <div
                            style={{ width: pct(d.repaired) }}
                            className="bg-sky-500"
                            title={`Repaired: ${d.repaired}`}
                          />
                        )}
                        {d.flagged > 0 && (
                          <div
                            style={{ width: pct(d.flagged) }}
                            className="bg-amber-400"
                            title={`Flagged: ${d.flagged}`}
                          />
                        )}
                        {d.refused > 0 && (
                          <div
                            style={{ width: pct(d.refused) }}
                            className="bg-rose-500"
                            title={`Refused: ${d.refused}`}
                          />
                        )}
                      </div>
                      <span className="w-8 text-left font-mono">{d.total}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
            <div className="text-xs font-bold">خطاهای شناسایی‌شده به تفکیک لایه</div>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              {(
                [
                  ["لایه ۱ — استناد صفحهٔ چاپی", overview.layer_failures.citation],
                  ["لایه ۲ — نقل‌قول در منبع فارسی", overview.layer_failures.quote],
                  ["لایه ۳ — محاسبات ریاضی/فیزیک", overview.layer_failures.math],
                  ["لایه ۴ — Verifier / تناسب پایه", overview.layer_failures.llm_or_grade],
                ] as const
              ).map(([label, count]) => (
                <div
                  key={label}
                  className="rounded-xl border border-slate-200 dark:border-slate-700 p-3 flex items-center justify-between"
                >
                  <span className="text-[11px]">{label}</span>
                  <span className="font-mono font-bold text-rose-600">{count}</span>
                </div>
              ))}
            </div>
            {overview.by_subject.length > 0 && (
              <div className="pt-2">
                <div className="mb-1.5 text-xs font-bold">تفکیک بر اساس درس</div>
                <table className="w-full text-right text-[11px]">
                  <thead>
                    <tr className="text-slate-500 border-b">
                      <th className="py-1">درس</th>
                      <th className="py-1">کل</th>
                      <th className="py-1 text-emerald-600">Pass</th>
                      <th className="py-1 text-sky-600">Repair</th>
                      <th className="py-1 text-rose-600">Refuse</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.by_subject.map((s) => (
                      <tr key={s.subject_key} className="border-b border-slate-100 dark:border-slate-800">
                        <td className="py-1 font-medium">{s.subject_key}</td>
                        <td className="py-1 font-mono">{s.total}</td>
                        <td className="py-1 font-mono text-emerald-600">{s.pass}</td>
                        <td className="py-1 font-mono text-sky-600">{s.repaired}</td>
                        <td className="py-1 font-mono text-rose-600">{s.refused}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: Human Review Queue & Logs */}
      {subTab === "queue" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="فیلتر نتیجه"
              value={verdictFilter}
              onChange={(e) => setVerdictFilter(e.target.value)}
              className="rounded-xl border px-2.5 py-1.5"
            >
              <option value="">همه نتایج</option>
              {Object.entries(VERDICT_FA).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <select
              aria-label="فیلتر وضعیت بررسی"
              value={reviewFilter}
              onChange={(e) => setReviewFilter(e.target.value)}
              className="rounded-xl border px-2.5 py-1.5"
            >
              <option value="">همه وضعیت‌های بررسی</option>
              {Object.entries(REVIEW_FA).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={onlyFeedback}
                onChange={(e) => setOnlyFeedback(e.target.checked)}
              />
              فقط دارای بازخورد دانش‌آموز
            </label>
          </div>

          <div className="space-y-2.5">
            {logs.map((row) => (
              <div
                key={row.id}
                className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3.5 text-xs space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        row.verdict === "pass"
                          ? "bg-emerald-100 text-emerald-800"
                          : row.verdict === "repaired"
                            ? "bg-sky-100 text-sky-800"
                            : row.verdict === "refused"
                              ? "bg-rose-100 text-rose-800"
                              : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {VERDICT_FA[row.verdict] ?? row.verdict}
                    </span>
                    <span className="font-mono text-[10px] text-slate-500">
                      اطمینان: {Math.round(row.confidence_score * 100)}% · {row.latency_ms}ms
                    </span>
                    {row.subject_key && (
                      <span className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 text-[10px]">
                        {row.subject_key} {row.grade_number ? `(پایه ${row.grade_number})` : ""}
                      </span>
                    )}
                    {row.feedback && (
                      <span className="rounded-full bg-rose-50 border border-rose-200 text-rose-700 px-2 py-0.5 text-[10px]">
                        بازخورد دانش‌آموز: {row.feedback.verdict === "down" ? "منفی" : "مثبت"}
                        {row.feedback.reason ? ` (${row.feedback.reason})` : ""}
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] font-semibold text-slate-600">
                    {REVIEW_FA[row.review_status] ?? row.review_status}
                  </span>
                </div>

                {row.question_preview && (
                  <div className="text-slate-700 dark:text-slate-200">
                    <b>سؤال:</b> {row.question_preview}
                  </div>
                )}
                {row.original_answer_preview && (
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-800/60 p-2 text-[11px]">
                    <b>پاسخ اولیه:</b> {row.original_answer_preview}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <input
                    type="text"
                    placeholder="یادداشت بررسی انسانی..."
                    value={reviewNotes[row.id] ?? row.reviewer_note ?? ""}
                    onChange={(e) =>
                      setReviewNotes((prev) => ({ ...prev, [row.id]: e.target.value }))
                    }
                    className="min-w-[200px] flex-1 rounded-lg border px-2.5 py-1 text-[11px]"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReview(row.id, "approved")}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 text-white px-2.5 py-1 text-[11px]"
                  >
                    <CheckCircle2 size={12} /> تأیید
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReview(row.id, "rejected")}
                    className="inline-flex items-center gap-1 rounded-lg bg-rose-600 text-white px-2.5 py-1 text-[11px]"
                  >
                    <ShieldAlert size={12} /> رد
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReview(row.id, "escalated")}
                    className="rounded-lg border px-2.5 py-1 text-[11px]"
                  >
                    ارجاع علمی
                  </button>
                </div>
              </div>
            ))}
            {logs.length === 0 && (
              <div className="rounded-2xl border p-8 text-center text-xs text-slate-500">
                موردی مطابق فیلتر انتخاب‌شده یافت نشد.
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: Subject/Grade Policies */}
      {subTab === "policies" && (
        <div className="space-y-4">
          <form
            onSubmit={handleSavePolicy}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3 text-xs"
          >
            <h3 className="font-bold">افزودن / ویرایش سیاست سخت‌گیری درس یا پایه</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              <input
                type="text"
                placeholder="شناسه سیاست (مثلاً grade:12:subject:chem)"
                value={pKey}
                onChange={(e) => setPKey(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="عنوان نمایشی"
                value={pName}
                onChange={(e) => setPName(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <select
                value={pMode}
                onChange={(e) =>
                  setPMode(e.target.value as "off" | "advisory" | "standard" | "strict")
                }
                className="rounded-lg border px-2.5 py-1.5"
              >
                {Object.entries(MODE_FA).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <input
                type="number"
                min={1}
                max={12}
                placeholder="پایه تحصیلی (اختیاری ۱..۱۲)"
                value={pGrade}
                onChange={(e) => setPGrade(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="نام درس (مثلاً ریاضی، فیزیک، شیمی)"
                value={pSubject}
                onChange={(e) => setPSubject(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="0.01"
                min={0}
                max={1}
                placeholder="حداقل همپوشانی نقل‌قول (0..1)"
                value={pMinQuote}
                onChange={(e) => setPMinQuote(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
            </div>
            <div className="flex flex-wrap gap-4 text-[11px]">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={pFailMath}
                  onChange={(e) => setPFailMath(e.target.checked)}
                />
                رد خودکار در خطای ریاضی
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={pFailQuote}
                  onChange={(e) => setPFailQuote(e.target.checked)}
                />
                رد خودکار در نقل‌قول نامنطبق
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={pRepair}
                  onChange={(e) => setPRepair(e.target.checked)}
                />
                ۱ تلاش اصلاح خودکار (retry repair)
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={pLlm}
                  onChange={(e) => setPLlm(e.target.checked)}
                />
                فعال‌سازی Verifier LLM مستقل
              </label>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 text-white px-4 py-1.5 font-semibold"
            >
              <Plus size={14} /> ذخیره سیاست
            </button>
          </form>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70">
                <tr>
                  <th className="px-3 py-2">کلید</th>
                  <th className="px-3 py-2">عنوان</th>
                  <th className="px-3 py-2">سطح سخت‌گیری</th>
                  <th className="px-3 py-2">آستانه نقل‌قول</th>
                  <th className="px-3 py-2">Verifier LLM</th>
                  <th className="px-3 py-2">عملیات</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {policies.map((p) => (
                  <tr key={p.policy_key}>
                    <td className="px-3 py-2 font-mono">{p.policy_key}</td>
                    <td className="px-3 py-2">{p.display_name}</td>
                    <td className="px-3 py-2">{MODE_FA[p.strictness_mode] ?? p.strictness_mode}</td>
                    <td className="px-3 py-2 font-mono">{p.min_quote_overlap}</td>
                    <td className="px-3 py-2">{p.enable_llm_verifier ? "روشن" : "خاموش"}</td>
                    <td className="px-3 py-2 flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setPKey(p.policy_key);
                          setPName(p.display_name);
                          setPGrade(p.grade_number ? String(p.grade_number) : "");
                          setPSubject(p.subject_key ?? "");
                          setPMode(p.strictness_mode);
                          setPMinQuote(String(p.min_quote_overlap));
                          setPLlm(p.enable_llm_verifier);
                          setPRepair(p.enable_auto_repair);
                          setPFailMath(p.fail_closed_on_math_error);
                          setPFailQuote(p.fail_closed_on_quote_mismatch);
                        }}
                        className="rounded border px-2 py-0.5 text-[11px]"
                      >
                        ویرایش
                      </button>
                      {p.policy_key !== "default" && (
                        <button
                          type="button"
                          aria-label={`حذف ${p.policy_key}`}
                          onClick={() => void handleDeletePolicy(p.policy_key)}
                          className="rounded p-1 text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 size={13} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: Live Playground */}
      {subTab === "playground" && (
        <div className="space-y-4">
          <form
            onSubmit={handleRunPlayground}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3 text-xs"
          >
            <h3 className="font-bold">تست زندهٔ پایپ‌لاین ۵لایه روی پاسخ نمونه</h3>
            <input
              type="text"
              value={pgQuestion}
              onChange={(e) => setPgQuestion(e.target.value)}
              placeholder="سؤال دانش‌آموز"
              className="w-full rounded-lg border px-3 py-1.5"
            />
            <textarea
              rows={3}
              value={pgAnswer}
              onChange={(e) => setPgAnswer(e.target.value)}
              placeholder="پاسخ پیشنهادی معلم"
              className="w-full rounded-lg border px-3 py-2"
            />
            <textarea
              rows={2}
              value={pgSource}
              onChange={(e) => setPgSource(e.target.value)}
              placeholder="متن منبع کتاب درسی"
              className="w-full rounded-lg border px-3 py-2"
            />
            <div className="grid gap-3 sm:grid-cols-4">
              <input
                type="text"
                value={pgPages}
                onChange={(e) => setPgPages(e.target.value)}
                placeholder="صفحات مجاز (مثلاً 10, 14)"
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                value={pgGrade}
                onChange={(e) => setPgGrade(e.target.value)}
                placeholder="پایه"
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                value={pgSubject}
                onChange={(e) => setPgSubject(e.target.value)}
                placeholder="درس"
                className="rounded-lg border px-2.5 py-1.5"
              />
              <select
                value={pgMode}
                onChange={(e) =>
                  setPgMode(e.target.value as "" | "advisory" | "standard" | "strict")
                }
                className="rounded-lg border px-2.5 py-1.5"
              >
                <option value="">مطابق سیاست درس</option>
                <option value="advisory">advisory</option>
                <option value="standard">standard</option>
                <option value="strict">strict</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 text-white px-4 py-1.5 font-semibold"
            >
              <FlaskConical size={14} /> اجرای راستی‌آزمایی
            </button>
          </form>

          {pgResult && (
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 text-xs space-y-2">
              <div className="flex flex-wrap items-center gap-3">
                <span>
                  نتیجه: <b>{VERDICT_FA[pgResult.verdict] ?? pgResult.verdict}</b>
                </span>
                <span className="font-mono">
                  اطمینان: {Math.round(pgResult.confidence_score * 100)}%
                </span>
                <span className="font-mono">موتور: {pgResult.math_engine}</span>
                <span className="font-mono">{pgResult.latency_ms}ms</span>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-2.5">
                <b>خروجی نهایی:</b> {pgResult.final_answer}
              </div>
              {pgResult.issues.length > 0 && (
                <pre
                  dir="ltr"
                  className="overflow-x-auto rounded-lg bg-rose-50 dark:bg-rose-950/40 p-2.5 text-[11px] text-rose-900 dark:text-rose-200"
                >
                  {JSON.stringify(pgResult.issues, null, 2)}
                </pre>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
