"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ArrowRightLeft,
  BookOpenCheck,
  CheckCircle2,
  Coins,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Trash2,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized?: () => void;
};

type SubTab = "pnl" | "pricing" | "wallets" | "ledger";

type ConversionRule = {
  id: number;
  rule_code: string;
  title: string;
  credits_per_usd: number;
  margin_multiplier: number;
  toman_per_credit: number;
  legacy_tokens_per_credit: number;
  min_charge_credits: number;
  is_active: boolean;
  updated_by: string | null;
};

type PricingRow = {
  id: number;
  model_key: string;
  provider_type: string;
  display_name: string;
  input_usd_per_1m: number;
  output_usd_per_1m: number;
  audio_usd_per_min: number;
  image_usd_per_unit: number;
  usd_to_toman_rate: number;
  is_active: boolean;
  notes: string | null;
};

type PnlOverview = {
  window_days: number;
  fx_usd_to_toman: number;
  conversion_rule: ConversionRule;
  pnl: {
    revenue_toman: number;
    revenue_all_time_toman: number;
    paid_transactions_count: number;
    provider_cost_usd: number;
    provider_cost_toman: number;
    gross_profit_toman: number;
    gross_margin_pct: number | null;
    ai_calls: number;
    tokens_in: number;
    tokens_out: number;
  };
  wallets: {
    total_users: number;
    total_wallets: number;
    migrated_users: number;
    unmigrated_users: number;
    total_balance_credits: number;
    total_reserved_credits: number;
    lifetime_credited: number;
    lifetime_debited: number;
    ledger_entries: number;
    reconciliation_ok: boolean;
    mismatch_count: number;
  };
  by_model: Array<{
    model_name: string;
    calls: number;
    tokens_in: number;
    tokens_out: number;
    cost_usd: number;
    cost_toman: number;
  }>;
  by_feature: Array<{
    feature_key: string;
    calls: number;
    tokens_in: number;
    tokens_out: number;
    cost_usd: number;
    cost_toman: number;
  }>;
};

type WalletRow = {
  id: number;
  user_id: string;
  phone_number?: string;
  full_name?: string | null;
  role?: string;
  plan_code?: string;
  legacy_tokens_remaining?: number;
  balance_credits: number;
  reserved_credits: number;
  lifetime_credited: number;
  lifetime_debited: number;
  ledger_sum: number;
  reconciled: boolean;
};

type LedgerRow = {
  id: string;
  user_id: string;
  entry_type: string;
  delta_credits: number;
  balance_after: number;
  idempotency_key: string;
  feature_key: string | null;
  model_name: string | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  cost_toman: number;
  description: string | null;
  actor: string | null;
  created_at: string | null;
};

type MigrationSummary = {
  dry_run: boolean;
  legacy_tokens_per_credit: number;
  total_users: number;
  already_migrated: number;
  migrated_with_balance: number;
  zero_balance_marked: number;
  total_tokens_converted: number;
  total_credits_granted: number;
};

const ENTRY_TYPE_FA: Record<string, string> = {
  opening_balance: "موجودی افتتاحیه",
  topup: "شارژ",
  plan_grant: "سهمیه پلن",
  admin_grant: "شارژ دستی مدیر",
  admin_debit: "کسر دستی مدیر",
  reserve: "رزرو AI",
  settle: "تسویه نهایی",
  settle_extra: "تسویه مازاد مصرف",
  refund: "بازگشت وجه",
  usage_debit: "کسر مصرف",
};

function fmtInt(n: number): string {
  return new Intl.NumberFormat("fa-IR").format(Math.round(n));
}

