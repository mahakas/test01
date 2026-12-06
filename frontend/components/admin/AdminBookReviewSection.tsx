"use client";

import {
  CheckCircle2,
  FileText,
  GitCompareArrows,
  LoaderCircle,
  RefreshCw,
  Save,
  XCircle,
} from "lucide-react";
import DiffViewer from "@/components/DiffViewer";
import { statusLabel } from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";

export default function AdminBookReviewSection({
  state,
  codeFontSize,
}: {
  state: AdminBooksState;
  codeFontSize?: number;
}) {
  const {
    book,
    pages,
    pagesLoading,
    selectedIdx,
    selectedPage,
    selectPageForEdit,
    refreshBookPages,
    pageImageSrc,
    imageError,
    setImageError,
    editPrintedPage,
    setEditPrintedPage,
    editChapterNumber,
    setEditChapterNumber,
    editChapterTitle,
    setEditChapterTitle,
    editMarkdown,
    setEditMarkdown,
    savingPage,
    saveMessage,
    setSaveMessage,
    saveError,
    setSaveError,
    handleSavePage,
    showReviewDiff,
    setShowReviewDiff,
    diffBaseline,
    setDiffBaseline,
    diffMarkersEnabled,
    hasOriginalSnapshot,
    effectiveDiffBaseline,
    diffBeforeMarkdown,
    liveMarkdownDiff,
    previewOpen,
    setPreviewOpen,
    previewStatus,
    setPreviewStatus,
    previewVersion,
    previewHtml,
    processedPages,
  } = state;

  return (
    <>
        {book && book.status !== "ingesting" && (
          <section className="admin-card review-panel">
            <div className="card-heading">
              <div>
                <h2>بازبینی و ویرایش دستی صفحه‌ها</h2>
                <p>تصویر صفحهٔ واقعی PDF یا محتوای منبع ساختاریافته را با متن و مشخصات فصل مقایسه کن و پس از اصلاح، صفحه را تأیید کن.</p>
              </div>
              <span className="step-badge">۳</span>
            </div>

            {pagesLoading ? (
              <div className="review-loading">
                <LoaderCircle className="spin" size={18} />
                <span>در حال دریافت صفحه‌های کتاب...</span>
              </div>
            ) : pages.length === 0 ? (
              <div className="review-empty">صفحه‌ای برای این کتاب ثبت نشده است.</div>
            ) : (
              <>
                <div className="page-tabs" role="tablist" aria-label="صفحه‌های کتاب">
                  {pages.map((item) => (
                    <button
                      key={item.pdf_page_index}
                      type="button"
                      className={`page-tab ${item.status} ${selectedIdx === item.pdf_page_index ? "active" : ""}`}
                      onClick={() => {
                        selectPageForEdit(item);
                        setSaveMessage("");
                      }}
                    >
                      <i />
                      <span>{item.image_url ? "PDF" : "صفحه"} {item.pdf_page_index}</span>
                      {item.printed_page_number !== null && <small>(چاپی {item.printed_page_number})</small>}
                    </button>
                  ))}
                </div>

                {selectedPage && (
                  <div className="review-grid">
                    <div className="review-image-box">
                      <div className="review-image-head">
                        <span>
                          {selectedPage.image_url
                            ? `تصویر رندرشده (صفحهٔ PDF ${selectedPage.pdf_page_index})`
                            : `منبع متنی/ساختاریافته (بخش ${selectedPage.pdf_page_index})`}
                        </span>
                        <span className={`badge-pill ${selectedPage.status}`}>
                          {statusLabel[selectedPage.status] ?? selectedPage.status}
                          {selectedPage.edited_by_human ? " · ویرایش انسانی" : ""}
                        </span>
                      </div>
                      <div className="review-image-frame">
                        {!selectedPage.image_url ? (
                          <div className="review-image-missing">
                            <FileText size={20} />
                            <span>منبع بدون تصویر PDF ({selectedPage.extraction_model ?? "structured"})</span>
                          </div>
                        ) : imageError ? (
                          <div className="review-image-missing">
                            <FileText size={20} />
                            <span>تصویر صفحه در دسترس نیست</span>
                          </div>
                        ) : pageImageSrc ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={pageImageSrc}
                            alt={`صفحه PDF ${selectedPage.pdf_page_index}`}
                            onError={() => setImageError(true)}
                          />
                        ) : (
                          <div className="review-image-missing">
                            <LoaderCircle className="spin" size={18} />
                            <span>در حال بارگذاری تصویر...</span>
                          </div>
                        )}
                      </div>
                    </div>

                    <form className="review-form" onSubmit={handleSavePage}>
                      {selectedPage.warnings.length > 0 && (
                        <div className="review-alerts">
                          <b>هشدارهای پردازش خودکار:</b>
                          <ul>
                            {selectedPage.warnings.map((warning, idx) => (
                              <li key={idx}>{warning}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {selectedPage.error_message && (
                        <div className="inline-error">{selectedPage.error_message}</div>
                      )}

                      <div className="form-row">
                        <label className="form-field">
                          <span className="field-label-with-diff">
                            شمارهٔ صفحهٔ چاپی
                            {diffMarkersEnabled &&
                              editPrintedPage !==
                                (selectedPage.printed_page_number !== null
                                  ? String(selectedPage.printed_page_number)
                                  : "") && <span className="diff-field-badge">~ تغییریافته</span>}
                          </span>
                          <input
                            type="number"
                            min={0}
                            placeholder="خالی = بدون شماره"
                            value={editPrintedPage}
                            onChange={(event) => setEditPrintedPage(event.target.value)}
                          />
                        </label>
                        <label className="form-field">
                          <span className="field-label-with-diff">
                            شمارهٔ فصل
                            {diffMarkersEnabled &&
                              editChapterNumber !==
                                (selectedPage.chapter_number !== null
                                  ? String(selectedPage.chapter_number)
                                  : "") && <span className="diff-field-badge">~ تغییریافته</span>}
                          </span>
                          <input
                            type="number"
                            min={0}
                            placeholder="مثلاً 1"
                            value={editChapterNumber}
                            onChange={(event) => setEditChapterNumber(event.target.value)}
                          />
                        </label>
                      </div>

                      <label className="form-field">
                        <span className="field-label-with-diff">
                          عنوان فصل
                          {diffMarkersEnabled &&
                            editChapterTitle !== (selectedPage.chapter_title ?? "") && (
                              <span className="diff-field-badge">~ تغییریافته</span>
                            )}
                        </span>
                        <input
                          placeholder="مثلاً حرکت بر خط راست"
                          value={editChapterTitle}
                          onChange={(event) => setEditChapterTitle(event.target.value)}
                        />
                      </label>

                      <div className="review-diff-toolbar">
                        <div className="review-diff-status">
                          <GitCompareArrows size={15} />
                          <span>نمای تغییرات متن (Diff Markers)</span>
                          {liveMarkdownDiff.hasChanges ? (
                            <span className="diff-pill-group">
                              <span className="diff-pill added">+{liveMarkdownDiff.addedCount}</span>
                              <span className="diff-pill removed">-{liveMarkdownDiff.removedCount}</span>
                            </span>
                          ) : (
                            <span className="diff-pill neutral">بدون تغییر</span>
                          )}
                        </div>
                        <div className="review-diff-actions">
                          {hasOriginalSnapshot && (
                            <div className="segmented-control" role="group" aria-label="مبنای مقایسه Diff">
                              <button
                                type="button"
                                className={effectiveDiffBaseline === "saved" ? "active" : ""}
                                onClick={() => setDiffBaseline("saved")}
                              >
                                نسخه فعلی
                              </button>
                              <button
                                type="button"
                                className={effectiveDiffBaseline === "original" ? "active" : ""}
                                onClick={() => setDiffBaseline("original")}
                              >
                                استخراج اولیه
                              </button>
                            </div>
                          )}
                          <button
                            type="button"
                            className="outline-button"
                            onClick={() => setShowReviewDiff((prev) => !prev)}
                          >
                            {showReviewDiff ? "بستن Diff" : "نمایش Diff"}
                          </button>
                        </div>
                      </div>

                      <label className="form-field">
                        <span>متن مارک‌داون و LaTeX صفحه</span>
                        <textarea
                          className="review-markdown"
                          rows={12}
                          value={editMarkdown}
                          onChange={(event) => setEditMarkdown(event.target.value)}
                        />
                      </label>

                      {showReviewDiff && (
                        <DiffViewer
                          beforeText={diffBeforeMarkdown}
                          afterText={editMarkdown}
                          diffMarkersEnabled={diffMarkersEnabled}
                          codeFontSize={codeFontSize}
                          title={
                            effectiveDiffBaseline === "original"
                              ? "مقایسه با نسخه استخراج اولیه"
                              : "تغییرات پیش‌نویس نسبت به نسخه ذخیره‌شده"
                          }
                        />
                      )}

                      {selectedPage.visual_elements.length > 0 && (
                        <div className="review-visuals">
                          <span>اجزای تصویری استخراج‌شده:</span>
                          {selectedPage.visual_elements.map((el, idx) => (
                            <div key={idx} className="review-visual-item">
                              <b>{el.label ?? "شکل"}</b> ({el.type ?? "تصویر"}) — {el.scientific_description}
                            </div>
                          ))}
                        </div>
                      )}

                      {saveError && (
                        <div className="inline-error">
                          {saveError}
                          <button type="button" onClick={() => setSaveError("")}>
                            <XCircle size={15} />
                          </button>
                        </div>
                      )}
                      {saveMessage && (
                        <div className="success-note">
                          <CheckCircle2 size={15} />
                          {saveMessage}
                        </div>
                      )}

                      <button className="primary-button admin-submit" type="submit" disabled={savingPage}>
                        {savingPage ? <LoaderCircle className="spin" size={17} /> : <Save size={17} />}
                        ذخیره و تأیید نهایی صفحه
                      </button>
                    </form>
                  </div>
                )}
              </>
            )}
          </section>
        )}

        {previewOpen && book && (
          <section className="preview-panel">
            <div className="preview-head">
              <div>
                <b>پیش‌نمایش کتاب</b>
                <span>تصویر اصلی در کنار متن استخراج‌شده و خروجی KaTeX</span>
              </div>
              <div className="preview-controls">
                {(["all", "needs_review", "done", "failed"] as const).map((statusKey) => {
                  const count =
                    statusKey === "all" ? processedPages : (book.pages[statusKey] ?? 0);
                  if (statusKey !== "all" && count === 0) return null;
                  return (
                    <button
                      key={statusKey}
                      type="button"
                      className={`preview-filter ${previewStatus === statusKey ? "active" : ""}`}
                      onClick={() => setPreviewStatus(statusKey)}
                    >
                      {statusKey === "all" ? "همه" : statusLabel[statusKey]} ({count})
                    </button>
                  );
                })}
                <button
                  className="icon-button"
                  type="button"
                  onClick={() => setPreviewOpen(false)}
                  aria-label="بستن پیش‌نمایش"
                >
                  <XCircle size={18} />
                </button>
              </div>
            </div>
            <iframe
              key={`${book.id}-${previewStatus}-${previewVersion}`}
              title="پیش‌نمایش صفحات کتاب"
              srcDoc={previewHtml || "<html><body dir='rtl' style='font-family:sans-serif;padding:24px;color:#667'>در حال بارگذاری پیش‌نمایش...</body></html>"}
            />
          </section>
        )}

    </>
  );
}
