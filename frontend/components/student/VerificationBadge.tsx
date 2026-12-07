"use client";

import { AlertTriangle, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";
import type { AnswerVerificationSummary } from "@/lib/types";

type Props = {
  verification?: AnswerVerificationSummary | null;
  lang?: "fa" | "en";
};

export default function VerificationBadge({ verification, lang = "fa" }: Props) {
  if (!verification) return null;

  const pct = Math.round(Math.max(0, Math.min(1, verification.confidence_score)) * 100);
  const verdict = verification.verdict;

  let tone =
    "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/40 dark:text-emerald-200";
  let Icon = ShieldCheck;
  let label =
    lang === "en"
      ? "Verified with textbook"
      : verification.badge_fa || "تأییدشده با منبع درسی";

  if (verdict === "repaired") {
    tone =
      "border-sky-200 bg-sky-50 text-sky-800 dark:border-sky-800/70 dark:bg-sky-950/40 dark:text-sky-200";
    Icon = Sparkles;
    if (lang === "en") label = "Auto-repaired & verified";
  } else if (verdict === "flagged" || verification.confidence_label === "low") {
    tone =
      "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/40 dark:text-amber-200";
    Icon = AlertTriangle;
    if (lang === "en") label = "Review recommended";
  } else if (verdict === "refused") {
    tone =
      "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/40 dark:text-rose-200";
    Icon = ShieldAlert;
    if (lang === "en") label = "Blocked by verifier";
  }

  const tooltipParts = [
    lang === "en"
      ? `Citation: ${verification.citation_ok ? "OK" : "Issue"}`
      : `استناد صفحه: ${verification.citation_ok ? "تأیید" : "خطا"}`,
    lang === "en"
      ? `Quote: ${verification.quote_ok ? "OK" : "Check"}`
      : `نقل‌قول: ${verification.quote_ok ? "تأیید" : "اختلاف"}`,
    lang === "en"
      ? `Math: ${verification.math_ok ? "OK" : "Error"}${verification.math_claims_checked ? ` (${verification.math_claims_checked})` : ""}`
      : `محاسبات: ${verification.math_ok ? "تأیید" : "خطا"}${verification.math_claims_checked ? ` (${verification.math_claims_checked} مورد)` : ""}`,
  ];

  return (
    <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
      <span
        data-testid="answer-verification-badge"
        data-verdict={verdict}
        title={tooltipParts.join(" · ")}
        className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${tone}`}
      >
        <Icon size={12} />
        <span>{label}</span>
        {verdict !== "refused" && (
          <span className="opacity-75 font-mono text-[10px]">
            ({lang === "en" ? `${pct}%` : `${new Intl.NumberFormat("fa-IR").format(pct)}٪`})
          </span>
        )}
      </span>
    </div>
  );
}
