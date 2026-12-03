"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { BookOpen, BookText, Layers, LoaderCircle, RotateCw, Sparkles } from "lucide-react";
import { toPersianDigits, type BookListItem } from "@/lib/phase5";

type BranchOption = {
  code: string;
  title: string;
  min_grade: number;
  max_grade: number;
};
type FieldOption = {
  code: string;
  title: string;
  branch_code: string;
  branch_title: string;
};

/** The curriculum context the picker resolves; the chapter field depends on it. */
export type CurriculumSelection = {
  grade: number;
  branchCode: string;
  fieldCode: string;
  bookId: number | null;
};

type Props = {
  value: number | null;
  onChange: (bookId: number | null) => void;
  /** Reports grade/branch/field next to the book so callers can invalidate chapter picks. */
  onSelectionChange?: (selection: CurriculumSelection) => void;
};

/** Grades grouped the way the curriculum is: primary, middle, secondary. */
const GRADE_BANDS: { label: string; grades: number[] }[] = [
  { label: "ابتدایی", grades: [1, 2, 3, 4, 5, 6] },
  { label: "متوسطهٔ اول", grades: [7, 8, 9] },
  { label: "متوسطهٔ دوم", grades: [10, 11, 12] },
];

/**
 * Curriculum-aware grade → branch/field → textbook selector.
 *
 * Every control is a labelled `.lb-field` so spacing comes from the Living-Book
 * design tokens rather than inline styles. Empty and failed book lookups are
 * different states: "no book for this grade" is informational, a failed request
 * offers «تلاش دوباره».
 */
