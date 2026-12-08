"use client";

import { cx } from "@/components/ui";
import { formatJalaliLong } from "@/lib/jalali";

/**
 * Display-only Jalali equivalent shown under native (Gregorian) date inputs.
 * Zero behaviour change: the underlying input keeps its ISO value and API
 * contract; this only helps Persian users read the picked date. Renders
 * nothing until a date is picked so compact rows keep their layout.
 */
export default function JalaliDateHint({ value, className }: { value: string; className?: string }) {
  const jalali = value ? formatJalaliLong(value) : "";
  if (!jalali) return null;
  return (
    <small className={cx("jalali-date-hint", className)} title="تاریخ شمسی معادل">
      {`شمسی: ${jalali}`}
    </small>
  );
}
