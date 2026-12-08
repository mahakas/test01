"use client";

import { CheckCircle2, Database, FileUp, Globe, LoaderCircle, ShieldCheck, Sparkles, XCircle } from "lucide-react";
import { CLIENT_FORMAT_LABELS } from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";
import { buttonClass, cx, cardClass } from "@/components/ui";

export default function AdminBookUploadCard({ state }: { state: AdminBooksState }) {
  const {
    submit,
    title,
    setTitle,
    grade,
    setGrade,
    branchCode,
    setBranchCode,
    branchOptions,
    fieldOptions,
    subjectOptions,
    subjectCode,
    setSubjectCode,
    selectedFieldCodes,
    setSelectedFieldCodes,
    academicYearCode,
    setAcademicYearCode,
    editionLabel,
    setEditionLabel,
    printYear,
    setPrintYear,
    publisher,
    setPublisher,
    isGeneralBook,
    setIsGeneralBook,
    catalogJson,
    setCatalogJson,
    catalogSubmitting,
    handleImportCurriculumCatalog,
    importUrl,
    setImportUrl,
    urlImporting,
    handleImportFromUrl,
    file,
    setFile,
    selectedFileFormat,
    isPdfUpload,
    startPage,
    setStartPage,
    endPage,
    setEndPage,
    submitting,
    error,
    setError,
    uploadMessage,
  } = state;

  return (
          <section className={cardClass("admin")}>
              <div className="card-heading">
              <div>
                <h2>اطلاعات کتاب</h2>
                <p>فایل PDF، Office (DOCX / PPTX / XLSX)، بستهٔ ZIP، Markdown، JSON یا HTML را بارگذاری یا از URL امن وارد کن.</p>
              </div>
              <span className="step-badge">۱</span>
            </div>
            <form onSubmit={submit} className="admin-form">
              <label className="form-field">
                <span>عنوان کتاب</span>
                <input value={title} onChange={(event) => setTitle(event.target.value)} required />
              </label>
              <div className="form-row">
                <label className="form-field">
                  <span>پایه</span>
                  <select
                    value={grade}
                    onChange={(event) => {
                      setGrade(Number(event.target.value));
                      setSelectedFieldCodes([]);
                      setBranchCode("theoretical");
                    }}
                  >
                    {Array.from({ length: 12 }, (_, index) => index + 1).map((number) => (
                      <option key={number} value={number}>
                        {number === 12 ? "دوازدهم" : `پایهٔ ${number}`}
                      </option>
                    ))}
                  </select>
                </label>
                {grade >= 10 && selectedFieldCodes.length === 0 && (
                  <label className="form-field">
                    <span>شاخهٔ تحصیلی</span>
                    <select value={branchCode} onChange={(event) => setBranchCode(event.target.value)}>
                      <option value="">انتخاب شاخه</option>
                      {branchOptions.map((item) => (
                        <option key={item.code} value={item.code}>{item.title}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              {grade >= 10 && (
                <div className="form-row">
                  <label className="form-field" style={{ flex: 1 }}>
                    <span>رشته‌ها / حوزه‌های کاربرد کتاب (برای کتاب مشترک چند مورد انتخاب کن)</span>
                    <select
                      multiple
                      value={selectedFieldCodes}
                      onChange={(event) =>
                        setSelectedFieldCodes(Array.from(event.target.selectedOptions, (option) => option.value))
                      }
                      style={{ minHeight: 104 }}
                    >
                      {fieldOptions.map((item) => (
                        <option key={item.code} value={item.code}>
                          {item.branch_title} — {item.title}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}
              <div className="form-row">
                <label className="form-field">
                  <span>درس (برای اتصال به هدف‌های یادگیری)</span>
                  <select value={subjectCode} onChange={(event) => setSubjectCode(event.target.value)}>
                    <option value="">بدون تعیین درس</option>
                    {subjectOptions.map((item) => (
                      <option key={item.code} value={item.code}>{item.title}</option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="form-row">
                <label className="form-field">
                  <span>کد سال تحصیلی (مثلاً 1405-1406)</span>
                  <input value={academicYearCode} onChange={(event) => setAcademicYearCode(event.target.value)} placeholder="1405-1406" />
                </label>
                <label className="form-field">
                  <span>ویرایش / نوبت چاپ</span>
                  <input value={editionLabel} onChange={(event) => setEditionLabel(event.target.value)} placeholder="چاپ اول" />
                </label>
                <label className="form-field">
                  <span>سال چاپ</span>
                  <input type="number" value={printYear} onChange={(event) => setPrintYear(event.target.value)} placeholder="1405" />
                </label>
              </div>
              <div className="form-row">
                <label className="form-field">
                  <span>ناشر</span>
                  <input value={publisher} onChange={(event) => setPublisher(event.target.value)} />
                </label>
              </div>
              {grade >= 10 && (
                <label className="plan-active-toggle">
                  <input type="checkbox" checked={isGeneralBook} onChange={(event) => setIsGeneralBook(event.target.checked)} />
                  <span>این کتاب علاوه بر رشته‌های انتخاب‌شده، منبع مشترک عمومی هم هست</span>
                </label>
              )}
              {isPdfUpload ? (
                <div className="form-row">
                  <label className="form-field">
                    <span>از صفحهٔ PDF</span>
                    <input
                      type="number"
                      min={1}
                      value={startPage}
                      onChange={(event) => setStartPage(Number(event.target.value))}
                    />
                  </label>
                  <label className="form-field">
                    <span>تا صفحهٔ PDF</span>
                    <input
                      type="number"
                      min={1}
                      value={endPage}
                      onChange={(event) => setEndPage(Number(event.target.value))}
                    />
                  </label>
                </div>
              ) : (
                <div className="review-tip" style={{ marginTop: 0 }}>
                  <Sparkles size={15} />
                  <span>
                    فایل{" "}
                    <b>{CLIENT_FORMAT_LABELS[selectedFileFormat] ?? selectedFileFormat}</b>{" "}
                    به‌صورت خودکار (با بررسی امنیتی آرشیو/XML و استخراج فرمول‌ها، جدول‌ها و نمودارها) به صفحه‌های ساخت‌یافته تبدیل و در صف تأیید QA انسانی قرار می‌گیرد.
                  </span>
                </div>
              )}
              <label className={`pdf-dropzone ${file ? "has-file" : ""}`}>
                <input
                  type="file"
                  accept=".pdf,.md,.markdown,.json,.html,.htm,.docx,.pptx,.xlsx,.zip,application/pdf,text/markdown,application/json,text/html,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/zip"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
                <span className="drop-icon">{file ? <CheckCircle2 size={21} /> : <FileUp size={21} />}</span>
                <b>{file ? file.name : "فایل کتاب (PDF، Word، PowerPoint، Excel، ZIP، MD، JSON یا HTML) را انتخاب کن"}</b>
                <small>
                  {file
                    ? `${CLIENT_FORMAT_LABELS[selectedFileFormat]} · ${
                        file.size >= 1024 * 1024
                          ? `${(file.size / (1024 * 1024)).toFixed(1)} مگابایت`
                          : `${Math.max(1, Math.round(file.size / 1024))} کیلوبایت`
                      }`
                    : "حداکثر ۵۰ مگابایت · PDF، DOCX، PPTX، XLSX، ZIP، Markdown، JSON یا HTML"}
                </small>
              </label>
              {error && (
                <div className="inline-error">
                  {error}
                  <button type="button" onClick={() => setError("")}>
                    <XCircle size={15} />
                  </button>
                </div>
              )}
              {uploadMessage && (
                <div className="review-tip" role="status">
                  <CheckCircle2 size={15} />
                  <span>{uploadMessage}</span>
                </div>
              )}
              <button className={cx(buttonClass("primary"), "admin-submit")} type="submit" disabled={submitting}>
                {submitting ? <LoaderCircle className="spin" size={17} /> : <Sparkles size={17} />}
                آپلود و شروع پردازش
              </button>
            </form>
            <details className={cardClass("admin")} style={{ marginTop: 16 }}>
              <summary style={{ cursor: "pointer", fontWeight: 700, padding: 8, display: "flex", alignItems: "center", gap: 8 }}>
                <Globe size={15} />
                <span>دریافت کتاب از نشانی اینترنتی (URL امن با محافظ SSRF)</span>
              </summary>
              <p className="muted-text" style={{ marginTop: 8 }}>
                <ShieldCheck size={14} style={{ display: "inline", verticalAlign: "middle", marginLeft: 4 }} />
                فقط نشانی‌های عمومی HTTP/HTTPS روی پورت‌های استاندارد مجاز هستند؛ IPهای خصوصی، داخلی، metadata و ریدایرکت‌های ناامن مسدود می‌شوند. محتوا با عنوان، پایه و رشتهٔ انتخاب‌شده در فرم بالا در صف تأیید QA انسانی ثبت می‌شود.
              </p>
              <div className="form-row" style={{ alignItems: "flex-end", gap: 8 }}>
                <label className="form-field" style={{ flex: 1 }}>
                  <span>نشانی فایل یا صفحهٔ وب (HTML، MD، JSON، DOCX، PPTX، XLSX یا ZIP)</span>
                  <input
                    type="url"
                    dir="ltr"
                    value={importUrl}
                    onChange={(event) => setImportUrl(event.target.value)}
                    placeholder="https://example.edu/textbook/chapter1.html"
                  />
                </label>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  disabled={urlImporting || !importUrl.trim()}
                  onClick={() => void handleImportFromUrl()}
                >
                  {urlImporting ? <LoaderCircle className="spin" size={15} /> : <Globe size={15} />}
                  دریافت و ثبت در صف QA
                </button>
              </div>
            </details>
            <details className={cardClass("admin")} style={{ marginTop: 16 }}>
              <summary style={{ cursor: "pointer", fontWeight: 700, padding: 8 }}>
                ورود / به‌روزرسانی کاتالوگ رسمی برنامهٔ درسی
              </summary>
              <p className="muted-text">
                داده‌های سال تحصیلی، رشته‌ها، درس‌ها، فصل‌ها و هدف‌های یادگیری را به‌صورت JSON وارد کن.
                کد هر شاخه باید یکی از مقادیر نظری، فنی‌وحرفه‌ای یا کاردانشِ ثبت‌شده در سامانه باشد.
              </p>
              <textarea
                className="admin-textarea"
                rows={10}
                value={catalogJson}
                onChange={(event) => setCatalogJson(event.target.value)}
                spellCheck={false}
                aria-label="کاتالوگ برنامه درسی به فرمت JSON"
              />
              <button
                type="button"
                className={buttonClass("outline")}
                disabled={catalogSubmitting}
                onClick={() => void handleImportCurriculumCatalog()}
                style={{ marginTop: 10 }}
              >
                {catalogSubmitting ? <LoaderCircle className="spin" size={15} /> : <Database size={15} />}
                واردکردن کاتالوگ
              </button>
            </details>
          </section>

  );
}
