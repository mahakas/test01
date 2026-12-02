"use client";

import { useEffect, useState } from "react";
import { BookOpen, BookText, Layers, LoaderCircle, Sparkles } from "lucide-react";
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

type Props = {
  value: number | null;
  onChange: (bookId: number | null) => void;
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
 * Rendered as labelled fields inside the caller's form layout (`.lb-field`), so the
 * spacing/border treatment comes from the Living-Book design tokens instead of
 * inline styles. The selected textbook is reported through `onChange`.
 */
export default function BookGradePicker({ value, onChange }: Props) {
  const [grade, setGrade] = useState(1);
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [branchCode, setBranchCode] = useState("");
  const [fields, setFields] = useState<FieldOption[]>([]);
  const [fieldCode, setFieldCode] = useState("");
  const [books, setBooks] = useState<BookListItem[]>([]);
  const [booksLoading, setBooksLoading] = useState(false);

  const isUpperSecondary = grade >= 10;
  const fieldRequired = isUpperSecondary && (branchCode === "theoretical" || fields.length > 0);

  const resetBook = () => onChange(null);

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
        return;
      }
      controller = new AbortController();
      const query = new URLSearchParams({ grade_number: String(grade) });
      if (isUpperSecondary) {
        query.set("branch_code", branchCode);
        if (fieldCode) query.set("field_code", fieldCode);
      }
      setBooksLoading(true);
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
        if (!cancelled) setBooks([]);
      } finally {
        if (!cancelled) setBooksLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [grade, branchCode, fieldCode, fieldRequired, isUpperSecondary]);

  return (
    <>
      <label className="lb-field">
        <span className="lb-field-label">
          <Layers size={14} /> پایه
        </span>
        <span className="lb-select">
          <select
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
        <label className="lb-field">
          <span className="lb-field-label">
            <BookOpen size={14} /> شاخه
          </span>
          <span className="lb-select">
            <select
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
        <label className="lb-field">
          <span className="lb-field-label">
            <Sparkles size={14} /> رشته
          </span>
          <span className="lb-select">
            <select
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

      <label className="lb-field lb-field-book">
        <span className="lb-field-label">
          <BookText size={14} /> کتاب درسی
          {booksLoading && <LoaderCircle size={13} className="spin" />}
        </span>
        <span className="lb-select">
          <select
            value={value ?? ""}
            onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
            disabled={books.length === 0}
          >
            <option value="">
              {booksLoading ? "در حال دریافت کتاب‌ها…" : books.length === 0 ? "کتابی یافت نشد" : "انتخاب کنید"}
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
      </label>
    </>
  );
}
