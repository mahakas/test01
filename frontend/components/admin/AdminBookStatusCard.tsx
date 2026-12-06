"use client";

import Link from "next/link";
import {
  BookOpen,
  CheckCircle2,
  Database,
  ExternalLink,
  Eye,
  FileText,
  LoaderCircle,
  Pencil,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { statusLabel } from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";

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
    bookActionBusy,
    bookActionMessage,
    setBookActionMessage,
    bookActionError,
    setBookActionError,
    deleteBookConfirm,
    setDeleteBookConfirm,
    deleteConflictDetail,
    setDeleteConflictDetail,
    refreshBooksAndSelect,
    selectPageForEdit,
    uploadMessage,
    setUploadMessage,
    setSaveMessage,
    fieldOptions,
  } = state;

  return (
          <section className="admin-card progress-card">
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
                  <span className={`status-chip ${book.status}`}>
                    {book.status === "ingesting" ? (
                      <>
                        <LoaderCircle className="spin" size={13} />
                        در حال پردازش
                      </>
                    ) : book.status === "ready" ? (
                      <>
                        <CheckCircle2 size={13} />
                        منتشرشده
                      </>
                    ) : (
                      <>
                        <XCircle size={13} />
                        ناموفق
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
                    className="outline-button preview-button"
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
                    className="outline-button"
                    onClick={() => openBookMetaEditor(book)}
                  >
                    <Pencil size={14} /> ویرایش مشخصات
                  </button>
                  <button
                    type="button"
                    className="outline-button"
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
                    className="outline-button"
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
                    className="outline-button danger"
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
                        className="outline-button"
                        onClick={() => setEditingBookMeta(false)}
                      >
                        انصراف
                      </button>
                      <button
                        type="submit"
                        className="primary-button"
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
                        className="outline-button"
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
              </div>
            )}
            <div className="review-tip">
              <Sparkles size={15} />
              <span>صفحه‌های نیازمند بازبینی را پیش از ایندکس و استفادهٔ آموزشی اصلاح و تأیید کن.</span>
            </div>
          </section>

  );
}
