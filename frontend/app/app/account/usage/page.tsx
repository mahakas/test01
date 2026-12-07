"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ReceiptText, RefreshCw } from "lucide-react";
import AccountShell from "@/components/AccountShell";
import { useAppContext } from "@/components/AppProvider";
import { formatNumber } from "@/lib/i18n";

type UsageRow = {
  feature_key: string;
  model_name: string;
  entries: number;
  tokens_in: number;
  tokens_out: number;
  net_credits_spent: number;
  cost_usd: number;
  cost_toman: number;
};

type UsagePayload = {
  wallet: { balance_credits: number; lifetime_debited: number };
  usage_breakdown: UsageRow[];
};

export default function AccountUsagePage() {
  const { user, preferences, authFetch } = useAppContext();
  const lang = preferences.general.language === "en" ? "en" : "fa";
  const [data, setData] = useState<UsagePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadUsage = useCallback(async () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await authFetch("/api/v1/credits/statement?limit=1");
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(
          typeof body?.detail === "string" ? body.detail : "دریافت گزارش مصرف ناموفق بود."
        );
      }
      setData((await res.json()) as UsagePayload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطای ارتباط با سرور");
    } finally {
      setLoading(false);
    }
  }, [authFetch, user]);

  useEffect(() => {
    let active = true;
    (async () => {
      if (!active) return;
      await loadUsage();
    })();
    return () => {
      active = false;
    };
  }, [loadUsage]);

  return (
    <AccountShell
      title={lang === "en" ? "AI Usage Breakdown" : "گزارش مصرف هوش مصنوعی"}
      subtitle={
        lang === "en"
          ? "Real credit and token consumption grouped by feature and model."
          : "مصرف واقعی AI Credit و توکن‌ها به تفکیک هر قابلیت و مدل."
      }
    >
      <div className="mb-4 flex flex-wrap justify-end gap-2">
        <Link
          href="/app/account/billing"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-xs font-medium"
        >
          <ReceiptText size={14} />
          {lang === "en" ? "Billing ledger" : "دفترکل و صورتحساب"}
        </Link>
        <button
          type="button"
          onClick={() => void loadUsage()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          {lang === "en" ? "Refresh" : "به‌روزرسانی"}
        </button>
      </div>
      {error && (
        <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">
          {error}
        </div>
      )}

      {data && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 overflow-x-auto">
          <table className="w-full text-right text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/70">
              <tr>
                <th className="px-3 py-2.5">{lang === "en" ? "Feature" : "قابلیت"}</th>
                <th className="px-3 py-2.5">{lang === "en" ? "Model" : "مدل"}</th>
                <th className="px-3 py-2.5">{lang === "en" ? "Tokens (in/out)" : "توکن (ورودی/خروجی)"}</th>
                <th className="px-3 py-2.5">{lang === "en" ? "Credits spent" : "کردیت مصرف‌شده"}</th>
                <th className="px-3 py-2.5">{lang === "en" ? "Real cost" : "هزینه واقعی"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.usage_breakdown.map((row) => (
                <tr key={`${row.feature_key}-${row.model_name}`}>
                  <td className="px-3 py-2.5 font-mono">{row.feature_key}</td>
                  <td className="px-3 py-2.5 font-mono">{row.model_name}</td>
                  <td className="px-3 py-2.5 font-mono">
                    {formatNumber(row.tokens_in, lang)} / {formatNumber(row.tokens_out, lang)}
                  </td>
                  <td className="px-3 py-2.5 font-mono font-bold">
                    {formatNumber(row.net_credits_spent, lang)}
                  </td>
                  <td className="px-3 py-2.5">
                    {row.cost_toman > 0 ? `${formatNumber(row.cost_toman, lang)} تومان` : "—"}
                  </td>
                </tr>
              ))}
              {data.usage_breakdown.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                    {lang === "en" ? "No AI credit consumption recorded yet." : "هنوز مصرفی ثبت نشده است."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </AccountShell>
  );
}
