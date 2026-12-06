"use client";

import Link from "next/link";
import { GraduationCap, Settings2 } from "lucide-react";
import type { IdentityWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: IdentityWidgetData;
  fallbackContext?: {
    gradeTitle?: string;
    branchTitle?: string;
    majorTitle?: string;
    bookTitle?: string | null;
  };
};

export default function IdentityWidget({ lang, data, fallbackContext }: Props) {
  const en = lang === "en";
  const gradeLabel =
    data.grade_title ||
    (data.grade_number ? `${en ? "Grade" : "پایهٔ"} ${formatNumber(data.grade_number, lang)}` : null) ||
    fallbackContext?.gradeTitle ||
    null;
  const branchLabel = data.branch_title || fallbackContext?.branchTitle || null;
  const fieldLabel = data.field_title || fallbackContext?.majorTitle || data.field_code || null;
  const yearLabel = data.academic_year_title || null;

  if (!gradeLabel && !branchLabel && !fieldLabel) {
    return (
      <div className="home-empty">
        <p>
          {en
            ? "Complete your grade and field of study to tailor textbooks and quizzes."
            : "پایه و رشتهٔ تحصیلی‌ات هنوز ثبت نشده است. برای فیلتر دقیق کتاب‌ها پروفایلت را تکمیل کن."}
        </p>
        <Link href="/app/account/profile" className="home-cta">
          <GraduationCap size={15} />
          {en ? "Set academic profile" : "تکمیل هویت تحصیلی"}
        </Link>
      </div>
    );
  }

  return (
    <div className="widget-identity">
      {data.full_name && <div className="widget-identity-name">{data.full_name}</div>}
      <dl className="widget-kv-list">
        {gradeLabel && (
          <div>
            <dt>{en ? "Grade" : "پایه"}</dt>
            <dd>{gradeLabel}</dd>
          </div>
        )}
        {branchLabel && (
          <div>
            <dt>{en ? "Branch" : "شاخه"}</dt>
            <dd>{branchLabel}</dd>
          </div>
        )}
        {fieldLabel && (
          <div>
            <dt>{en ? "Field" : "رشته"}</dt>
            <dd>{fieldLabel}</dd>
          </div>
        )}
        {yearLabel && (
          <div>
            <dt>{en ? "Year" : "سال تحصیلی"}</dt>
            <dd>{yearLabel}</dd>
          </div>
        )}
      </dl>
      <Link href="/app/account/profile" className="widget-inline-link">
        <Settings2 size={13} />
        {en ? "Edit academic profile" : "ویرایش پروفایل تحصیلی"}
      </Link>
    </div>
  );
}
