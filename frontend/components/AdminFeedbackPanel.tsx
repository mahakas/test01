"use client";

import { cardClass, tableClass } from "@/components/ui";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Eye,
  LoaderCircle,
  MessageSquareWarning,
  RefreshCw,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import AdminAuditDetailDrawer from "@/components/AdminAuditDetailDrawer";
import type { AdminAuditDetail } from "@/lib/adminAuditTypes";

/**
 * «بازخورد پاسخ‌ها» — the review queue for student votes on AI answers.
 *
 * This used to sit at the bottom of the Glass-Box (observability) tab, below a
 * very long audit table, so it was effectively invisible from the sidebar. It is
 * now its own `?tab=feedback` destination.
 *
 * The working context (verdict / review status / page / range) lives in the URL as
 * `feedback=…&review=…&fb_page=…`, read back on mount, so refresh and shared links
 * restore the exact view — the same Phase 06 contract the other admin lists follow.
 */

export type AdminAnswerFeedback = {
  id: string;
  user_id: string;
  audit_id: string | null;
  chat_session_id: string | null;
  feature_key: string;
  mode: string | null;
  verdict: "up" | "down";
  reason: string | null;
  note: string | null;
  answer_preview: string | null;
  review_status: "open" | "reviewing" | "closed";
  reviewed_by: string | null;
  reviewed_at: string | null;
  admin_note: string | null;
  created_at: string | null;
  model_name: string | null;
  rag_hit_count: number | null;
  audit_status: string | null;
  audit_flag_reason: string | null;
};

export type FeedbackListPayload = {
  total: number;
  limit: number;
  offset: number;
  items: AdminAnswerFeedback[];
};

export type FeedbackSummaryPayload = {
  days: number;
  totals: { up: number; down: number; open: number; closed: number; satisfaction: number | null };
  by_reason: Record<string, number>;
};

const FEEDBACK_REASON_LABELS: Record<string, string> = {
  wrong_answer: "پاسخ نادرست",
  not_from_book: "ناهمخوان با کتاب",
  unclear: "نامفهوم/ناقص",
  inappropriate: "محتوای نامناسب",
  other: "دلیل دیگر",
  unspecified: "بدون دلیل",
};

const REVIEW_STATUS_LABELS: Record<string, string> = {
  open: "باز",
  reviewing: "در حال بررسی",
  closed: "بسته‌شده",
};

const FEEDBACK_PAGE_SIZE = 10;

