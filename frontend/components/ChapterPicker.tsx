"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { BookMarked, LoaderCircle, RotateCw } from "lucide-react";
import { toFaDigits } from "@/lib/phase6";

export type ChapterOption = {
  chapter_number: number;
  chapter_title: string;
};

/**
 * Fetches the real chapter list for a book (`GET /api/v1/curriculum/books/{id}/chapters`).
 *
 * The Living Book endpoint addresses a chapter by number, so the picker used to be
 * a free-text field. This hook gives it the actual list, with the three states the
 * UI must distinguish: loading, failed (retryable) and empty.
 */
export function useBookChapters(bookId: number | null) {
  const [chapters, setChapters] = useState<ChapterOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      await Promise.resolve();
      if (cancelled) return;
      if (!bookId) {
        setChapters([]);
        setError(null);
        setLoading(false);
        return;
      }
      controller = new AbortController();
      setLoading(true);
      setError(null);
      try {
        const response = await fetch(`/api/v1/curriculum/books/${bookId}/chapters`, {
          cache: "no-store",
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("فهرست فصل‌ها دریافت نشد");
        const data = (await response.json()) as ChapterOption[];
        if (cancelled) return;
        setChapters(data);
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!cancelled) {
          setChapters([]);
          setError("فهرست فصل‌ها دریافت نشد.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [bookId, reloadToken]);

  const retry = useCallback(() => setReloadToken((token) => token + 1), []);

  return { chapters, loading, error, retry } as const;
}

/**
 * Chapter select. Disabled until a book is chosen, shows the loading state while
 * the list resolves, separates "no chapters" from a failed request, and never
 * lets a selection that is no longer in the list survive a book change.
 */
export default function ChapterPicker({
  bookId,
  value,
  onChange,
}: {
  bookId: number | null;
  value: number | null;
  onChange: (chapterNumber: number | null) => void;
}) {
  const { chapters, loading, error, retry } = useBookChapters(bookId);
  const selectId = useId();
  const statusId = useId();

  const disabled = !bookId || loading || chapters.length === 0;

  return (
    <label className="lb-field lb-field-chapter" htmlFor={selectId}>
      <span className="lb-field-label">
        <BookMarked size={14} /> فصل
        {loading && <LoaderCircle size={13} className="spin" aria-hidden />}
      </span>
      <span className="lb-select">
        <select
          id={selectId}
          value={value ?? ""}
          onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
          disabled={disabled}
          aria-describedby={error || (!loading && bookId && chapters.length === 0) ? statusId : undefined}
        >
          <option value="">
            {!bookId
              ? "اول کتاب را انتخاب کن"
              : loading
                ? "در حال دریافت فصل‌ها…"
                : error
                  ? "فصل‌ها دریافت نشدند"
                  : chapters.length === 0
                    ? "فصلی پیدا نشد"
                    : "انتخاب کنید"}
          </option>
          {chapters.map((chapter) => (
            <option key={chapter.chapter_number} value={chapter.chapter_number}>
              فصل {toFaDigits(chapter.chapter_number)} · {chapter.chapter_title}
            </option>
          ))}
        </select>
      </span>
      <span id={statusId} className="lb-field-status" aria-live="polite">
        {error ? (
          <>
            <span className="lb-field-error">{error}</span>
            <button type="button" className="lb-retry" onClick={retry}>
              <RotateCw size={12} /> تلاش دوباره
            </button>
          </>
        ) : !loading && bookId && chapters.length === 0 ? (
          "برای این کتاب فصلی پردازش نشده است."
        ) : null}
      </span>
    </label>
  );
}
