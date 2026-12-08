"use client";

import Link from "next/link";
import {
  Ban,
  BookOpen,
  CheckCircle2,
  Clock,
  Database,
  ExternalLink,
  History,
  LoaderCircle,
  Pencil,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import {
  catalogStatusLabel,
  formatFaNumber,
  qaDecisionLabel,
} from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";
import { buttonClass, cx, cardClass } from "@/components/ui";

export default function AdminBookStatusCard({ state }: { state: AdminBooksState }) {
  const {
    books,
    book,
    setBook,
    setPages,
    setPagesLoading,
    processedPages,
    progress,
    previewOpen,
    setPreviewOpen,
    setPreviewStatus,
    setPreviewVersion,
    openBookMetaEditor,
    editingBookMeta,
    setEditingBookMeta,
    editBookTitle,
    setEditBookTitle,
    editBookGrade,
    setEditBookGrade,
    editBookMajor,
    setEditBookMajor,
    handleSaveBookMeta,
    handleReindexBook,
    handleReprocessBook,
    handleDeleteBook,
    handleQaDecision,
    qaNote,
    setQaNote,
    qaHistory,
    qaHistoryLoading,
    bookActionBusy,
    bookActionMessage,
    setBookActionMessage,
    bookActionError,
    setBookActionError,
    deleteBookConfirm,
    setDeleteBookConfirm,
    deleteConflictDetail,
    setDeleteConflictDetail,
    selectPageForEdit,
    uploadMessage,
    setUploadMessage,
    setSaveMessage,
    fieldOptions,
  } = state;

  const isPublished = Boolean(
    book &&
      (book.is_published ??
        (book.status === "ready" &&
          (book.catalog_status === "approved" || book.catalog_status === "demo")))
  );
  const doneCount = book?.pages.done ?? 0;
  const reviewCount = book?.pages.needs_review ?? 0;
  const failedCount = book?.pages.failed ?? 0;
  const pendingCount = book?.pages.pending ?? 0;
  const blockingCount = reviewCount + failedCount + pendingCount;
  const canApprovePublish = Boolean(
    book &&
      !isPublished &&
      book.status !== "ingesting" &&
      book.status !== "failed" &&
      doneCount > 0 &&
      blockingCount === 0
  );

  return (
          <section className={cardClass("admin", "progress-card")}>
            <div className="card-heading">
              <div>
                <h2>وضعیت پردازش</h2>
                <p>استخراج صفحه‌به‌صفحه همراه با بازبینی‌پذیری.</p>
              </div>
              <span className="step-badge">۲</span>
            </div>

            {books.length > 0 && (
              <label className="form-field book-switcher">
                <span>انتخاب کتاب برای بررسی و بازبینی</span>
                <select
                  value={book?.id ?? ""}
                  onChange={(event) => {
                    const nextId = Number(event.target.value);
                    const found = books.find((item) => item.id === nextId) ?? null;
                    setBook(found);
                    setPages([]);
                    setPagesLoading(found !== null && found.status !== "ingesting");
                    selectPageForEdit(null);
                    setPreviewOpen(false);
                    setPreviewStatus("all");
                    setUploadMessage("");
                    setSaveMessage("");
                    setEditingBookMeta(false);
                    setDeleteBookConfirm("none");
                    setDeleteConflictDetail("");
                    setBookActionMessage("");
                    setBookActionError("");
                  }}
                >
                  {books.map((item) => (
                    <option key={item.id} value={item.id}>
                      #{item.id} · {item.title} ({item.total_pdf_pages} صفحه)
                    </option>
                  ))}
                </select>
              </label>
            )}

            {!book ? (
              <div className="admin-empty">
                <div>
                  <BookOpen size={22} />
                </div>
                <b>هنوز کتابی برای پردازش نیست</b>
                <span>بعد از آپلود، وضعیت هر صفحه اینجا نمایش داده می‌شود.</span>
              </div>
            ) : (
              <div className="progress-content">
                <div className="processing-book">
                  <div className="mini-book-icon">
                    <BookOpen size={20} />
                  </div>
                  <div>
                    <b>{book.title}</b>
                    <span>شناسهٔ کتاب: {book.id}</span>
                  </div>
                  <span className={`status-chip ${isPublished ? "ready" : book.status}`}>
                    {book.status === "ingesting" ? (
                      <>
                        <LoaderCircle className="spin" size={13} />
                        در حال پردازش
                      </>
                    ) : isPublished ? (
                      <>
                        <CheckCircle2 size={13} />
                        منتشرشده (تأیید QA)
                      </>
                    ) : book.catalog_status === "rejected" ? (
                      <>
                        <Ban size={13} />
                        ردشده در QA
                      </>
                    ) : book.status === "failed" ? (
                      <>
                        <XCircle size={13} />
                        ناموفق
                      </>
                    ) : (
                      <>
                        <Clock size={13} />
                        {catalogStatusLabel[book.catalog_status ?? ""] ?? "در انتظار تأیید QA"}
                      </>
                    )}
                  </span>
                </div>
                <div className="progress-label">
                  <span>صفحه‌های پردازش‌شده</span>
                  <b>
                    {processedPages} / {book.total_pdf_pages}
                  </b>
                </div>
                <div className="progress-track">
                  <span style={{ width: `${progress}%` }} />
                </div>
                <div className="status-counts">
                  <div>
                    <i className="done-dot" />
                    موفق <b>{book.pages.done ?? 0}</b>
                  </div>
                  <div>
                    <i className="review-dot" />
                    بازبینی <b>{book.pages.needs_review ?? 0}</b>
                  </div>
                  <div>
                    <i className="failed-dot" />
                    خطا <b>{book.pages.failed ?? 0}</b>
                  </div>
                </div>
                {uploadMessage && (
                  <div className="success-note">
                    <CheckCircle2 size={15} />
                    {uploadMessage}
                  </div>
                )}
                {book.status === "failed" && processedPages === 0 && (
                  <div className="inline-error" style={{ marginTop: 12 }}>
                    پردازش کتاب ناموفق بود و صفحه‌ای ثبت نشد.
                  </div>
                )}
                {book.status !== "ingesting" && processedPages > 0 && (
                  <button
                    className={cx(buttonClass("outline"), "preview-button")}
                    type="button"
                    onClick={() => {
                      setPreviewStatus("all");
                      setPreviewVersion((current) => current + 1);
                      setPreviewOpen(true);
                    }}
                  >
                    <ExternalLink size={16} />
                    بازکردن پیش‌نمایش مقایسه‌ای
                  </button>
                )}
                <div className="admin-book-actions-bar">
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    onClick={() => openBookMetaEditor(book)}
                  >
                    <Pencil size={14} /> ویرایش مشخصات
                  </button>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    disabled={bookActionBusy !== null || book.status === "ingesting"}
                    onClick={() => void handleReindexBook(book.id)}
                  >
                    {bookActionBusy === "reindex" ? (
                      <LoaderCircle className="spin" size={14} />
                    ) : (
                      <Database size={14} />
                    )}
                    ایندکس مجدد RAG
                  </button>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    disabled={bookActionBusy !== null || book.status === "ingesting"}
                    onClick={() => void handleReprocessBook(book.id)}
                  >
                    {bookActionBusy === "reprocess" ? (
                      <LoaderCircle className="spin" size={14} />
                    ) : (
                      <RefreshCw size={14} />
                    )}
                    پردازش مجدد PDF
                  </button>
                  <button
                    type="button"
                    className={cx(buttonClass("outline"), "danger")}
                    disabled={bookActionBusy !== null}
                    onClick={() => {
                      setDeleteBookConfirm((prev) => (prev === "none" ? "confirm" : "none"));
                      setDeleteConflictDetail("");
                    }}
                  >
                    <Trash2 size={14} /> حذف کتاب
                  </button>
                </div>

                {editingBookMeta && (
                  <form className="admin-book-meta-editor" onSubmit={handleSaveBookMeta}>
                    <label className="form-field">
                      <span>عنوان جدید کتاب</span>
                      <input
                        value={editBookTitle}
                        onChange={(e) => setEditBookTitle(e.target.value)}
                        required
                      />
                    </label>
                    <div className="form-row">
                      <label className="form-field">
                        <span>پایه</span>
                        <select
                          value={editBookGrade}
                          onChange={(e) => setEditBookGrade(Number(e.target.value))}
                        >
                          {Array.from({ length: 12 }, (_, idx) => idx + 1).map((n) => (
                            <option key={n} value={n}>
                              {n === 12 ? "دوازدهم" : `پایهٔ ${n}`}
                            </option>
                          ))}
                        </select>
                      </label>
                      {editBookGrade >= 10 && (
                        <label className="form-field">
                          <span>رشته</span>
                          <select
                            value={editBookMajor}
                            onChange={(e) => setEditBookMajor(e.target.value)}
                          >
                            {fieldOptions.map((field) => (
                              <option key={field.code} value={field.code}>
                                {field.branch_title} — {field.title}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}
                    </div>
                    <div className="report-head-actions">
                      <button
                        type="button"
                        className={buttonClass("outline")}
                        onClick={() => setEditingBookMeta(false)}
                      >
                        انصراف
                      </button>
                      <button
                        type="submit"
                        className={buttonClass("primary")}
                        disabled={bookActionBusy === "meta"}
                      >
                        {bookActionBusy === "meta" ? (
                          <LoaderCircle className="spin" size={14} />
                        ) : (
                          <Save size={14} />
                        )}
                        ذخیره مشخصات
                      </button>
                    </div>
                  </form>
                )}

                {deleteBookConfirm !== "none" && (
                  <div className="admin-delete-confirm-box">
                    <p>
                      {deleteBookConfirm === "force"
                        ? deleteConflictDetail
                        : `آیا از حذف کامل کتاب «${book.title}» و تمام صفحه‌های آن مطمئن هستید؟ این عمل غیرقابل بازگشت است.`}
                    </p>
                    <div className="report-head-actions">
                      <button
                        type="button"
                        className={buttonClass("outline")}
                        onClick={() => {
                          setDeleteBookConfirm("none");
                          setDeleteConflictDetail("");
                        }}
                      >
                        لغو
                      </button>
                      <button
                        type="button"
                        className="admin-logout-btn"
                        disabled={bookActionBusy === "delete"}
                        onClick={() => void handleDeleteBook(book.id, deleteBookConfirm === "force")}
                      >
                        {bookActionBusy === "delete" ? (
                          <LoaderCircle className="spin" size={14} />
                        ) : (
                          <Trash2 size={14} />
                        )}
                        {deleteBookConfirm === "force" ? "تأیید حذف کامل همراه با سوابق" : "تأیید حذف کتاب"}
                      </button>
                    </div>
                  </div>
                )}

                {bookActionMessage && (
                  <div className="success-note" style={{ marginTop: 10 }}>
                    <CheckCircle2 size={15} />
                    {bookActionMessage}
                  </div>
                )}
                {bookActionError && (
                  <div className="inline-error" style={{ marginTop: 10 }}>
                    {bookActionError}
                  </div>
                )}

                {/* Human QA Publishing Gate Controls */}
                <div
                  style={{
                    marginTop: 14,
                    padding: "12px",
                    borderRadius: 10,
                    border: "1px solid var(--border, #e2e8f0)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 10,
                  }}
                  aria-label="گیت تأیید انسانی انتشار کتاب"
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                    <strong style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.88rem" }}>
                      <ShieldCheck size={15} />
                      تصمیم QA انسانی و انتشار
                    </strong>
                    {book.qa_reviewed_by && (
                      <span style={{ fontSize: "0.78rem", opacity: 0.75 }}>
                        آخرین بررسی: {book.qa_reviewed_by}
                      </span>
                    )}
                  </div>

                  {!isPublished && book.status !== "ingesting" && (blockingCount > 0 || doneCount === 0) && (
                    <div style={{ fontSize: "0.8rem", opacity: 0.85 }}>
                      {doneCount === 0
                        ? "برای تأیید و انتشار حداقل یک صفحهٔ تأییدشده (done) لازم است."
                        : `پیش از انتشار باید ${formatFaNumber(blockingCount)} صفحهٔ باقی‌مانده (بازبینی: ${formatFaNumber(reviewCount)}، خطا: ${formatFaNumber(failedCount)}، در انتظار: ${formatFaNumber(pendingCount)}) بررسی و تأیید شوند.`}
                    </div>
                  )}

                  <label className="form-field" style={{ margin: 0 }}>
                    <span>یادداشت QA (ثبت در تاریخچه و گزارش ممیزی)</span>
                    <input
                      type="text"
                      value={qaNote}
                      onChange={(e) => setQaNote(e.target.value)}
                      placeholder="مثال: فرمول‌ها و جدول‌های فصل ۱ با چاپ رسمی تطبیق داده شد"
                    />
                  </label>

                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {!isPublished ? (
                      <>
                        <button
                          type="button"
                          className={buttonClass("primary")}
                          disabled={!canApprovePublish || bookActionBusy !== null}
                          onClick={() => void handleQaDecision(book.id, "approve")}
                        >
                          {bookActionBusy === "qa-approve" ? (
                            <LoaderCircle className="spin" size={14} />
                          ) : (
                            <CheckCircle2 size={14} />
                          )}
                          <span>تأیید و انتشار برای دانش‌آموزان</span>
                        </button>
                        <button
                          type="button"
                          className={cx(buttonClass("outline"), "danger")}
                          disabled={book.status === "ingesting" || bookActionBusy !== null}
                          onClick={() => void handleQaDecision(book.id, "reject")}
                        >
                          {bookActionBusy === "qa-reject" ? (
                            <LoaderCircle className="spin" size={14} />
                          ) : (
                            <Ban size={14} />
                          )}
                          <span>رد در QA</span>
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className={buttonClass("outline")}
                        disabled={bookActionBusy !== null}
                        onClick={() => void handleQaDecision(book.id, "unpull")}
                      >
                        {bookActionBusy === "qa-unpull" ? (
                          <LoaderCircle className="spin" size={14} />
                        ) : (
                          <RotateCcw size={14} />
                        )}
                        <span>لغو انتشار (بازگشت به صف QA)</span>
                      </button>
                    )}
                  </div>

                  {/* QA History */}
                  <div style={{ fontSize: "0.8rem", marginTop: 4 }}>
                    <div style={{ display: "inline-flex", alignItems: "center", gap: 5, fontWeight: 600, marginBottom: 4 }}>
                      <History size={13} />
                      <span>تاریخچهٔ تصمیمات QA</span>
                    </div>
                    {qaHistoryLoading ? (
                      <div style={{ opacity: 0.7 }}>در حال بارگذاری تاریخچه…</div>
                    ) : qaHistory.length === 0 ? (
                      <div style={{ opacity: 0.7 }}>هنوز تصمیم QA انسانی برای این کتاب ثبت نشده است.</div>
                    ) : (
                      <ul style={{ margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 3 }}>
                        {qaHistory.slice(0, 6).map((item) => (
                          <li key={item.id}>
                            <b>{qaDecisionLabel[item.decision] ?? item.decision}</b>
                            {item.pdf_page_index !== null && ` (صفحه ${formatFaNumber(item.pdf_page_index)})`}
                            {" · "}
                            <span>{item.reviewer_actor}</span>
                            {item.note ? ` — «${item.note}»` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </div>
            )}
            <div className="review-tip">
              <Sparkles size={15} />
              <span>صفحه‌های نیازمند بازبینی را پیش از ایندکس و استفادهٔ آموزشی اصلاح و تأیید کن.</span>
            </div>
          </section>

  );
}