export default function AdminFeedbackPanel({
  authHeaders,
  onUnauthorized,
  days,
}: {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
  /** Range shared with the observability tab (1–365 days, default 30). */
  days: number;
}) {
  const urlParams = useMemo(() => {
    try {
      return new URLSearchParams(window.location.search);
    } catch {
      return new URLSearchParams();
    }
  }, []);

  const [feedback, setFeedback] = useState<FeedbackListPayload | null>(null);
  const [feedbackSummary, setFeedbackSummary] = useState<FeedbackSummaryPayload | null>(null);
  const [verdict, setVerdict] = useState(urlParams.get("feedback") ?? "");
  const [reviewStatus, setReviewStatus] = useState(urlParams.get("review") ?? "");
  const [page, setPage] = useState(() =>
    Math.max(0, Number.parseInt(urlParams.get("fb_page") ?? "0", 10) || 0)
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminAuditDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Mirror the working context into the URL without pushing history entries.
  useEffect(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      if (verdict) params.set("feedback", verdict);
      else params.delete("feedback");
      if (reviewStatus) params.set("review", reviewStatus);
      else params.delete("review");
      if (page > 0) params.set("fb_page", String(page));
      else params.delete("fb_page");
      window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}`);
    } catch {
      // history is best-effort
    }
  }, [verdict, reviewStatus, page]);

  const handle = useCallback(
    (status: number) => {
      if (status === 401) onUnauthorized();
      return status >= 200 && status < 300;
    },
    [onUnauthorized]
  );

  const feedbackQuery = useMemo(() => {
    const params = new URLSearchParams();
    if (verdict) params.set("verdict", verdict);
    if (reviewStatus) params.set("review_status", reviewStatus);
    params.set("days", String(days));
    params.set("limit", String(FEEDBACK_PAGE_SIZE));
    params.set("offset", String(page * FEEDBACK_PAGE_SIZE));
    return params.toString();
  }, [days, page, reviewStatus, verdict]);

  const loadFeedback = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [listRes, summaryRes] = await Promise.all([
        fetch(`/api/v1/admin/feedback?${feedbackQuery}`, {
          credentials: "same-origin",
          headers: authHeaders,
        }),
        fetch(`/api/v1/admin/feedback/summary?days=${days}`, {
          credentials: "same-origin",
          headers: authHeaders,
        }),
      ]);
      if (!handle(listRes.status) || !handle(summaryRes.status)) {
        setError("دسترسی مدیریت منقضی شده است.");
        return;
      }
      setFeedback((await listRes.json()) as FeedbackListPayload);
      setFeedbackSummary((await summaryRes.json()) as FeedbackSummaryPayload);
    } catch {
      setError("بارگذاری بازخوردها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, days, feedbackQuery, handle]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadFeedback();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadFeedback]);

  async function reviewFeedback(id: string, next: AdminAnswerFeedback["review_status"]) {
    setBusyId(id);
    try {
      const response = await fetch(`/api/v1/admin/feedback/${id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ review_status: next }),
      });
      if (!handle(response.status)) return;
      setMessage(
        next === "closed"
          ? "بازخورد بررسی‌شده بسته شد."
          : next === "reviewing"
            ? "بازخورد به «در حال بررسی» منتقل شد."
            : "بازخورد باز شد."
      );
      await loadFeedback();
    } finally {
      setBusyId(null);
    }
  }

  async function openDetail(id: string) {
    setDetailLoading(true);
    try {
      const response = await fetch(`/api/v1/admin/audit-logs/${id}`, {
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (!handle(response.status)) return;
      const payload = await response.json();
      setDetail(payload.item as AdminAuditDetail);
    } finally {
      setDetailLoading(false);
    }
  }

  const totalPages = feedback ? Math.max(1, Math.ceil(feedback.total / FEEDBACK_PAGE_SIZE)) : 1;

  return (
    <div className="admin-billing-stack">
      {message && (
        <div className="success-note admin-banner">
          <CheckCircle2 size={15} />
          {message}
        </div>
      )}
      {error && <div className="inline-error admin-banner">{error}</div>}

      <section className={cardClass("admin")} id="answer-feedback">
        <div className="card-heading">
          <div>
            <h2>بازخورد پاسخ‌ها</h2>
            <p>
              رأی دانش‌آموزان به پاسخ‌های هوش مصنوعی (👍/👎) با دلیل و توضیح، در بازهٔ {days} روز
              اخیر. هر رأی منفی به‌صورت خودکار در صف بازبینی قرار می‌گیرد و به رکورد Glass-Box همان
              پاسخ وصل است.
            </p>
          </div>
          <button type="button" className="admin-theme-chip" onClick={() => void loadFeedback()}>
            <RefreshCw size={14} /> بازخوانی
          </button>
        </div>

        {feedbackSummary && (
          <div className="admin-stat-grid">
            <StatCard
              label="رأی مثبت"
              value={feedbackSummary.totals.up}
              icon={<ThumbsUp size={16} />}
            />
            <StatCard
              label="رأی منفی"
              value={feedbackSummary.totals.down}
              icon={<ThumbsDown size={16} />}
            />
            <StatCard
              label="در انتظار بررسی"
              value={feedbackSummary.totals.open}
              icon={<MessageSquareWarning size={16} />}
            />
            <StatCard
              label="رضایت از پاسخ‌ها"
              value={
                feedbackSummary.totals.satisfaction == null
                  ? "—"
                  : `${(feedbackSummary.totals.satisfaction * 100).toLocaleString("fa-IR", {
                      maximumFractionDigits: 0,
                    })}٪`
              }
              icon={<CheckCircle2 size={16} />}
            />
          </div>
        )}

        {feedbackSummary && Object.keys(feedbackSummary.by_reason).length > 0 && (
          <div className="admin-chip-row" style={{ marginTop: 12 }}>
            {Object.entries(feedbackSummary.by_reason).map(([reason, count]) => (
              <span className="admin-status warn" key={reason}>
                {FEEDBACK_REASON_LABELS[reason] ?? reason}: {count}
              </span>
            ))}
          </div>
        )}

        <div className="admin-chip-row" style={{ margin: "14px 0" }}>
          <label className="form-field" style={{ minWidth: 140 }}>
            <span>نوع رأی</span>
            <select
              value={verdict}
              onChange={(event) => {
                setVerdict(event.target.value);
                setPage(0);
              }}
            >
              <option value="">همه</option>
              <option value="down">منفی (👎)</option>
              <option value="up">مثبت (👍)</option>
            </select>
          </label>
          <label className="form-field" style={{ minWidth: 150 }}>
            <span>وضعیت بررسی</span>
            <select
              value={reviewStatus}
              onChange={(event) => {
                setReviewStatus(event.target.value);
                setPage(0);
              }}
            >
              <option value="">همه</option>
              <option value="open">باز</option>
              <option value="reviewing">در حال بررسی</option>
              <option value="closed">بسته‌شده</option>
            </select>
          </label>
        </div>

        {loading ? (
          <div className="admin-empty">
            <div>
              <LoaderCircle size={22} className="spin" />
            </div>
            <b>در حال بارگذاری بازخوردها…</b>
          </div>
        ) : !feedback || feedback.items.length === 0 ? (
          <div className="admin-empty">
            <div>
              <MessageSquareWarning size={22} />
            </div>
            <b>بازخوردی با این فیلترها ثبت نشده است</b>
            <span>وقتی دانش‌آموزی به پاسخی رأی منفی بدهد، همراه با دلیل اینجا ظاهر می‌شود.</span>
          </div>
        ) : (
          <>
            <div className={tableClass("admin-wrap")}>
              <table className={tableClass("admin")}>
                <thead>
                  <tr>
                    <th>زمان</th>
                    <th>رأی</th>
                    <th>دلیل</th>
                    <th>بخشی از پاسخ</th>
                    <th>منابع</th>
                    <th>وضعیت</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {feedback.items.map((item) => (
                    <tr key={item.id}>
                      <td dir="ltr">
                        {item.created_at ? new Date(item.created_at).toLocaleString("fa-IR") : "—"}
                      </td>
                      <td>
                        <span className={`admin-status ${item.verdict === "up" ? "ok" : "bad"}`}>
                          {item.verdict === "up" ? <ThumbsUp size={12} /> : <ThumbsDown size={12} />}
                          {item.verdict === "up" ? "مثبت" : "منفی"}
                        </span>
                      </td>
                      <td>
                        {item.reason ? FEEDBACK_REASON_LABELS[item.reason] ?? item.reason : "—"}
                        {item.note && (
                          <div className="admin-muted" style={{ marginTop: 4 }}>
                            «{item.note}»
                          </div>
                        )}
                      </td>
                      <td style={{ maxWidth: 320 }}>
                        <span className="admin-muted" style={{ display: "block", lineHeight: 1.8 }}>
                          {(item.answer_preview ?? "—").slice(0, 140)}
                          {(item.answer_preview ?? "").length > 140 ? "…" : ""}
                        </span>
                      </td>
                      <td>{item.rag_hit_count ?? "—"}</td>
                      <td>
                        <span
                          className={`admin-status ${
                            item.review_status === "closed" ? "ok" : "warn"
                          }`}
                        >
                          {REVIEW_STATUS_LABELS[item.review_status] ?? item.review_status}
                        </span>
                      </td>
                      <td>
                        <div className="admin-chip-row">
                          {item.audit_id && (
                            <button
                              type="button"
                              className="admin-theme-chip"
                              onClick={() => void openDetail(item.audit_id!)}
                            >
                              <Eye size={14} /> رکورد AI
                            </button>
                          )}
                          {item.review_status !== "closed" ? (
                            <button
                              type="button"
                              className="admin-theme-chip"
                              disabled={busyId === item.id}
                              onClick={() => void reviewFeedback(item.id, "closed")}
                            >
                              <CheckCircle2 size={14} /> بستن
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="admin-theme-chip"
                              disabled={busyId === item.id}
                              onClick={() => void reviewFeedback(item.id, "open")}
                            >
                              <RefreshCw size={14} /> بازگشایی
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="admin-chip-row" style={{ justifyContent: "space-between", marginTop: 12 }}>
              <span className="admin-muted">
                {feedback.total.toLocaleString("fa-IR")} بازخورد · صفحه {page + 1} از{" "}
                {Math.max(1, Math.ceil(feedback.total / FEEDBACK_PAGE_SIZE))}
              </span>
              <div className="admin-chip-row">
                <button
                  type="button"
                  className="admin-theme-chip"
                  disabled={page === 0}
                  onClick={() => setPage((prev) => Math.max(0, prev - 1))}
                >
                  قبلی
                </button>
                <button
                  type="button"
                  className="admin-theme-chip"
                  disabled={page + 1 >= totalPages}
                  onClick={() => setPage((prev) => prev + 1)}
                >
                  بعدی
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      <AdminAuditDetailDrawer
        detail={detail}
        loading={detailLoading}
        onClose={() => setDetail(null)}
      />
    </div>
  );
}

function StatCard({
  label,
  value,
  icon,
}: {
  label: string;
  value: string | number;
  icon: React.ReactNode;
}) {
  return (
    <div className="admin-stat-card">
      <span className="admin-stat-icon">{icon}</span>
      <div>
        <span>{label}</span>
        <b>{typeof value === "number" ? value.toLocaleString("fa-IR") : value}</b>
      </div>
    </div>
  );
}