export default function BookGradePicker({ value, onChange, onSelectionChange }: Props) {
  const gradeId = useId();
  const branchId = useId();
  const fieldId = useId();
  const bookId = useId();
  const errorId = useId();

  const [grade, setGrade] = useState(1);
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [branchCode, setBranchCode] = useState("");
  const [fields, setFields] = useState<FieldOption[]>([]);
  const [fieldCode, setFieldCode] = useState("");
  const [books, setBooks] = useState<BookListItem[]>([]);
  const [booksLoading, setBooksLoading] = useState(false);
  const [booksError, setBooksError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  const isUpperSecondary = grade >= 10;
  const fieldRequired = isUpperSecondary && (branchCode === "theoretical" || fields.length > 0);

  // Report the curriculum context whenever it changes; callers use it to drop a
  // chapter selection that no longer belongs to the chosen book.
  useEffect(() => {
    onSelectionChange?.({ grade, branchCode, fieldCode, bookId: value });
  }, [branchCode, fieldCode, grade, onSelectionChange, value]);

  const resetBook = useCallback(() => onChange(null), [onChange]);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      // Defer one microtask: effects run after paint and microtasks run before the next
      // paint, so the reset+fetch sequence is unchanged — it is just not synchronous
      // inside the effect (React 19 cascading-render rule).
      await Promise.resolve();
      if (cancelled) return;
      if (!isUpperSecondary) {
        setBranches([]);
        setBranchCode("");
        return;
      }
      controller = new AbortController();
      try {
        const response = await fetch(`/api/v1/curriculum/branches?grade_number=${grade}`, {
          cache: "no-store",
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("شاخه‌های تحصیلی دریافت نشد");
        const data = (await response.json()) as BranchOption[];
        if (cancelled) return;
        setBranches(data);
        setBranchCode((current) =>
          data.some((item) => item.code === current)
            ? current
            : data.find((item) => item.code === "theoretical")?.code ?? data[0]?.code ?? ""
        );
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (!cancelled) {
          setBranches([]);
          setBranchCode("");
        }
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [grade, isUpperSecondary]);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      await Promise.resolve();
      if (cancelled) return;
      if (!isUpperSecondary || !branchCode) {
        setFields([]);
        setFieldCode("");
        return;
      }
      controller = new AbortController();
      try {
        const response = await fetch(
          `/api/v1/curriculum/fields?branch_code=${encodeURIComponent(branchCode)}`,
          {
            cache: "no-store",
            credentials: "same-origin",
            signal: controller.signal,
          }
        );
        if (!response.ok) throw new Error("رشته‌های تحصیلی دریافت نشد");
        const data = (await response.json()) as FieldOption[];
        if (cancelled) return;
        setFields(data);
        setFieldCode((current) => (data.some((item) => item.code === current) ? current : ""));
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (!cancelled) {
          setFields([]);
          setFieldCode("");
        }
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [branchCode, isUpperSecondary]);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      await Promise.resolve();
      if (cancelled) return;
      if (isUpperSecondary && (!branchCode || (fieldRequired && !fieldCode))) {
        setBooks([]);
        setBooksError(null);
        setBooksLoading(false);
        return;
      }
      controller = new AbortController();
      const query = new URLSearchParams({ grade_number: String(grade) });
      if (isUpperSecondary) {
        query.set("branch_code", branchCode);
        if (fieldCode) query.set("field_code", fieldCode);
      }
      setBooksLoading(true);
      setBooksError(null);
      try {
        const response = await fetch(`/api/v1/curriculum/books?${query.toString()}`, {
          cache: "no-store",
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("کتاب‌های این انتخاب دریافت نشد");
        const data = (await response.json()) as BookListItem[];
        if (cancelled) return;
        setBooks(data.filter((book) => book.status === "ready" || book.status === "done" || !book.status));
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (!cancelled) {
          setBooks([]);
          setBooksError("فهرست کتاب‌ها دریافت نشد.");
        }
      } finally {
        if (!cancelled) setBooksLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [branchCode, fieldCode, fieldRequired, grade, isUpperSecondary, reloadToken]);

  return (
    // A row of its own: five other workspaces drop this picker straight into a grid
    // parent, where a fragment would make each field a full-width row. The Living
    // Book page overrides the layout through `.lb-form-grid`, which is a grid itself.
    <div className="lb-picker-row" data-level={isUpperSecondary ? "upper" : "lower"}>
      <label className="lb-field lb-field-grade" htmlFor={gradeId}>
        <span className="lb-field-label">
          <Layers size={14} /> پایه
        </span>
        <span className="lb-select">
          <select
            id={gradeId}
            value={grade}
            onChange={(event) => {
              const next = Number(event.target.value);
              setGrade(next);
              setBranchCode(next >= 10 ? "theoretical" : "");
              setFieldCode("");
              setBooks([]);
              resetBook();
            }}
          >
            {GRADE_BANDS.map((band) => (
              <optgroup key={band.label} label={band.label}>
                {band.grades.map((item) => (
                  <option key={item} value={item}>
                    {toPersianDigits(item)}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </span>
      </label>

      {isUpperSecondary && (
        <label className="lb-field lb-field-branch" htmlFor={branchId}>
          <span className="lb-field-label">
            <BookOpen size={14} /> شاخه
          </span>
          <span className="lb-select">
            <select
              id={branchId}
              value={branchCode}
              onChange={(event) => {
                setBranchCode(event.target.value);
                setFieldCode("");
                setBooks([]);
                resetBook();
              }}
            >
              <option value="">انتخاب شاخه</option>
              {branches.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.title}
                </option>
              ))}
            </select>
          </span>
        </label>
      )}

      {isUpperSecondary && (branchCode === "theoretical" || fields.length > 0) && (
        <label className="lb-field lb-field-field" htmlFor={fieldId}>
          <span className="lb-field-label">
            <Sparkles size={14} /> رشته
          </span>
          <span className="lb-select">
            <select
              id={fieldId}
              value={fieldCode}
              onChange={(event) => {
                setFieldCode(event.target.value);
                setBooks([]);
                resetBook();
              }}
            >
              <option value="">انتخاب رشته</option>
              {fields.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.title}
                </option>
              ))}
            </select>
          </span>
        </label>
      )}

      <label className="lb-field lb-field-book" htmlFor={bookId}>
        <span className="lb-field-label">
          <BookText size={14} /> کتاب درسی
          {booksLoading && <LoaderCircle size={13} className="spin" aria-hidden />}
        </span>
        <span className="lb-select">
          <select
            id={bookId}
            value={value ?? ""}
            onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
            disabled={booksLoading || books.length === 0}
            aria-describedby={booksError || books.length === 0 ? errorId : undefined}
          >
            <option value="">
              {booksLoading
                ? "در حال دریافت کتاب‌ها…"
                : booksError
                  ? "کتاب‌ها دریافت نشدند"
                  : books.length === 0
                    ? "کتابی پیدا نشد"
                    : "انتخاب کنید"}
            </option>
            {books.map((book) => (
              <option key={book.id} value={book.id}>
                {[book.title, book.academic_year_code, book.edition_label, book.print_year]
                  .filter(Boolean)
                  .join(" — ")}
              </option>
            ))}
          </select>
        </span>
        <span id={errorId} className="lb-field-status" aria-live="polite">
          {booksLoading ? (
            "در حال بارگذاری کتاب‌های این پایه…"
          ) : booksError ? (
            <>
              <span className="lb-field-error">{booksError}</span>
              <button
                type="button"
                className="lb-retry"
                onClick={() => setReloadToken((token) => token + 1)}
              >
                <RotateCw size={12} /> تلاش دوباره
              </button>
            </>
          ) : books.length === 0 ? (
            "برای این پایه کتابی پیدا نشد. پایهٔ دیگری را امتحان کن."
          ) : null}
        </span>
      </label>
    </div>
  );
}
