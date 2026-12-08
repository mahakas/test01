import { toJalaali } from "jalaali-js";
import { toFaDigits } from "@/lib/phase6";

/** Persian (Jalali) month names — long form for readable hints. */
export const JALALI_MONTHS_FA = [
  "فروردین",
  "اردیبهشت",
  "خرداد",
  "تیر",
  "مرداد",
  "شهریور",
  "مهر",
  "آبان",
  "آذر",
  "دی",
  "بهمن",
  "اسفند",
] as const;

function splitIso(iso: string): { gy: number; gm: number; gd: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso.trim());
  if (!m) return null;
  const gy = Number(m[1]);
  const gm = Number(m[2]);
  const gd = Number(m[3]);
  if (!gy || gm < 1 || gm > 12 || gd < 1 || gd > 31) return null;
  return { gy, gm, gd };
}

/** "2026-12-08" -> { jy: 1405, jm: 9, jd: 17 } — null when the value is not an ISO date. */
export function toJalaliParts(iso: string): { jy: number; jm: number; jd: number } | null {
  const parts = splitIso(iso);
  if (!parts) return null;
  try {
    return toJalaali(parts.gy, parts.gm, parts.gd);
  } catch {
    return null;
  }
}

/** "2026-12-08" -> "۱۴۰۵/۹/۱۷" (Persian digits). */
export function formatJalali(iso: string): string {
  const j = toJalaliParts(iso);
  if (!j) return "";
  return toFaDigits(`${j.jy}/${j.jm}/${j.jd}`);
}

/** "2026-12-08" -> "۱۷ آذر ۱۴۰۵" (Persian digits, long month name). */
export function formatJalaliLong(iso: string): string {
  const j = toJalaliParts(iso);
  if (!j) return "";
  return toFaDigits(`${j.jd} ${JALALI_MONTHS_FA[j.jm - 1]} ${j.jy}`);
}
