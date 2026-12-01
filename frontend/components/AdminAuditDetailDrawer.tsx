"use client";

import { LoaderCircle, X } from "lucide-react";
import type { AdminAuditDetail } from "@/lib/adminAuditTypes";

const FEATURE_LABELS: Record<string, string> = {
  chat: "گفت‌وگو",
  solve: "حل تمرین",
  quiz: "آزمون",
  vision_ocr: "خواندن تصویر",
  stt: "گفتار به متن",
  embedding: "بردارسازی",
  embedding_query: "جست‌وجوی برداری",
  ingest_ocr: "پردازش کتاب",
  flashcards: "فلش‌کارت",
};

const STATUS_LABELS: Record<string, string> = {
  success: "موفق",
  error: "خطا",
  blocked: "مسدود",
  flagged: "علامت‌خورده",
};

/**
 * The Glass-Box record for one AI call: prompt, answer, citations, tokens, cost.
 *
 * Shared by the observability tab (opened from the audit table) and the feedback
 * tab (opened from «رکورد AI» on a vote), so a reviewer can jump from a bad vote
 * to the exact call the student judged without leaving the review queue.
 */
export default function AdminAuditDetailDrawer({
  detail,
  loading,
  onClose,
}: {
  detail: AdminAuditDetail | null;
  loading: boolean;
  onClose: () => void;
}) {
  if (!detail && !loading) return null;

  return (
    <div className="admin-drawer-scrim" role="presentation" onClick={onClose}>
      <aside
        className="admin-drawer"
        onClick={(event) => event.stopPropagation()}
        aria-label="جزئیات فراخوانی هوش مصنوعی"
      >
        <div className="card-heading">
          <div>
            <h2>جزئیات کامل فراخوانی</h2>
            <p dir="ltr">{detail?.id ?? "…"}</p>
          </div>
          <button type="button" className="admin-theme-chip" onClick={onClose}>
            <X size={14} /> بستن
          </button>
        </div>

        {loading || !detail ? (
          <div className="admin-empty">
            <div>
              <LoaderCircle size={22} className="spin" />
            </div>
            <b>در حال بارگذاری…</b>
          </div>
        ) : (
          <div className="admin-drawer-body">
            <dl className="admin-kv">
              <div>
                <dt>قابلیت</dt>
                <dd>{FEATURE_LABELS[detail.feature_key] ?? detail.feature_key}</dd>
              </div>
              <div>
                <dt>وضعیت</dt>
                <dd>
                  <span
                    className={`admin-status ${
                      detail.status === "success"
                        ? "ok"
                        : detail.status === "flagged"
                          ? "warn"
                          : "bad"
                    }`}
                  >
                    {STATUS_LABELS[detail.status] ?? detail.status}
                  </span>
                </dd>
              </div>
              <div>
                <dt>مدل</dt>
                <dd dir="ltr">{detail.model_name ?? "—"}</dd>
              </div>
              <div>
                <dt>کاربر</dt>
                <dd dir="ltr">{detail.user_id ?? "—"}</dd>
              </div>
              <div>
                <dt>نشست</dt>
                <dd dir="ltr">{detail.session_id ?? "—"}</dd>
              </div>
              <div>
                <dt>توکن ورودی / خروجی</dt>
                <dd dir="ltr">
                  {detail.tokens_in} / {detail.tokens_out}
                </dd>
              </div>
              <div>
                <dt>هزینهٔ تخمینی</dt>
                <dd dir="ltr">${detail.estimated_cost_usd.toFixed(6)}</dd>
              </div>
              <div>
                <dt>تأخیر</dt>
                <dd dir="ltr">{detail.latency_ms}ms</dd>
              </div>
              <div>
                <dt>تعداد منابع کتاب</dt>
                <dd>{detail.rag_hit_count}</dd>
              </div>
              {detail.flag_reason && (
                <div>
                  <dt>دلیل علامت</dt>
                  <dd>{detail.flag_reason}</dd>
                </div>
              )}
            </dl>

            {detail.error_message && (
              <div className="inline-error" dir="ltr">
                {detail.error_message}
              </div>
            )}

            <h3>پرامپت ارسالی</h3>
            <pre className="admin-code" dir="ltr">
              {JSON.stringify(detail.request_messages_json, null, 2)}
            </pre>

            <h3>پاسخ مدل</h3>
            <pre className="admin-code" dir="rtl">
              {detail.response_text ?? "—"}
            </pre>

            <h3>منابع کتاب (RAG)</h3>
            {detail.rag_citations_json.length === 0 ? (
              <div className="admin-muted">
                هیچ منبعی برای این پاسخ بازیابی نشد
                {detail.flag_reason === "rag_miss_in_textbook_strict_mode"
                  ? " — به همین دلیل به‌صورت خودکار علامت خورده است."
                  : "."}
              </div>
            ) : (
              <ul className="admin-citation-list">
                {detail.rag_citations_json.map((citation, index) => (
                  <li key={index}>
                    <b>{String(citation.book_title ?? "کتاب")}</b>
                    {citation.chapter_title ? ` · ${String(citation.chapter_title)}` : ""}
                    {citation.printed_page_number != null
                      ? ` · صفحهٔ ${String(citation.printed_page_number)}`
                      : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
