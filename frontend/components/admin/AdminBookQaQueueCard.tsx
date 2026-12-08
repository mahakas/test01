"use client";

import {
  CheckCircle2,
  ClipboardCheck,
  Eye,
  LoaderCircle,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import {
  catalogStatusLabel,
  formatFaNumber,
  type QaQueueScope,
} from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";
import { buttonClass, cardClass } from "@/components/ui";

const SCOPE_TABS: Array<{ key: QaQueueScope; label: string; countKey: keyof NonNullable<AdminBooksState["qaQueue"]>["summary"] }> = [
  { key: "pending", label: "در انتظار QA", countKey: "pending" },
  { key: "ready_to_approve", label: "آمادهٔ انتشار", countKey: "ready_to_approve" },
  { key: "rejected", label: "ردشده", countKey: "rejected" },
  { key: "approved", label: "منتشرشده", countKey: "approved" },
  { key: "all", label: "همه", countKey: "total" },
];

export default function AdminBookQaQueueCard({ state }: { state: AdminBooksState }) {
  const {
    qaScope,
    setQaScope,
    qaQueue,
    qaQueueLoading,
    refreshQaQueue,
    book,
    selectBookForQa,
    handleQaDecision,
    bookActionBusy,
  } = state;

  const summary = qaQueue?.summary;
  const items = qaQueue?.items ?? [];

  return (
    <section
      className={cardClass("admin")}
      style={{ marginBottom: 16 }}
      aria-label="صف تأیید انسانی QA کتاب‌های درسی"
    >
      <div className="card-heading">
        <div>
          <h2 style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <ClipboardCheck size={18} />
            صف تأیید انسانی انتشار کتاب‌ها (QA Gate)
          </h2>
          <p>
            انتشار خودکار غیرفعال است؛ هیچ کتابی تا پس از بررسی همهٔ صفحات (از جمله شکل‌ها، جدول‌ها و
            فرمول‌های ریاضی) و تأیید نهایی مدیر برای دانش‌آموزان و RAG نمایش داده نمی‌شود.
          </p>
        </div>
        <button
          type="button"
          className={buttonClass("outline")}
          disabled={qaQueueLoading}
          onClick={() => void refreshQaQueue()}
        >
          {qaQueueLoading ? <LoaderCircle className="spin" size={14} /> : <RefreshCw size={14} />}
          <span>بروزرسانی صف</span>
        </button>
      </div>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        {SCOPE_TABS.map((tab) => {
          const active = qaScope === tab.key;
          const cnt = summary ? summary[tab.countKey] : null;
          return (
            <button
              key={tab.key}
              type="button"
              className={active ? buttonClass("primary") : buttonClass("outline")}
              aria-pressed={active}
              onClick={() => setQaScope(tab.key)}
              style={{ fontSize: "0.84rem", padding: "6px 12px" }}
            >
              <span>{tab.label}</span>
              {cnt !== null && (
                <span style={{ opacity: 0.85, marginInlineStart: 4 }}>
                  ({formatFaNumber(cnt)})
                </span>
              )}
            </button>
          );
        })}
      </div>

      {qaQueueLoading && !qaQueue ? (
        <div className="review-loading">
          <LoaderCircle className="spin" size={16} />
          <span>در حال بارگذاری صف QA…</span>
        </div>
      ) : items.length === 0 ? (
        <div
          style={{
            padding: "12px 14px",
            borderRadius: 10,
            border: "1px dashed var(--border, #cbd5e1)",
            fontSize: "0.86rem",
            opacity: 0.82,
          }}
        >
          کتابی در این دسته از صف QA وجود ندارد.
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {items.map((item) => {
            const doneCount = item.pages.done ?? 0;
            const reviewCount = item.pages.needs_review ?? 0;
            const failedCount = item.pages.failed ?? 0;
            const selected = book?.id === item.id;
            const canApproveNow = !item.is_published && Boolean(item.qa_ready_to_approve);
            const badgeText = item.is_published
              ? "منتشرشده"
              : item.status === "ingesting"
                ? "در حال پردازش"
                : item.status === "failed"
                  ? "خطا در پردازش"
                  : (catalogStatusLabel[item.catalog_status ?? ""] ?? "در انتظار تأیید QA");

            return (
              <div
                key={item.id}
                data-qa-book-id={item.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                  flexWrap: "wrap",
                  padding: "10px 12px",
                  borderRadius: 10,
                  border: selected
                    ? "1.5px solid var(--accent, #2563eb)"
                    : "1px solid var(--border, #e2e8f0)",
                  fontSize: "0.85rem",
                }}
              >
                <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>
                      #{formatFaNumber(item.id)} · {item.title}
                    </strong>
                    {item.grade_number !== undefined && (
                      <span className="step-badge">پایهٔ {formatFaNumber(item.grade_number)}</span>
                    )}
                    <span className="step-badge">{badgeText}</span>
                    {(item.visual_pages_count ?? 0) > 0 && (
                      <span className="step-badge" title="صفحات دارای تصویر/جدول/فرمول بلوکی">
                        <ShieldAlert size={12} style={{ marginInlineEnd: 3 }} />
                        {formatFaNumber(item.visual_pages_count ?? 0)} صفحه بصری/ریاضی
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: "0.8rem", opacity: 0.8 }}>
                    تأییدشده: <b>{formatFaNumber(doneCount)}</b> · نیازمند بازبینی:{" "}
                    <b>{formatFaNumber(reviewCount)}</b> · خطا: <b>{formatFaNumber(failedCount)}</b>{" "}
                    از {formatFaNumber(item.total_pdf_pages)} صفحه
                    {item.qa_note ? ` · یادداشت: «${item.qa_note}»` : ""}
                  </div>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    onClick={() => selectBookForQa(item.id)}
                  >
                    <Eye size={14} />
                    <span>{selected ? "در حال بررسی" : "بررسی و بازبینی"}</span>
                  </button>
                  {canApproveNow && (
                    <button
                      type="button"
                      className={buttonClass("primary")}
                      disabled={bookActionBusy !== null}
                      onClick={() => void handleQaDecision(item.id, "approve")}
                    >
                      {bookActionBusy === "qa-approve" ? (
                        <LoaderCircle className="spin" size={14} />
                      ) : (
                        <CheckCircle2 size={14} />
                      )}
                      <span>تأیید و انتشار</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
