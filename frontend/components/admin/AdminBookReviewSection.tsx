"use client";

import {
  BarChart3,
  CheckCircle2,
  FileText,
  GitCompareArrows,
  LoaderCircle,
  RefreshCw,
  Save,
  Sigma,
  Table2,
  XCircle,
} from "lucide-react";
import DiffViewer from "@/components/DiffViewer";
import { statusLabel, type NormalizedBbox } from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";
import { buttonClass, cx, cardClass, tableClass } from "@/components/ui";

function formatBbox(bbox: NormalizedBbox | null | undefined): string {
  if (!bbox) return "بدون مختصات PDF";
  const pct = (val: number) => `${Math.round(val * 100)}%`;
  return `x:${pct(bbox.x)} y:${pct(bbox.y)} w:${pct(bbox.w)} h:${pct(bbox.h)}`;
}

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
    handleFlagPage,
    pageFlagReason,
    setPageFlagReason,
    pageFlagUnpublish,
    setPageFlagUnpublish,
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
    pageArtifacts,
    artifactsLoading,
    artifactsExtracting,
    artifactsError,
    artifactsMessage,
    loadBookArtifacts,
    handleExtractBookArtifacts,
  } = state;

  const activePageArtifacts =
    book &&
    selectedPage &&
    pageArtifacts &&
    pageArtifacts.book_id === book.id &&
    (pageArtifacts.page_index === null || pageArtifacts.page_index === selectedPage.pdf_page_index)
      ? {
          formulas: pageArtifacts.formulas.filter((f) => f.pdf_page_index === selectedPage.pdf_page_index),
          tables: pageArtifacts.tables.filter((t) => t.pdf_page_index === selectedPage.pdf_page_index),
          charts: pageArtifacts.charts.filter((c) => c.pdf_page_index === selectedPage.pdf_page_index),
        }
      : null;

  const overlayBoxes: { key: string; label: string; color: string; bbox: NormalizedBbox }[] =
    activePageArtifacts
      ? [
          ...activePageArtifacts.formulas
            .filter((f) => f.bbox)
            .map((f) => ({ key: `f-${f.id}`, label: `F${f.sequence_index}`, color: "#7c3aed", bbox: f.bbox! })),
          ...activePageArtifacts.tables
            .filter((t) => t.bbox)
            .map((t) => ({ key: `t-${t.id}`, label: `T${t.sequence_index}`, color: "#0284c7", bbox: t.bbox! })),
          ...activePageArtifacts.charts
            .filter((c) => c.bbox)
            .map((c) => ({ key: `c-${c.id}`, label: `C${c.sequence_index}`, color: "var(--amber)", bbox: c.bbox! })),
        ]
      : [];

  return (
    <>
        {book && book.status !== "ingesting" && (
          <section className={cardClass("admin", "review-panel")}>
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
                          <div style={{ position: "relative", display: "inline-block", width: "100%" }}>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={pageImageSrc}
                              alt={`صفحه PDF ${selectedPage.pdf_page_index}`}
                              onError={() => setImageError(true)}
                            />
                            {overlayBoxes.map((box) => (
                              <span
                                key={box.key}
                                title={`${box.label}: ${formatBbox(box.bbox)}`}
                                style={{
                                  position: "absolute",
                                  left: `${box.bbox.x * 100}%`,
                                  top: `${box.bbox.y * 100}%`,
                                  width: `${box.bbox.w * 100}%`,
                                  height: `${box.bbox.h * 100}%`,
                                  border: `2px solid ${box.color}`,
                                  backgroundColor: `${box.color}1a`,
                                  pointerEvents: "none",
                                  boxSizing: "border-box",
                                }}
                              >
                                <small
                                  style={{
                                    position: "absolute",
                                    top: -16,
                                    left: 0,
                                    fontSize: 10,
                                    background: box.color,
                                    color: "#fff",
                                    padding: "0 4px",
                                    borderRadius: 3,
                                  }}
                                >
                                  {box.label}
                                </small>
                              </span>
                            ))}
                          </div>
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
                            className={buttonClass("outline")}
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

                      <button className={cx(buttonClass("primary"), "admin-submit")} type="submit" disabled={savingPage}>
                        {savingPage ? <LoaderCircle className="spin" size={17} /> : <Save size={17} />}
                        ذخیره و تأیید نهایی صفحه
                      </button>

                      {selectedPage.status === "done" && (
                        <div
                          style={{
                            marginTop: 12,
                            padding: 10,
                            borderRadius: 8,
                            border: "1px dashed var(--border, #cbd5e1)",
                            display: "flex",
                            flexDirection: "column",
                            gap: 8,
                          }}
                        >
                          <label className="form-field" style={{ margin: 0 }}>
                            <span>دلیل بازگشت به بازبینی QA (اختیاری)</span>
                            <input
                              type="text"
                              value={pageFlagReason}
                              onChange={(e) => setPageFlagReason(e.target.value)}
                              placeholder="مثال: اشکال در فرمول یا جدول صفحه"
                            />
                          </label>
                          {book.status === "ready" && (
                            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.82rem", cursor: "pointer" }}>
                              <input
                                type="checkbox"
                                checked={pageFlagUnpublish}
                                onChange={(e) => setPageFlagUnpublish(e.target.checked)}
                              />
                              <span>توقف خودکار انتشار کتاب تا تأیید دوبارهٔ این صفحه</span>
                            </label>
                          )}
                          <button
                            type="button"
                            className={cx(buttonClass("outline"), "danger")}
                            disabled={savingPage}
                            onClick={() => void handleFlagPage(book.id, selectedPage.pdf_page_index)}
                          >
                            پرچم‌گذاری برای بازبینی مجدد
                          </button>
                        </div>
                      )}
                    </form>
                  </div>
                )}

                {selectedPage && (
                  <div
                    className={cardClass("admin")}
                    style={{ marginTop: 16, padding: 14, border: "1px solid var(--border, #e2e8f0)" }}
                    aria-label="ساختارهای استخراج‌شدهٔ صفحه"
                  >
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 8,
                        marginBottom: 10,
                      }}
                    >
                      <div>
                        <b>ساختارهای استخراج‌شدهٔ صفحهٔ {selectedPage.pdf_page_index} (فرمول، جدول، نمودار + BBox)</b>
                        <p className="muted-text" style={{ margin: "2px 0 0", fontSize: "0.82rem" }}>
                          استخراج قطعی از متن LaTeX/Markdown و متادیتای تصویری به همراه تطبیق مختصات نرمال‌شده روی PDF ایزوله.
                        </p>
                      </div>
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          disabled={artifactsLoading}
                          onClick={() => void loadBookArtifacts(book.id, selectedPage.pdf_page_index)}
                        >
                          {artifactsLoading ? <LoaderCircle className="spin" size={14} /> : <RefreshCw size={14} />}
                          بارگذاری ساختارهای صفحه
                        </button>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          disabled={artifactsExtracting}
                          onClick={() => void handleExtractBookArtifacts(book.id, selectedPage.pdf_page_index)}
                        >
                          {artifactsExtracting ? <LoaderCircle className="spin" size={14} /> : <Sigma size={14} />}
                          استخراج مجدد (+BBox PDF)
                        </button>
                      </div>
                    </div>

                    {artifactsError && <div className="inline-error">{artifactsError}</div>}
                    {artifactsMessage && (
                      <div className="review-tip" role="status" style={{ marginBottom: 10 }}>
                        <CheckCircle2 size={14} />
                        <span>{artifactsMessage}</span>
                      </div>
                    )}

                    {activePageArtifacts ? (
                      <div style={{ display: "grid", gap: 12 }}>
                        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: "0.84rem" }}>
                          <span className="badge-pill">
                            <Sigma size={12} style={{ display: "inline", marginLeft: 4 }} />
                            فرمول‌ها: {activePageArtifacts.formulas.length}
                          </span>
                          <span className="badge-pill">
                            <Table2 size={12} style={{ display: "inline", marginLeft: 4 }} />
                            جدول‌ها: {activePageArtifacts.tables.length}
                          </span>
                          <span className="badge-pill">
                            <BarChart3 size={12} style={{ display: "inline", marginLeft: 4 }} />
                            نمودار/شکل‌ها: {activePageArtifacts.charts.length}
                          </span>
                        </div>

                        {activePageArtifacts.formulas.length > 0 && (
                          <div>
                            <strong style={{ fontSize: "0.85rem" }}>فرمول‌های ریاضی/علمی</strong>
                            <ul style={{ margin: "6px 0 0", paddingInlineStart: 18, display: "grid", gap: 6 }}>
                              {activePageArtifacts.formulas.map((item) => (
                                <li key={item.id} style={{ fontSize: "0.83rem" }}>
                                  <code dir="ltr" style={{ padding: "2px 6px", borderRadius: 4, background: "var(--surface-2, #f1f5f9)" }}>
                                    {item.latex}
                                  </code>{" "}
                                  <small className="muted-text">
                                    ({item.is_display ? "نمایشی" : "خطی"}
                                    {item.variables.length > 0 ? ` · متغیرها: ${item.variables.join(", ")}` : ""}
                                    {" · "}
                                    <span dir="ltr">{formatBbox(item.bbox)}</span>)
                                  </small>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {activePageArtifacts.tables.length > 0 && (
                          <div style={{ display: "grid", gap: 8 }}>
                            <strong style={{ fontSize: "0.85rem" }}>جدول‌های ساخت‌یافته</strong>
                            {activePageArtifacts.tables.map((tbl) => (
                              <div key={tbl.id} style={{ overflowX: "auto" }}>
                                <div className="muted-text" style={{ fontSize: "0.8rem", marginBottom: 4 }}>
                                  {tbl.caption || `جدول ${tbl.sequence_index}`} ({tbl.row_count}×{tbl.col_count}) ·{" "}
                                  <span dir="ltr">{formatBbox(tbl.bbox)}</span>
                                </div>
                                <table className={tableClass("admin")} style={{ fontSize: "0.8rem" }}>
                                  <thead>
                                    <tr>
                                      {tbl.headers.map((h, i) => (
                                        <th key={i}>{h}</th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {tbl.rows.map((r, ri) => (
                                      <tr key={ri}>
                                        {r.map((cell, ci) => (
                                          <td key={ci}>{cell}</td>
                                        ))}
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            ))}
                          </div>
                        )}

                        {activePageArtifacts.charts.length > 0 && (
                          <div>
                            <strong style={{ fontSize: "0.85rem" }}>نمودارها و شکل‌ها</strong>
                            <ul style={{ margin: "6px 0 0", paddingInlineStart: 18, display: "grid", gap: 6 }}>
                              {activePageArtifacts.charts.map((ch) => (
                                <li key={ch.id} style={{ fontSize: "0.83rem" }}>
                                  <b>{ch.title || `شکل ${ch.sequence_index}`}</b> [{ch.chart_type}]
                                  {ch.x_axis_label ? ` · محور افقی: ${ch.x_axis_label}` : ""}
                                  {ch.y_axis_label ? ` · محور عمودی: ${ch.y_axis_label}` : ""}
                                  {ch.description_fa ? ` — ${ch.description_fa}` : ""}{" "}
                                  <small className="muted-text" dir="ltr">
                                    ({formatBbox(ch.bbox)})
                                  </small>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {activePageArtifacts.formulas.length === 0 &&
                          activePageArtifacts.tables.length === 0 &&
                          activePageArtifacts.charts.length === 0 && (
                            <p className="muted-text" style={{ fontSize: "0.82rem", margin: 0 }}>
                              هیچ فرمول، جدول یا نمودار ثبت‌شده‌ای برای این صفحه وجود ندارد.
                            </p>
                          )}
                      </div>
                    ) : (
                      <p className="muted-text" style={{ fontSize: "0.82rem", margin: 0 }}>
                        برای مشاهدهٔ فرمول‌ها، جدول‌ها و مختصات PDF این صفحه، روی «بارگذاری ساختارهای صفحه» یا «استخراج مجدد» کلیک کن.
                      </p>
                    )}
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