export default function AdminCreditsPanel({ authHeaders, onUnauthorized }: Props) {
  const [subTab, setSubTab] = useState<SubTab>("pnl");
  const [days, setDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [overview, setOverview] = useState<PnlOverview | null>(null);
  const [pricing, setPricing] = useState<PricingRow[]>([]);
  const [rules, setRules] = useState<ConversionRule[]>([]);
  const [wallets, setWallets] = useState<WalletRow[]>([]);
  const [ledger, setLedger] = useState<LedgerRow[]>([]);
  const [ledgerTotal, setLedgerTotal] = useState(0);
  const [ledgerTypeFilter, setLedgerTypeFilter] = useState("");
  const [walletSearch, setWalletSearch] = useState("");
  const [migrationPreview, setMigrationPreview] = useState<MigrationSummary | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  // Upsert model pricing form
  const [pKey, setPKey] = useState("");
  const [pProvider, setPProvider] = useState("openai");
  const [pDisplay, setPDisplay] = useState("");
  const [pInUsd, setPInUsd] = useState("1.0");
  const [pOutUsd, setPOutUsd] = useState("4.0");
  const [pAudioUsd, setPAudioUsd] = useState("0");
  const [pImageUsd, setPImageUsd] = useState("0");
  const [pFx, setPFx] = useState("70000");

  // Default conversion rule form
  const [rCreditsPerUsd, setRCreditsPerUsd] = useState("1000");
  const [rMargin, setRMargin] = useState("1.25");
  const [rTomanPerCredit, setRTomanPerCredit] = useState("90");
  const [rLegacyRatio, setRLegacyRatio] = useState("10");
  const [rMinCharge, setRMinCharge] = useState("1");

  // Manual wallet adjust form
  const [adjUserId, setAdjUserId] = useState("");
  const [adjDir, setAdjDir] = useState<"credit" | "debit">("credit");
  const [adjAmount, setAdjAmount] = useState("100");
  const [adjReason, setAdjReason] = useState("");
  const [adjIdem, setAdjIdem] = useState("");

  const mutateHeaders = useCallback(async (): Promise<Record<string, string>> => {
    const csrf = await ensureCsrfToken();
    return {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    };
  }, [authHeaders]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ovRes, prRes, waRes, lgRes] = await Promise.all([
        fetch(`/api/v1/admin/credits/overview?days=${days}`, { headers: authHeaders }),
        fetch("/api/v1/admin/credits/pricing", { headers: authHeaders }),
        fetch(
          `/api/v1/admin/credits/wallets${walletSearch.trim() ? `?q=${encodeURIComponent(walletSearch.trim())}` : ""}`,
          { headers: authHeaders }
        ),
        fetch(
          `/api/v1/admin/credits/ledger?limit=80${ledgerTypeFilter ? `&entry_type=${encodeURIComponent(ledgerTypeFilter)}` : ""}`,
          { headers: authHeaders }
        ),
      ]);
      if (
        ovRes.status === 401 ||
        ovRes.status === 403 ||
        prRes.status === 401 ||
        prRes.status === 403
      ) {
        onUnauthorized?.();
        return;
      }
      if (!ovRes.ok) {
        const b = await ovRes.json().catch(() => null);
        throw new Error(detailToMessage(b?.detail, "دریافت گزارش مالی AI Credit ناموفق بود."));
      }
      const ovData = (await ovRes.json()) as PnlOverview;
      setOverview(ovData);

      if (prRes.ok) {
        const prData = (await prRes.json()) as {
          pricing?: PricingRow[];
          rules?: ConversionRule[];
        };
        setPricing(prData.pricing ?? []);
        const rList = prData.rules ?? [];
        setRules(rList);
        const defRule = rList.find((r) => r.rule_code === "default");
        if (defRule) {
          setRCreditsPerUsd(String(defRule.credits_per_usd));
          setRMargin(String(defRule.margin_multiplier));
          setRTomanPerCredit(String(defRule.toman_per_credit));
          setRLegacyRatio(String(defRule.legacy_tokens_per_credit));
          setRMinCharge(String(defRule.min_charge_credits));
        }
      }
      if (waRes.ok) {
        const waData = (await waRes.json()) as { items?: WalletRow[] };
        setWallets(waData.items ?? []);
      }
      if (lgRes.ok) {
        const lgData = (await lgRes.json()) as { total?: number; items?: LedgerRow[] };
        setLedger(lgData.items ?? []);
        setLedgerTotal(Number(lgData.total ?? 0));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بارگذاری کنسول AI Credit");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, days, ledgerTypeFilter, onUnauthorized, walletSearch]);

  useEffect(() => {
    let active = true;
    (async () => {
      if (!active) return;
      await loadAll();
    })();
    return () => {
      active = false;
    };
  }, [loadAll]);

  const handleMigrateLegacy = async (dryRun: boolean) => {
    setBusyAction(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/credits/migrate-legacy", {
        method: "POST",
        headers,
        body: JSON.stringify({ dry_run: dryRun }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "مهاجرت موجودی‌های قدیمی ناموفق بود."));
      }
      const summary = data as MigrationSummary;
      setMigrationPreview(summary);
      setNotice(
        dryRun
          ? `پیش‌نمایش مهاجرت: ${summary.migrated_with_balance} کاربر دارای موجودی (${summary.total_credits_granted} کردیت افتتاحیه) آمادهٔ انتقال است.`
          : `مهاجرت انجام شد: ${summary.migrated_with_balance} کاربر منتقل و ${summary.total_credits_granted} کردیت opening_balance ثبت شد.`
      );
      if (!dryRun) await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در مهاجرت موجودی‌ها");
    } finally {
      setBusyAction(false);
    }
  };

  const handleReconcile = async () => {
    setBusyAction(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/credits/reconcile", {
        method: "POST",
        headers,
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "بررسی تطبیق دفترکل ناموفق بود."));
      }
      setNotice(
        data.reconciliation_ok
          ? `تطبیق دفترکل کامل است (${data.checked_wallets} کیف‌پول، ۰ مغایرت).`
          : `هشدار: ${data.mismatch_count} مغایرت در میان ${data.checked_wallets} کیف‌پول شناسایی شد!`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تطبیق دفترکل");
    } finally {
      setBusyAction(false);
    }
  };

  const handleSavePricing = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pKey.trim() || !pDisplay.trim()) {
      setError("شناسهٔ مدل و عنوان نمایشی الزامی است.");
      return;
    }
    setBusyAction(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const encodedKey = pKey
        .trim()
        .split("/")
        .map((seg) => encodeURIComponent(seg))
        .join("/");
      const res = await fetch(`/api/v1/admin/credits/pricing/${encodedKey}`, {
        method: "PUT",
        headers,
        body: JSON.stringify({
          provider_type: pProvider.trim() || "*",
          display_name: pDisplay.trim(),
          input_usd_per_1m: Number.parseFloat(pInUsd) || 0,
          output_usd_per_1m: Number.parseFloat(pOutUsd) || 0,
          audio_usd_per_min: Number.parseFloat(pAudioUsd) || 0,
          image_usd_per_unit: Number.parseFloat(pImageUsd) || 0,
          usd_to_toman_rate: Number.parseInt(pFx, 10) || 70000,
          is_active: true,
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "ذخیرهٔ قیمت مدل ناموفق بود."));
      }
      setNotice(`قیمت مدل «${pKey.trim()}» در کاتالوگ ذخیره شد.`);
      setPKey("");
      setPDisplay("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ذخیرهٔ قیمت مدل");
    } finally {
      setBusyAction(false);
    }
  };

  const handleDeletePricing = async (modelKey: string) => {
    setBusyAction(true);
    setError(null);
    try {
      const headers = await mutateHeaders();
      const encodedKey = modelKey
        .split("/")
        .map((seg) => encodeURIComponent(seg))
        .join("/");
      const res = await fetch(`/api/v1/admin/credits/pricing/${encodedKey}`, {
        method: "DELETE",
        headers,
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "حذف قیمت مدل ناموفق بود."));
      }
      setNotice(`مدل «${modelKey}» حذف شد.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در حذف قیمت مدل");
    } finally {
      setBusyAction(false);
    }
  };

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusyAction(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/credits/rules/default", {
        method: "PUT",
        headers,
        body: JSON.stringify({
          title: rules.find((r) => r.rule_code === "default")?.title ?? "قانون پایهٔ تبدیل AI Credit",
          credits_per_usd: Number.parseFloat(rCreditsPerUsd) || 1000,
          margin_multiplier: Number.parseFloat(rMargin) || 1.25,
          toman_per_credit: Number.parseFloat(rTomanPerCredit) || 90,
          legacy_tokens_per_credit: Number.parseFloat(rLegacyRatio) || 10,
          min_charge_credits: Number.parseInt(rMinCharge, 10) || 1,
          is_active: true,
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "به‌روزرسانی قانون تبدیل ناموفق بود."));
      }
      setNotice("قانون پایهٔ تبدیل AI Credit ذخیره شد.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ذخیرهٔ قانون تبدیل");
    } finally {
      setBusyAction(false);
    }
  };

  const handleAdjustWallet = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!adjUserId.trim() || !adjReason.trim()) {
      setError("شناسهٔ کاربر و دلیل تعدیل الزامی است.");
      return;
    }
    const amt = Number.parseInt(adjAmount, 10);
    if (!Number.isFinite(amt) || amt < 1) {
      setError("مقدار کردیت باید عدد صحیح مثبت باشد.");
      return;
    }
    setBusyAction(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const key = adjIdem.trim() || `admin:${adjDir}:${adjUserId.trim()}:${Date.now()}`;
      const res = await fetch(
        `/api/v1/admin/credits/wallets/${encodeURIComponent(adjUserId.trim())}/adjust`,
        {
          method: "POST",
          headers,
          body: JSON.stringify({
            direction: adjDir,
            amount_credits: amt,
            idempotency_key: key,
            reason: adjReason.trim(),
          }),
        }
      );
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "تعدیل کیف‌پول ناموفق بود."));
      }
      setNotice(
        `ردیف ${adjDir === "credit" ? "شارژ" : "کسر"} ${amt} کردیت در دفترکل ثبت شد (موجودی جدید: ${data.wallet.balance_credits}).`
      );
      setAdjReason("");
      setAdjIdem("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تعدیل کیف‌پول");
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <div className="space-y-5" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900 dark:text-slate-100">
            <Coins size={20} className="text-amber-600" />
            کنسول مالی AI Credit، قیمت‌گذاری مدل‌ها و سود/زیان
          </h2>
          <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
            دفترکل فقط‌افزودنی (`ai_credit_ledger` با `idempotency_key`)، نرخ واقعی per-model بدون قیمت سخت‌کد، و گزارش سود/زیان واقعی (درآمد تومان در برابر هزینه پروایدر).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="بازه گزارش"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2.5 py-1.5 text-xs"
          >
            <option value={7}>۷ روز اخیر</option>
            <option value={30}>۳۰ روز اخیر</option>
            <option value={90}>۹۰ روز اخیر</option>
            <option value={365}>۱ سال اخیر</option>
          </select>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            به‌روزرسانی
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 dark:bg-rose-950/40 px-4 py-2.5 text-xs text-rose-800 dark:text-rose-200"
        >
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-800 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {overview && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">درآمد واقعی ({overview.window_days} روز)</div>
            <div className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
              {fmtInt(overview.pnl.revenue_toman)} تومان
            </div>
            <div className="text-[11px] text-slate-500">
              {overview.pnl.paid_transactions_count} تراکنش موفق
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">هزینه واقعی پروایدر</div>
            <div className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
              ${overview.pnl.provider_cost_usd.toFixed(4)}
            </div>
            <div className="text-[11px] text-slate-500">
              ≈ {fmtInt(overview.pnl.provider_cost_toman)} تومان (دلار {fmtInt(overview.fx_usd_to_toman)})
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">سود / زیان ناخالص</div>
            <div
              className={`mt-1 text-lg font-bold ${
                overview.pnl.gross_profit_toman >= 0 ? "text-emerald-600" : "text-rose-600"
              }`}
            >
              {fmtInt(overview.pnl.gross_profit_toman)} تومان
            </div>
            <div className="text-[11px] text-slate-500">
              حاشیه سود:{" "}
              {overview.pnl.gross_margin_pct != null ? `${overview.pnl.gross_margin_pct}%` : "—"}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">تطبیق دفترکل و موجودی کل</div>
            <div className="mt-1 flex items-center gap-1.5 text-sm font-bold">
              {overview.wallets.reconciliation_ok ? (
                <span className="inline-flex items-center gap-1 text-emerald-600">
                  <CheckCircle2 size={15} /> منطبق (۰ مغایرت)
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-rose-600">
                  <ShieldAlert size={15} /> {overview.wallets.mismatch_count} مغایرت
                </span>
              )}
            </div>
            <div className="text-[11px] text-slate-500">
              موجودی کل: {fmtInt(overview.wallets.total_balance_credits)} کردیت · رزرو:{" "}
              {fmtInt(overview.wallets.total_reserved_credits)}
            </div>
          </div>
        </div>
      )}

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-700 pb-2">
        {(
          [
            ["pnl", "گزارش سود و زیان (P&L)", TrendingUp],
            ["pricing", "قیمت‌گذاری مدل‌ها و نرخ تبدیل", Sliders],
            ["wallets", "کیف‌پول کاربران و تعدیل", Wallet],
            ["ledger", `دفترکل فقط‌افزودنی (${ledgerTotal})`, BookOpenCheck],
          ] as const
        ).map(([key, label, Icon]) => (
          <button
            key={key}
            type="button"
            onClick={() => setSubTab(key)}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold ${
              subTab === key
                ? "bg-indigo-600 text-white"
                : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
            }`}
          >
            <Icon size={14} />
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: P&L & Migration */}
      {subTab === "pnl" && overview && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/60 p-4 text-xs">
            <div>
              <b>مهاجرت موجودی‌های قدیمی (`users.tokens_remaining → opening_balance`):</b>{" "}
              {overview.wallets.migrated_users} از {overview.wallets.total_users} کاربر مهاجرت شده
              (باقی‌مانده: <b>{overview.wallets.unmigrated_users}</b>)
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleReconcile()}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-3 py-1.5 text-xs font-medium"
              >
                <CheckCircle2 size={13} />
                بررسی تطبیق دفترکل
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleMigrateLegacy(true)}
                className="inline-flex items-center gap-1 rounded-xl border border-indigo-300 bg-indigo-50 text-indigo-800 px-3 py-1.5 text-xs font-medium"
              >
                <ArrowRightLeft size={13} />
                پیش‌نمایش مهاجرت
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleMigrateLegacy(false)}
                className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 text-white px-3 py-1.5 text-xs font-semibold"
              >
                اجرای مهاجرت idempotent
              </button>
            </div>
          </div>

          {migrationPreview && (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 dark:bg-indigo-950/30 p-3 text-xs">
              حالت: <b>{migrationPreview.dry_run ? "پیش‌نمایش (بدون تغییر)" : "اجراشده"}</b> · نرخ: هر{" "}
              <b>{migrationPreview.legacy_tokens_per_credit}</b> توکن = ۱ کردیت · کاربران واجد شرایط:{" "}
              <b>{migrationPreview.migrated_with_balance}</b> · مجموع کردیت افتتاحیه:{" "}
              <b>{fmtInt(migrationPreview.total_credits_granted)}</b>
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
              <div className="border-b border-slate-100 dark:border-slate-800 px-4 py-2.5 text-xs font-bold">
                هزینه واقعی به تفکیک مدل
              </div>
              <table className="w-full text-right text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/70">
                  <tr>
                    <th className="px-3 py-2">مدل</th>
                    <th className="px-3 py-2">فراخوانی</th>
                    <th className="px-3 py-2">توکن ورودی/خروجی</th>
                    <th className="px-3 py-2">هزینه (USD / تومان)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {overview.by_model.map((m) => (
                    <tr key={m.model_name}>
                      <td className="px-3 py-2 font-mono">{m.model_name}</td>
                      <td className="px-3 py-2">{m.calls}</td>
                      <td className="px-3 py-2 font-mono">
                        {fmtInt(m.tokens_in)} / {fmtInt(m.tokens_out)}
                      </td>
                      <td className="px-3 py-2 font-mono">
                        ${m.cost_usd.toFixed(4)} ({fmtInt(m.cost_toman)} ت)
                      </td>
                    </tr>
                  ))}
                  {overview.by_model.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-3 py-5 text-center text-slate-500">
                        تراکنش مصرف مدل در این بازه ثبت نشده است.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
              <div className="border-b border-slate-100 dark:border-slate-800 px-4 py-2.5 text-xs font-bold">
                هزینه واقعی به تفکیک قابلیت (`feature_key`)
              </div>
              <table className="w-full text-right text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/70">
                  <tr>
                    <th className="px-3 py-2">قابلیت</th>
                    <th className="px-3 py-2">فراخوانی</th>
                    <th className="px-3 py-2">هزینه (USD)</th>
                    <th className="px-3 py-2">معادل تومان</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {overview.by_feature.map((f) => (
                    <tr key={f.feature_key}>
                      <td className="px-3 py-2 font-mono">{f.feature_key}</td>
                      <td className="px-3 py-2">{f.calls}</td>
                      <td className="px-3 py-2 font-mono">${f.cost_usd.toFixed(4)}</td>
                      <td className="px-3 py-2">{fmtInt(f.cost_toman)}</td>
                    </tr>
                  ))}
                  {overview.by_feature.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-3 py-5 text-center text-slate-500">
                        مصرفی در این بازه ثبت نشده است.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Model Pricing Catalog & Conversion Rule */}
      {subTab === "pricing" && (
        <div className="space-y-4">
          <form
            onSubmit={handleSaveRule}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-xs font-bold">قانون پایهٔ تبدیل هزینه واقعی به AI Credit (`default`)</h3>
            <div className="grid gap-3 sm:grid-cols-5 text-xs">
              <label>
                <span className="block text-[11px] mb-1">کردیت به ازای ۱ دلار</span>
                <input
                  type="number"
                  step="any"
                  value={rCreditsPerUsd}
                  onChange={(e) => setRCreditsPerUsd(e.target.value)}
                  className="w-full rounded-lg border px-2 py-1.5"
                />
              </label>
              <label>
                <span className="block text-[11px] mb-1">ضریب حاشیه</span>
                <input
                  type="number"
                  step="0.01"
                  min="1"
                  value={rMargin}
                  onChange={(e) => setRMargin(e.target.value)}
                  className="w-full rounded-lg border px-2 py-1.5"
                />
              </label>
              <label>
                <span className="block text-[11px] mb-1">تومان به ازای هر کردیت</span>
                <input
                  type="number"
                  step="any"
                  value={rTomanPerCredit}
                  onChange={(e) => setRTomanPerCredit(e.target.value)}
                  className="w-full rounded-lg border px-2 py-1.5"
                />
              </label>
              <label>
                <span className="block text-[11px] mb-1">توکن قدیمی = ۱ کردیت</span>
                <input
                  type="number"
                  step="any"
                  value={rLegacyRatio}
                  onChange={(e) => setRLegacyRatio(e.target.value)}
                  className="w-full rounded-lg border px-2 py-1.5"
                />
              </label>
              <label>
                <span className="block text-[11px] mb-1">حداقل کسر</span>
                <input
                  type="number"
                  min="0"
                  value={rMinCharge}
                  onChange={(e) => setRMinCharge(e.target.value)}
                  className="w-full rounded-lg border px-2 py-1.5"
                />
              </label>
            </div>
            <button
              type="submit"
              disabled={busyAction}
              className="rounded-xl bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 px-3.5 py-1.5 text-xs font-semibold"
            >
              ذخیره قانون تبدیل
            </button>
          </form>

          <form
            onSubmit={handleSavePricing}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-xs font-bold">افزودن / ویرایش قیمت واقعی مدل (USD)</h3>
            <div className="grid gap-3 sm:grid-cols-4 text-xs">
              <input
                type="text"
                placeholder="شناسه مدل (مثلاً gpt-4o)"
                value={pKey}
                onChange={(e) => setPKey(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="نام نمایشی"
                value={pDisplay}
                onChange={(e) => setPDisplay(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="پروایدر (openai/anthropic/...)"
                value={pProvider}
                onChange={(e) => setPProvider(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="1"
                placeholder="نرخ دلار (تومان)"
                value={pFx}
                onChange={(e) => setPFx(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="any"
                placeholder="ورودی $/1M tok"
                value={pInUsd}
                onChange={(e) => setPInUsd(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="any"
                placeholder="خروجی $/1M tok"
                value={pOutUsd}
                onChange={(e) => setPOutUsd(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="any"
                placeholder="صوت $/min"
                value={pAudioUsd}
                onChange={(e) => setPAudioUsd(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="number"
                step="any"
                placeholder="تصویر $/unit"
                value={pImageUsd}
                onChange={(e) => setPImageUsd(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
            </div>
            <button
              type="submit"
              disabled={busyAction}
              className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 text-white px-3.5 py-1.5 text-xs font-semibold"
            >
              <Plus size={14} /> ذخیره قیمت مدل
            </button>
          </form>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70">
                <tr>
                  <th className="px-3 py-2">شناسه مدل</th>
                  <th className="px-3 py-2">عنوان</th>
                  <th className="px-3 py-2">ورودی ($/1M)</th>
                  <th className="px-3 py-2">خروجی ($/1M)</th>
                  <th className="px-3 py-2">صوت ($/min)</th>
                  <th className="px-3 py-2">تصویر ($/unit)</th>
                  <th className="px-3 py-2">نرخ ارز (تومان)</th>
                  <th className="px-3 py-2">عملیات</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {pricing.map((row) => (
                  <tr key={row.model_key}>
                    <td className="px-3 py-2 font-mono">{row.model_key}</td>
                    <td className="px-3 py-2">{row.display_name}</td>
                    <td className="px-3 py-2 font-mono">${row.input_usd_per_1m}</td>
                    <td className="px-3 py-2 font-mono">${row.output_usd_per_1m}</td>
                    <td className="px-3 py-2 font-mono">${row.audio_usd_per_min}</td>
                    <td className="px-3 py-2 font-mono">${row.image_usd_per_unit}</td>
                    <td className="px-3 py-2">{fmtInt(row.usd_to_toman_rate)}</td>
                    <td className="px-3 py-2 flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setPKey(row.model_key);
                          setPProvider(row.provider_type);
                          setPDisplay(row.display_name);
                          setPInUsd(String(row.input_usd_per_1m));
                          setPOutUsd(String(row.output_usd_per_1m));
                          setPAudioUsd(String(row.audio_usd_per_min));
                          setPImageUsd(String(row.image_usd_per_unit));
                          setPFx(String(row.usd_to_toman_rate));
                        }}
                        className="rounded border px-2 py-0.5 text-[11px]"
                      >
                        ویرایش
                      </button>
                      {row.model_key !== "default" && (
                        <button
                          type="button"
                          aria-label={`حذف ${row.model_key}`}
                          onClick={() => void handleDeletePricing(row.model_key)}
                          className="rounded p-1 text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 size={13} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: Wallets & Manual Adjustment */}
      {subTab === "wallets" && (
        <div className="space-y-4">
          <form
            onSubmit={handleAdjustWallet}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-xs font-bold">شارژ / کسر دستی کیف‌پول (با ثبت در دفترکل و idempotency_key)</h3>
            <div className="grid gap-3 sm:grid-cols-5 text-xs">
              <input
                type="text"
                placeholder="شناسه کاربر (user_id)"
                value={adjUserId}
                onChange={(e) => setAdjUserId(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <select
                value={adjDir}
                onChange={(e) => setAdjDir(e.target.value as "credit" | "debit")}
                className="rounded-lg border px-2 py-1.5"
              >
                <option value="credit">افزایش (شارژ مدیر)</option>
                <option value="debit">کسر (برداشت مدیر)</option>
              </select>
              <input
                type="number"
                min={1}
                placeholder="مقدار کردیت"
                value={adjAmount}
                onChange={(e) => setAdjAmount(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="دلیل (الزامی)"
                value={adjReason}
                onChange={(e) => setAdjReason(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
              <input
                type="text"
                placeholder="idempotency_key (اختیاری)"
                value={adjIdem}
                onChange={(e) => setAdjIdem(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              />
            </div>
            <button
              type="submit"
              disabled={busyAction}
              className="rounded-xl bg-indigo-600 text-white px-4 py-1.5 text-xs font-semibold"
            >
              ثبت سند در دفترکل
            </button>
          </form>

          <div className="flex items-center gap-2">
            <input
              type="text"
              placeholder="جستجو بر اساس شماره تلفن یا نام..."
              value={walletSearch}
              onChange={(e) => setWalletSearch(e.target.value)}
              className="w-64 rounded-xl border px-3 py-1.5 text-xs"
            />
          </div>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70">
                <tr>
                  <th className="px-3 py-2">کاربر</th>
                  <th className="px-3 py-2">موجودی فعلی</th>
                  <th className="px-3 py-2">رزرو فعال</th>
                  <th className="px-3 py-2">جمع دفترکل</th>
                  <th className="px-3 py-2">تطبیق</th>
                  <th className="px-3 py-2">انتخاب</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {wallets.map((w) => (
                  <tr key={w.id}>
                    <td className="px-3 py-2">
                      <div className="font-medium">{w.full_name || w.phone_number || w.user_id}</div>
                      <div className="text-[10px] text-slate-500 font-mono">{w.phone_number}</div>
                    </td>
                    <td className="px-3 py-2 font-mono font-bold">{fmtInt(w.balance_credits)}</td>
                    <td className="px-3 py-2 font-mono">{fmtInt(w.reserved_credits)}</td>
                    <td className="px-3 py-2 font-mono">{fmtInt(w.ledger_sum)}</td>
                    <td className="px-3 py-2">
                      {w.reconciled ? (
                        <span className="rounded-full bg-emerald-100 text-emerald-800 px-2 py-0.5 text-[10px]">
                          منطبق
                        </span>
                      ) : (
                        <span className="rounded-full bg-rose-100 text-rose-800 px-2 py-0.5 text-[10px]">
                          مغایرت
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        onClick={() => setAdjUserId(w.user_id)}
                        className="rounded border px-2 py-0.5 text-[11px]"
                      >
                        تعدیل
                      </button>
                    </td>
                  </tr>
                ))}
                {wallets.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-5 text-center text-slate-500">
                      کیف‌پولی ثبت نشده است.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: Append-only Ledger */}
      {subTab === "ledger" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="rounded-lg bg-slate-100 dark:bg-slate-800 px-3 py-1 text-slate-600 dark:text-slate-300">
              محافظت‌شده با ORM Listener و DB Trigger — ویرایش و حذف ردیف‌ها غیرممکن است.
            </span>
            <select
              value={ledgerTypeFilter}
              onChange={(e) => setLedgerTypeFilter(e.target.value)}
              className="rounded-xl border px-2.5 py-1.5 text-xs"
            >
              <option value="">همه انواع تراکنش</option>
              {Object.entries(ENTRY_TYPE_FA).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70">
                <tr>
                  <th className="px-3 py-2">نوع سند</th>
                  <th className="px-3 py-2">تغییر کردیت</th>
                  <th className="px-3 py-2">موجودی بعد</th>
                  <th className="px-3 py-2">قابلیت / مدل</th>
                  <th className="px-3 py-2">هزینه واقعی</th>
                  <th className="px-3 py-2">توضیح</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {ledger.map((row) => (
                  <tr key={row.id}>
                    <td className="px-3 py-2">{ENTRY_TYPE_FA[row.entry_type] ?? row.entry_type}</td>
                    <td
                      className={`px-3 py-2 font-mono font-bold ${
                        row.delta_credits > 0
                          ? "text-emerald-600"
                          : row.delta_credits < 0
                          ? "text-rose-600"
                          : "text-slate-500"
                      }`}
                    >
                      {row.delta_credits > 0 ? `+${row.delta_credits}` : row.delta_credits}
                    </td>
                    <td className="px-3 py-2 font-mono">{row.balance_after}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {row.feature_key || "—"} {row.model_name ? `· ${row.model_name}` : ""}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {row.cost_usd > 0 ? `$${row.cost_usd.toFixed(5)}` : "—"}
                    </td>
                    <td className="px-3 py-2 text-slate-600 dark:text-slate-300">
                      {row.description || "—"}
                    </td>
                  </tr>
                ))}
                {ledger.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                      سندی در دفترکل ثبت نشده است.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
