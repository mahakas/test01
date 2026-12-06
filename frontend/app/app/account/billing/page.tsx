"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { BarChart3, CheckCircle2, Coins, MessageSquare, ReceiptText, RefreshCw } from "lucide-react";
import AccountShell from "@/components/AccountShell";
import { useAppContext } from "@/components/AppProvider";
import { formatDateTime, formatNumber } from "@/lib/i18n";

type BillingStatement = {
  wallet: {
    balance_credits: number;
    reserved_credits: number;
    lifetime_credited: number;
    lifetime_debited: number;
    legacy_migrated_at: string | null;
  };
  reconciled: boolean;
  conversion_rule: {
    credits_per_usd: number;
    toman_per_credit: number;
    margin_multiplier: number;
  };
  ledger: {
    total: number;
    items: Array<{
      id: string;
      entry_type: string;
      delta_credits: number;
      balance_after: number;
      feature_key: string | null;
      model_name: string | null;
      cost_toman: number;
      description: string | null;
      created_at: string | null;
    }>;
  };
  payments: Array<{
    id: string;
    plan_name: string;
    amount_toman: number;
    tokens_granted: number;
    provider: string;
    status: string;
    ref_id: string | null;
    created_at: string | null;
  }>;
};

type UserSmsWalletSummary = {
  plan_code: string;
  plan_title: string | null;
  canonical_plan_code: string | null;
  is_legacy_plan: boolean;
  reconciled: boolean;
  wallet: {
    balance_units: number;
    lifetime_credited_units: number;
    lifetime_debited_units: number;
  };
  deliveries: Array<{
    id: string;
    category: string;
    provider: string;
    segment_count: number;
    total_cost_toman: number;
    status: string;
    created_at: string | null;
  }>;
};

const ENTRY_LABELS_FA: Record<string, string> = {
  opening_balance: "موجودی افتتاحیه",
  topup: "شارژ کیف‌پول",
  plan_grant: "سهمیه اشتراک",
  admin_grant: "هدیه / شارژ پشتیبانی",
  admin_debit: "تعدیل کسر",
  reserve: "رزرو موقت AI",
  settle: "تسویه نهایی AI",
  settle_extra: "تکمیل تسویه AI",
  refund: "بازگشت وجه خودکار",
  usage_debit: "مصرف هوش مصنوعی",
};

