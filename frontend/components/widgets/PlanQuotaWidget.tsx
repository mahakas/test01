"use client";

import Link from "next/link";
import { Crown } from "lucide-react";
import type { PlanQuotaWidgetData } from "@/lib/dashboardWidgets";
import { formatNumber } from "@/lib/i18n";

type Props = {
  lang: "fa" | "en";
  data: PlanQuotaWidgetData;
};

export default function PlanQuotaWidget({ lang, data }: Props) {
  const en = lang === "en";
  const pct = data.remaining_pct !== null ? Math.max(0, Math.min(100, data.remaining_pct)) : null;

  return (
    <div className="widget-plan">
      <div className="widget-plan-head">
        <span className="widget-plan-badge">{data.plan_title}</span>
        {data.days_left !== null && (
          <span className="widget-kpi-sub">
            {data.days_left > 0
              ? en
                ? `${formatNumber(data.days_left, lang)} days left`
                : `${formatNumber(data.days_left, lang)} روز باقی‌مانده`
              : en
                ? "Expired"
                : "منقضی‌شده"}
          </span>
        )}
      </div>

      <div className="widget-kpi-row">
        <strong className="widget-kpi-value">{formatNumber(data.tokens_remaining, lang)}</strong>
        <span className="widget-kpi-sub">
          {data.tokens_total > 0
            ? en
              ? `of ${formatNumber(data.tokens_total, lang)} tokens left`
              : `توکن باقی‌مانده از ${formatNumber(data.tokens_total, lang)}`
            : en
              ? "tokens remaining"
              : "توکن باقی‌مانده"}
        </span>
      </div>

      {pct !== null && (
        <div className="widget-progress-track" aria-hidden="true">
          <div className="widget-progress-fill" style={{ width: `${pct}%` }} />
        </div>
      )}

      <div className="widget-kpi-sub">
        {en
          ? `Used today: ${formatNumber(data.tokens_used_today, lang)} tokens`
          : `مصرف امروز: ${formatNumber(data.tokens_used_today, lang)} توکن`}
      </div>

      <Link href="/app/account/upgrade" className="widget-inline-link">
        <Crown size={13} />
        {en ? "Manage plan & quota" : "مدیریت اشتراک و ارتقا"}
      </Link>
    </div>
  );
}
