"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { BookOpen, CircleAlert, LoaderCircle, Sparkles } from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import BookGradePicker, { type CurriculumSelection } from "@/components/BookGradePicker";
import ChapterPicker from "@/components/ChapterPicker";
import LivingBookReader from "@/components/LivingBookReader";
import { phase6ErrorMessage, type LivingBookPayload } from "@/lib/phase6";
import { toPersianDigits } from "@/lib/phase5";

/**
 * «کتاب زندهٔ فصل» — pick a chapter, then read it in three tabs.
 *
 * The chapter payload is fetched once per selection and cached in state: switching
 * between «خلاصه»، «فلش‌کارت» and «آزمون» is pure client state and never triggers
 * another generation. «انتخاب فصل» goes back to the form with the previous
 * selection intact, so re-opening the same chapter is instant.
 */
export default function LivingBookWorkspace() {
  const { authFetch } = useAppContext();

  const [bookId, setBookId] = useState<number | null>(null);
  const [chapterNumber, setChapterNumber] = useState<number | null>(null);
  const [curriculum, setCurriculum] = useState<CurriculumSelection>({
    grade: 1,
    branchCode: "",
    fieldCode: "",
    bookId: null,
  });

  const [data, setData] = useState<LivingBookPayload | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showForm, setShowForm] = useState(true);

  // Guards against a double submission (double click / Enter) while a chapter loads.
  const inFlight = useRef(false);

  const handleBookChange = useCallback((next: number | null) => {
    setBookId(next);
    // A chapter belongs to one book: changing the book invalidates it.
    setChapterNumber(null);
    setData(null);
  }, []);

  const handleCurriculumChange = useCallback((next: CurriculumSelection) => {
    setCurriculum((current) => {
      // Grade/branch changes can swap the book list under the user; drop the chapter
      // so a stale number can never be opened against the wrong context.
      if (current.grade !== next.grade || current.branchCode !== next.branchCode || current.fieldCode !== next.fieldCode) {
        setChapterNumber(null);
      }
      return next;
    });
  }, []);

  const canOpen = Boolean(bookId) && Boolean(chapterNumber) && !busy;

  const openChapter = useCallback(async () => {
    if (!bookId || !chapterNumber) return;
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setMessage(null);
    try {
      const res = await authFetch(`/api/v1/living-book/${bookId}/chapters/${chapterNumber}`);
      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        setData(null);
        setMessage(phase6ErrorMessage(payload, "کتاب زنده ساخته نشد."));
        setShowForm(true);
        return;
      }
      setData(payload as LivingBookPayload);
      setShowForm(false);
    } catch {
      setData(null);
      setMessage("اتصال برقرار نشد؛ دوباره تلاش کن.");
      setShowForm(true);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }, [authFetch, bookId, chapterNumber]);

  const contextLabel = useMemo(() => {
    if (!curriculum.grade) return "";
    return `پایهٔ ${toPersianDigits(curriculum.grade)}`;
  }, [curriculum.grade]);

  return (
    <div className="living-book" dir="rtl" lang="fa">
      {!data || showForm ? (
        <>
          <section className="lb-panel lb-selector" aria-label="انتخاب فصل">
            <div className="lb-selector-head">
              <span className="lb-selector-icon">
                <Sparkles size={18} />
              </span>
              <div>
                <h2>فصل را انتخاب کن</h2>
                <p>
                  {contextLabel ? `${contextLabel} · ` : ""}
                  اول کتاب، بعد فصل؛ فقط فصل‌هایی که واقعاً پردازش شده‌اند فهرست می‌شوند.
                </p>
              </div>
            </div>

            <div className="lb-form-grid" data-level={curriculum.grade >= 10 ? "upper" : "lower"}>
              <BookGradePicker
                value={bookId}
                onChange={handleBookChange}
                onSelectionChange={handleCurriculumChange}
              />
              <ChapterPicker bookId={bookId} value={chapterNumber} onChange={setChapterNumber} />
            </div>

            <div className="lb-selector-foot">
              <p className="lb-hint">
                <BookOpen size={14} />
                ساخت هر فصل یک‌بار انجام و بعد از آن از حافظهٔ مشترک خوانده می‌شود.
              </p>
              <button type="button" className="lb-cta" onClick={() => void openChapter()} disabled={!canOpen}>
                {busy ? <LoaderCircle size={16} className="spin" /> : <BookOpen size={16} />}
                <span>{busy ? "در حال آماده‌سازی…" : "باز کردن فصل"}</span>
              </button>
            </div>

            {message && (
              <p role="alert" className="lb-alert">
                <CircleAlert size={15} />
                {message}
              </p>
            )}
          </section>
        </>
      ) : (
        <>
          {message && (
            <p role="alert" className="lb-alert">
              <CircleAlert size={15} />
              {message}
            </p>
          )}
          <LivingBookReader
            key={`${data.book_id}-${data.chapter_number}`}
            data={data}
            onBack={() => setShowForm(true)}
          />
        </>
      )}
    </div>
  );
}