export default function AccountBillingPage() {
  const { user, preferences, authFetch } = useAppContext();
  const lang = preferences.general.language === "en" ? "en" : "fa";
  const [data, setData] = useState<BillingStatement | null>(null);
  const [smsData, setSmsData] = useState<UserSmsWalletSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStatement = useCallback(async () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [res, smsRes] = await Promise.all([
        authFetch("/api/v1/credits/statement?limit=50"),
        authFetch("/api/v1/plans/sms-wallet?limit=15"),
      ]);
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(
          typeof body?.detail === "string"
            ? body.detail
            : lang === "en"
              ? "Failed to load billing statement."
              : "دریافت صورتحساب AI Credit ناموفق بود."
        );
      }
      setData((await res.json()) as BillingStatement);
      if (smsRes.ok) {
        setSmsData((await smsRes.json()) as UserSmsWalletSummary);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطای ارتباط با سرور");
    } finally {
      setLoading(false);
    }
  }, [authFetch, lang, user]);

  useEffect(() => {
    let active = true;
    (async () => {
      if (!active) return;
      await loadStatement();
    })();
    return () => {
      active = false;
    };
  }, [loadStatement]);

  return (
    <AccountShell
      title={lang === "en" ? "AI Credit Billing & Statement" : "صورتحساب شفاف AI Credit"}
      subtitle={
        lang === "en"
          ? "Immutable credit ledger, real payments & automatic provider-error refunds."
          : "دفترکل غیرقابل‌تغییر کردیت هوش مصنوعی، پرداخت‌های واقعی و بازگشت خودکار وجه در صورت خطا."
      }
    >
      <div className="mb-4 flex flex-wrap justify-end gap-2">
        <Link
          href="/app/account/usage"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-xs font-medium"
        >
          <BarChart3 size={14} />
          {lang === "en" ? "Usage breakdown" : "جزئیات مصرف AI"}
        </Link>
        <button
          type="button"
          onClick={() => void loadStatement()}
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
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
              <div className="flex items-center gap-1.5 text-xs text-slate-500">
                <Coins size={15} className="text-amber-600" />
                {lang === "en" ? "Available credits" : "موجودی قابل مصرف"}
              </div>
              <div className="mt-1 text-2xl font-bold">
                {formatNumber(data.wallet.balance_credits, lang)}
              </div>
              <div className="mt-1 text-[11px] text-emerald-600 flex items-center gap-1">
                <CheckCircle2 size={12} />
                {data.reconciled
                  ? lang === "en"
                    ? "Verified against ledger"
                    : "تطبیق‌شده با دفترکل"
                  : "در حال بررسی"}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
              <div className="text-xs text-slate-500">
                {lang === "en" ? "In-flight reserved" : "رزرو در حال پردازش"}
              </div>
              <div className="mt-1 text-2xl font-bold">
                {formatNumber(data.wallet.reserved_credits, lang)}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
              <div className="text-xs text-slate-500">
                {lang === "en" ? "Total credited" : "مجموع کل شارژ"}
              </div>
              <div className="mt-1 text-2xl font-bold text-emerald-600">
                +{formatNumber(data.wallet.lifetime_credited, lang)}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
              <div className="text-xs text-slate-500">
                {lang === "en" ? "Total spent" : "مجموع مصرف خالص"}
              </div>
              <div className="mt-1 text-2xl font-bold">
                {formatNumber(data.wallet.lifetime_debited, lang)}
              </div>
            </div>
          </div>

          <section className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 px-4 py-3 text-sm font-bold">
              <span className="inline-flex items-center gap-1.5">
                <ReceiptText size={16} />
                {lang === "en" ? "Credit Ledger Entries" : "ریز تراکنش‌های دفترکل AI Credit"} (
                {formatNumber(data.ledger.total, lang)})
              </span>
              <span className="text-[11px] font-normal text-slate-500">
                {lang === "en" ? "Append-only" : "فقط‌افزودنی و شفاف"}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-right text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/70">
                  <tr>
                    <th className="px-3 py-2">{lang === "en" ? "Type" : "شرح عملیات"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Change" : "تغییر"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Balance" : "مانده"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Details" : "توضیحات"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Date" : "تاریخ"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.ledger.items.map((item) => (
                    <tr key={item.id}>
                      <td className="px-3 py-2 font-medium">
                        {lang === "en"
                          ? item.entry_type
                          : ENTRY_LABELS_FA[item.entry_type] ?? item.entry_type}
                      </td>
                      <td
                        className={`px-3 py-2 font-mono font-bold ${
                          item.delta_credits > 0
                            ? "text-emerald-600"
                            : item.delta_credits < 0
                              ? "text-rose-600"
                              : "text-slate-500"
                        }`}
                      >
                        {item.delta_credits > 0 ? `+${item.delta_credits}` : item.delta_credits}
                      </td>
                      <td className="px-3 py-2 font-mono">{item.balance_after}</td>
                      <td className="px-3 py-2 text-slate-600 dark:text-slate-300">
                        {item.description || item.feature_key || "—"}
                      </td>
                      <td className="px-3 py-2 text-slate-500">
                        {item.created_at ? formatDateTime(item.created_at, lang) : "—"}
                      </td>
                    </tr>
                  ))}
                  {data.ledger.items.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                        {lang === "en" ? "No credit transactions yet." : "هنوز تراکنش کردیتی ثبت نشده است."}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 overflow-hidden">
            <div className="border-b border-slate-100 dark:border-slate-800 px-4 py-3 text-sm font-bold">
              {lang === "en" ? "Payment History" : "سابقهٔ پرداخت‌های اشتراک"}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-right text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/70">
                  <tr>
                    <th className="px-3 py-2">{lang === "en" ? "Plan" : "بسته"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Amount" : "مبلغ (تومان)"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Status" : "وضعیت"}</th>
                    <th className="px-3 py-2">{lang === "en" ? "Ref" : "کد پیگیری"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.payments.map((p) => (
                    <tr key={p.id}>
                      <td className="px-3 py-2 font-medium">{p.plan_name}</td>
                      <td className="px-3 py-2">{formatNumber(p.amount_toman, lang)}</td>
                      <td className="px-3 py-2">
                        {p.status === "paid"
                          ? lang === "en"
                            ? "Paid"
                            : "پرداخت موفق"
                          : p.status}
                      </td>
                      <td className="px-3 py-2 font-mono">{p.ref_id || "—"}</td>
                    </tr>
                  ))}
                  {data.payments.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-3 py-6 text-center text-slate-500">
                        {lang === "en" ? "No payments yet." : "هنوز پرداختی ثبت نشده است."}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          {smsData && (
            <section className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold flex items-center gap-1.5">
                  <MessageSquare size={16} className="text-indigo-600" />
                  {lang === "en" ? "SMS Quota Wallet" : "کیف‌پول مستقل پیامک (SMS Wallet)"}
                </h2>
                <span className="text-[11px] text-emerald-600 inline-flex items-center gap-1">
                  <CheckCircle2 size={12} />
                  {smsData.reconciled
                    ? lang === "en"
                      ? "Reconciled"
                      : "تطبیق‌شده با دفترکل پیامک"
                    : "در حال بررسی"}
                </span>
              </div>
              <div className="grid gap-3 sm:grid-cols-3 text-xs">
                <div className="rounded-xl bg-slate-50 dark:bg-slate-800 p-3">
                  <div className="text-slate-500">
                    {lang === "en" ? "Available SMS" : "سهمیه پیامک باقی‌مانده"}
                  </div>
                  <div className="mt-1 text-xl font-bold">
                    {formatNumber(smsData.wallet.balance_units, lang)}{" "}
                    <span className="text-xs font-normal">{lang === "en" ? "units" : "واحد"}</span>
                  </div>
                </div>
                <div className="rounded-xl bg-slate-50 dark:bg-slate-800 p-3">
                  <div className="text-slate-500">
                    {lang === "en" ? "Total granted" : "کل پیامک شارژشده"}
                  </div>
                  <div className="mt-1 text-xl font-bold">
                    {formatNumber(smsData.wallet.lifetime_credited_units, lang)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-50 dark:bg-slate-800 p-3">
                  <div className="text-slate-500">
                    {lang === "en" ? "Subscription tier" : "سطح رسمی اشتراک"}
                  </div>
                  <div className="mt-1 text-sm font-bold">
                    {smsData.canonical_plan_code || smsData.plan_code}
                    {smsData.is_legacy_plan && (
                      <span className="mr-1.5 text-[10px] font-normal text-amber-600">
                        ({lang === "en" ? `legacy: ${smsData.plan_code}` : `نگاشت از ${smsData.plan_code}`})
                      </span>
                    )}
                  </div>
                </div>
              </div>
              {smsData.deliveries.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-slate-500 border-b border-slate-100 dark:border-slate-800">
                        <th className="py-1.5 text-right">{lang === "en" ? "Category" : "دسته"}</th>
                        <th className="py-1.5 text-right">{lang === "en" ? "Segments" : "بخش"}</th>
                        <th className="py-1.5 text-right">{lang === "en" ? "Status" : "وضعیت"}</th>
                        <th className="py-1.5 text-right">{lang === "en" ? "Time" : "زمان"}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {smsData.deliveries.map((d) => (
                        <tr key={d.id} className="border-b border-slate-50 dark:border-slate-800/50">
                          <td className="py-1.5">{d.category}</td>
                          <td className="py-1.5">{formatNumber(d.segment_count, lang)}</td>
                          <td className="py-1.5">
                            {d.status === "sent"
                              ? "ارسال‌شده"
                              : d.status === "refunded"
                                ? "بازگشت وجه"
                                : d.status}
                          </td>
                          <td className="py-1.5 text-slate-500">
                            {d.created_at ? formatDateTime(d.created_at, lang) : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </AccountShell>
  );
}
