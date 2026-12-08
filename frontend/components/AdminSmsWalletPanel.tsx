"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  Crown,
  MessageSquare,
  PlusCircle,
  RefreshCw,
  Send,
  ShieldCheck,
  Sliders,
} from "lucide-react";

type SmsWalletItem = {
  id: number;
  owner_type: string;
  owner_id: string;
  title_fa: string;
  bucket: string;
  balance_units: number;
  reserved_units: number;
  balance_toman: number;
  low_balance_threshold_units: number;
  critical_reserve_units: number;
  is_low_balance: boolean;
  is_critical_balance: boolean;
  low_balance_alert_sent_at: string | null;
  lifetime_credited_units: number;
  lifetime_debited_units: number;
  lifetime_cost_toman: number;
  is_active: boolean;
  reconciled?: boolean;
};

type SmsOverview = {
  otp_wallet: SmsWalletItem;
  general_wallet: SmsWalletItem;
  all_platform_reconciled: boolean;
  otp_isolated: boolean;
  user_wallets_count: number;
  user_wallets_total_units: number;
  deliveries_24h: number;
  deliveries_30d_by_status: Record<string, { count: number; segments: number; cost_toman: number }>;
  deliveries_30d_by_category: Record<string, { count: number; cost_toman: number }>;
  total_spend_30d_toman: number;
  alerts: Array<{
    wallet_id: number;
    owner_id: string;
    bucket: string;
    severity: string;
    message_fa: string;
  }>;
  subscribers_by_plan: Record<string, number>;
};

type SmsLedgerItem = {
  id: string;
  wallet_id: number;
  entry_type: string;
  category: string;
  delta_units: number;
  balance_after_units: number;
  delta_toman: number;
  balance_after_toman: number;
  idempotency_key: string;
  description: string | null;
  actor: string | null;
  created_at: string | null;
};

type SmsDeliveryItem = {
  id: string;
  wallet_id: number | null;
  recipient_masked: string;
  category: string;
  purpose: string | null;
  provider: string;
  provider_message_id: string | null;
  segment_count: number;
  unit_cost_toman: number;
  total_cost_toman: number;
  status: string;
  error_detail: string | null;
  created_at: string | null;
};

type SmsTariffItem = {
  id: number;
  provider: string;
  category: string;
  cost_per_segment_toman: number;
  max_chars_fa_single: number;
  max_chars_fa_multi: number;
  max_chars_en_single: number;
  max_chars_en_multi: number;
  is_active: boolean;
  note: string | null;
};

type PlanTierRow = {
  code: string;
  canonical_code: string;
  name: string;
  price_toman: number;
  duration_days: number;
  token_quota: number;
  monthly_ai_credits: number;
  monthly_sms_quota: number;
  is_legacy: boolean;
  legacy_alias_of: string | null;
  badge_fa: string | null;
  is_active: boolean;
  subscriber_count: number;
};

type PlansSummary = {
  official_plans: PlanTierRow[];
  legacy_plans: PlanTierRow[];
  legacy_mapping: Record<string, string>;
  legacy_users_total: number;
  trial_users_total: number;
};

type MigrationReport = {
  dry_run: boolean;
  total_affected: number;
  breakdown: Record<
    string,
    { target_code: string; target_name: string; count: number; migrated: number }
  >;
};

type SubTab = "wallets" | "deliveries" | "ledger" | "tariffs" | "plans";

function fmt(n: number): string {
  return Number(n || 0).toLocaleString("fa-IR");
}

const STATUS_LABELS: Record<string, string> = {
  sent: "ارسال‌شده",
  delivered: "تحویل‌شده",
  pending: "در صف",
  failed: "ناموفق",
  refunded: "بازگشت وجه",
  blocked_low_balance: "مسدود (کمبود موجودی)",
};

const CATEGORY_LABELS: Record<string, string> = {
  otp: "OTP احراز هویت",
  security: "امنیتی",
  alert: "هشدار",
  report: "گزارش هفتگی",
  notification: "اعلان",
  promotional: "تبلیغاتی",
  system: "سیستمی",
};

const ENTRY_LABELS: Record<string, string> = {
  opening_balance: "موجودی افتتاحیه",
  topup: "شارژ کیف‌پول",
  plan_grant: "سهمیه اشتراک",
  admin_grant: "شارژ مدیریتی",
  admin_debit: "تعدیل کسر",
  reserve: "رزرو پیامک",
  refund: "بازگشت خودکار",
  transfer_in: "انتقال ورودی",
  transfer_out: "انتقال خروجی",
};

export default function AdminSmsWalletPanel({
  authHeaders,
  onUnauthorized,
}: {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
}) {
  const [subTab, setSubTab] = useState<SubTab>("wallets");
  const [overview, setOverview] = useState<SmsOverview | null>(null);
  const [wallets, setWallets] = useState<SmsWalletItem[]>([]);
  const [deliveries, setDeliveries] = useState<SmsDeliveryItem[]>([]);
  const [ledger, setLedger] = useState<SmsLedgerItem[]>([]);
  const [tariffs, setTariffs] = useState<SmsTariffItem[]>([]);
  const [plansSummary, setPlansSummary] = useState<PlansSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Forms
  const [topupWalletId, setTopupWalletId] = useState<number>(0);
  const [topupUnits, setTopupUnits] = useState("1000");
  const [topupToman, setTopupToman] = useState("250000");
  const [topupNote, setTopupNote] = useState("شارژ دوره‌ای کیف‌پول پیامک");

  const [transferUnits, setTransferUnits] = useState("250");
  const [transferDirection, setTransferDirection] = useState<"gen_to_otp" | "otp_to_gen">("gen_to_otp");

  const [testPhone, setTestPhone] = useState("09120000000");
  const [testCategory, setTestCategory] = useState("notification");
  const [testMessage, setTestMessage] = useState("پیامک آزمایشی درسیار — پایش کیف‌پول مستقل");

  const [tariffProvider, setTariffProvider] = useState("kavenegar");
  const [tariffCategory, setTariffCategory] = useState("otp");
  const [tariffCost, setTariffCost] = useState("280");
  const [tariffNote, setTariffNote] = useState("");

  const [statusFilter, setStatusFilter] = useState("");
  const [migrationReport, setMigrationReport] = useState<MigrationReport | null>(null);
  const [busy, setBusy] = useState(false);

  const apiFetch = useCallback(
    async (url: string, init?: RequestInit) => {
      // NOTE (BUG-API-01): this Response-level panel wrapper intentionally stays on
      // raw fetch (callers consume Response semantics incl. 401/403 -> onUnauthorized + throw).
      const res = await fetch(url, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          ...authHeaders,
          ...(init?.headers ?? {}),
        },
        cache: "no-store",
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized();
        throw new Error("نشست ادمین منقضی شده است.");
      }
      return res;
    },
    [authHeaders, onUnauthorized]
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const deliveryUrl = statusFilter
        ? `/api/v1/admin/sms/deliveries?limit=60&status=${encodeURIComponent(statusFilter)}`
        : "/api/v1/admin/sms/deliveries?limit=60";
      const [ovRes, wRes, dRes, lRes, tRes, pRes] = await Promise.all([
        apiFetch("/api/v1/admin/sms/overview"),
        apiFetch("/api/v1/admin/sms/wallets?limit=50"),
        apiFetch(deliveryUrl),
        apiFetch("/api/v1/admin/sms/ledger?limit=60"),
        apiFetch("/api/v1/admin/sms/tariffs"),
        apiFetch("/api/v1/admin/sms/plans/summary"),
      ]);
      if (!ovRes.ok) throw new Error("خطا در دریافت نمای کلی کیف‌پول پیامک");
      const ov = (await ovRes.json()) as SmsOverview;
      setOverview(ov);
      setTopupWalletId((prev) => prev || ov.otp_wallet.id);

      if (wRes.ok) {
        const wj = (await wRes.json()) as { items: SmsWalletItem[] };
        setWallets(wj.items || []);
      }
      if (dRes.ok) {
        const dj = (await dRes.json()) as { items: SmsDeliveryItem[] };
        setDeliveries(dj.items || []);
      }
      if (lRes.ok) {
        const lj = (await lRes.json()) as { items: SmsLedgerItem[] };
        setLedger(lj.items || []);
      }
      if (tRes.ok) {
        const tj = (await tRes.json()) as { items: SmsTariffItem[] };
        setTariffs(tj.items || []);
      }
      if (pRes.ok) {
        setPlansSummary((await pRes.json()) as PlansSummary);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بارگذاری اطلاعات");
    } finally {
      setLoading(false);
    }
  }, [apiFetch, statusFilter]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadAll();
    });
    return () => {
      cancelled = true;
    };
  }, [loadAll]);

  async function handleTopup(e: React.FormEvent) {
    e.preventDefault();
    if (!topupWalletId) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const units = Number.parseInt(topupUnits, 10);
      const toman = Number.parseInt(topupToman || "0", 10);
      const res = await apiFetch("/api/v1/admin/sms/wallets/topup", {
        method: "POST",
        body: JSON.stringify({
          wallet_id: topupWalletId,
          delta_units: units,
          delta_toman: toman,
          entry_type: units >= 0 ? "topup" : "admin_debit",
          description: topupNote,
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) throw new Error(body?.detail || "شارژ کیف‌پول پیامک ناموفق بود.");
      setNotice("تراکنش کیف‌پول پیامک با موفقیت در دفترکل ثبت شد.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطای ثبت شارژ");
    } finally {
      setBusy(false);
    }
  }

  async function handleTransfer(e: React.FormEvent) {
    e.preventDefault();
    if (!overview) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const units = Number.parseInt(transferUnits, 10);
      const sourceId =
        transferDirection === "gen_to_otp"
          ? overview.general_wallet.id
          : overview.otp_wallet.id;
      const targetId =
        transferDirection === "gen_to_otp"
          ? overview.otp_wallet.id
          : overview.general_wallet.id;
      const res = await apiFetch("/api/v1/admin/sms/wallets/transfer", {
        method: "POST",
        body: JSON.stringify({
          source_wallet_id: sourceId,
          target_wallet_id: targetId,
          units,
          note:
            transferDirection === "gen_to_otp"
              ? "تقویت بودجه حیاتی OTP از استخر عمومی"
              : "انتقال از OTP به استخر عمومی",
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) throw new Error(body?.detail || "انتقال ناموفق بود.");
      setNotice(`${fmt(units)} واحد پیامک به‌صورت اتمیک منتقل شد.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطای انتقال");
    } finally {
      setBusy(false);
    }
  }

  async function handleTestSend(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/admin/sms/test-send", {
        method: "POST",
        body: JSON.stringify({
          phone_number: testPhone,
          category: testCategory,
          message: testMessage,
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) throw new Error(body?.detail || "ارسال آزمایشی ناموفق بود.");
      setNotice(
        `پیامک آزمایشی ثبت شد (${body.delivery.segment_count} بخش · هزینه ${fmt(
          body.delivery.total_cost_toman
        )} تومان · پروایدر ${body.provider}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ارسال آزمایشی");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpsertTariff(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/admin/sms/tariffs", {
        method: "PUT",
        body: JSON.stringify({
          provider: tariffProvider,
          category: tariffCategory,
          cost_per_segment_toman: Number.parseInt(tariffCost, 10),
          note: tariffNote || undefined,
          is_active: true,
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) throw new Error(body?.detail || "ذخیره تعرفه ناموفق بود.");
      setNotice("تعرفه پیامک با موفقیت ذخیره شد.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ذخیره تعرفه");
    } finally {
      setBusy(false);
    }
  }

  async function handleMigrateLegacy(dryRun: boolean) {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/admin/sms/plans/migrate-legacy", {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun, include_trial_to_gift: false }),
      });
      const body = (await res.json().catch(() => null)) as MigrationReport & { detail?: string };
      if (!res.ok) throw new Error(body?.detail || "خطا در مهاجرت پلن‌ها");
      setMigrationReport(body);
      setNotice(
        dryRun
          ? `پیش‌نمایش مهاجرت: ${fmt(body.total_affected)} کاربر روی پلن‌های قدیمی شناسایی شد.`
          : `مهاجرت ایمن انجام شد: ${fmt(body.total_affected)} کاربر به پلن‌های رسمی منتقل شدند.`
      );
      if (!dryRun) await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطای مهاجرت");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section dir="rtl" className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold flex items-center gap-2">
            <MessageSquare size={20} className="text-indigo-600" />
            کیف‌پول مستقل پیامک (SMS Wallet) و بسته‌های ۴گانه اشتراک
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            جداسازی سخت بودجه حیاتی OTP از پیامک‌های عمومی/تبلیغاتی، کسر و بازگشت اتمیک و دفترکل فقط‌افزودنی.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          disabled={loading || busy}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          به‌روزرسانی
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {overview?.alerts && overview.alerts.length > 0 && (
        <div className="space-y-2">
          {overview.alerts.map((a) => (
            <div
              key={a.wallet_id}
              role="alert"
              className="flex items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900"
            >
              <AlertTriangle size={16} />
              <span>{a.message_fa}</span>
            </div>
          ))}
        </div>
      )}

      {overview && (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-emerald-200 bg-white dark:bg-slate-900 p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                <ShieldCheck size={14} /> استخر حیاتی OTP
              </span>
              {overview.otp_wallet.reconciled && (
                <span className="text-[10px] text-emerald-600">تطبیق‌شده</span>
              )}
            </div>
            <div className="mt-1 text-2xl font-bold">{fmt(overview.otp_wallet.balance_units)} واحد</div>
            <div className="mt-1 text-[11px] text-slate-500">
              معادل {fmt(overview.otp_wallet.balance_toman)} تومان · هشدار ≤{" "}
              {fmt(overview.otp_wallet.low_balance_threshold_units)}
            </div>
          </div>

          <div className="rounded-2xl border border-indigo-200 bg-white dark:bg-slate-900 p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span className="inline-flex items-center gap-1 font-medium text-indigo-700">
                <MessageSquare size={14} /> استخر عمومی و تبلیغاتی
              </span>
              {overview.general_wallet.reconciled && (
                <span className="text-[10px] text-emerald-600">تطبیق‌شده</span>
              )}
            </div>
            <div className="mt-1 text-2xl font-bold">{fmt(overview.general_wallet.balance_units)} واحد</div>
            <div className="mt-1 text-[11px] text-slate-500">
              رزرو حفاظتی: {fmt(overview.general_wallet.critical_reserve_units)} ·{" "}
              {fmt(overview.general_wallet.balance_toman)} تومان
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
            <div className="text-xs text-slate-500">هزینه ۳۰ روز اخیر پیامک</div>
            <div className="mt-1 text-2xl font-bold">{fmt(overview.total_spend_30d_toman)} تومان</div>
            <div className="mt-1 text-[11px] text-slate-500">
              ۲۴ ساعت گذشته: {fmt(overview.deliveries_24h)} پیامک
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
            <div className="text-xs text-slate-500">سهمیه پیامک کاربران</div>
            <div className="mt-1 text-2xl font-bold">{fmt(overview.user_wallets_total_units)} واحد</div>
            <div className="mt-1 text-[11px] text-emerald-600 inline-flex items-center gap-1">
              <CheckCircle2 size={12} /> {fmt(overview.user_wallets_count)} کیف‌پول فعال · OTP ایزوله
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-700 pb-2">
        {(
          [
            ["wallets", "کیف‌پول‌ها و شارژ"],
            ["deliveries", "گزارش تحویل (۱۰۰٪)"],
            ["ledger", "دفترکل فقط‌افزودنی"],
            ["tariffs", "تعرفه‌های پروایدر"],
            ["plans", "بسته‌های ۴گانه و مهاجرت"],
          ] as Array<[SubTab, string]>
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setSubTab(key)}
            className={`rounded-xl px-3 py-1.5 text-xs font-medium transition ${
              subTab === key
                ? "bg-indigo-600 text-white"
                : "border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {subTab === "wallets" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <form
            onSubmit={handleTopup}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <PlusCircle size={16} className="text-emerald-600" /> شارژ / تعدیل کیف‌پول
            </h3>
            <label className="block text-xs space-y-1">
              <span>کیف‌پول هدف</span>
              <select
                value={topupWalletId}
                onChange={(e) => setTopupWalletId(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
              >
                {wallets.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.title_fa} ({w.owner_type === "platform" ? w.owner_id : w.owner_id.slice(0, 8)}) —{" "}
                    {fmt(w.balance_units)}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-xs space-y-1">
                <span>تعداد واحد (+/-)</span>
                <input
                  type="number"
                  value={topupUnits}
                  onChange={(e) => setTopupUnits(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                  required
                />
              </label>
              <label className="block text-xs space-y-1">
                <span>مبلغ (تومان)</span>
                <input
                  type="number"
                  value={topupToman}
                  onChange={(e) => setTopupToman(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                />
              </label>
            </div>
            <label className="block text-xs space-y-1">
              <span>شرح سند</span>
              <input
                type="text"
                value={topupNote}
                onChange={(e) => setTopupNote(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                required
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-xl bg-emerald-600 py-2 text-xs font-semibold text-white disabled:opacity-50"
            >
              ثبت در دفترکل
            </button>
          </form>

          <form
            onSubmit={handleTransfer}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <ArrowLeftRight size={16} className="text-indigo-600" /> انتقال بین استخرها
            </h3>
            <label className="block text-xs space-y-1">
              <span>مسیر انتقال</span>
              <select
                value={transferDirection}
                onChange={(e) =>
                  setTransferDirection(e.target.value as "gen_to_otp" | "otp_to_gen")
                }
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
              >
                <option value="gen_to_otp">عمومی ← بودجه حیاتی OTP</option>
                <option value="otp_to_gen">بودجه حیاتی OTP ← عمومی</option>
              </select>
            </label>
            <label className="block text-xs space-y-1">
              <span>تعداد واحد</span>
              <input
                type="number"
                min={1}
                value={transferUnits}
                onChange={(e) => setTransferUnits(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                required
              />
            </label>
            <button
              type="submit"
              disabled={busy || !overview}
              className="w-full rounded-xl bg-indigo-600 py-2 text-xs font-semibold text-white disabled:opacity-50"
            >
              اجرای انتقال اتمیک
            </button>
          </form>

          <form
            onSubmit={handleTestSend}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <Send size={16} className="text-sky-600" /> ارسال آزمایشی ردیابی‌شده
            </h3>
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-xs space-y-1">
                <span>موبایل گیرنده</span>
                <input
                  type="text"
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                  required
                />
              </label>
              <label className="block text-xs space-y-1">
                <span>دسته پیامک</span>
                <select
                  value={testCategory}
                  onChange={(e) => setTestCategory(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                >
                  <option value="otp">OTP (استخر حیاتی)</option>
                  <option value="notification">اعلان (عمومی)</option>
                  <option value="report">گزارش هفتگی (عمومی)</option>
                  <option value="promotional">تبلیغاتی (مقید به رزرو)</option>
                </select>
              </label>
            </div>
            <label className="block text-xs space-y-1">
              <span>متن پیامک</span>
              <input
                type="text"
                value={testMessage}
                onChange={(e) => setTestMessage(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                required
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-xl bg-sky-600 py-2 text-xs font-semibold text-white disabled:opacity-50"
            >
              ارسال و ثبت هزینه
            </button>
          </form>
        </div>
      )}

      {subTab === "deliveries" && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-xs">
            <span>فیلتر وضعیت:</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1 bg-transparent"
            >
              <option value="">همه</option>
              <option value="sent">ارسال‌شده</option>
              <option value="refunded">بازگشت وجه</option>
              <option value="blocked_low_balance">مسدود (کمبود موجودی)</option>
              <option value="failed">ناموفق</option>
            </select>
          </div>
          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                <tr>
                  <th className="p-2.5 text-right">گیرنده</th>
                  <th className="p-2.5 text-right">دسته</th>
                  <th className="p-2.5 text-right">پروایدر</th>
                  <th className="p-2.5 text-right">بخش</th>
                  <th className="p-2.5 text-right">هزینه (تومان)</th>
                  <th className="p-2.5 text-right">وضعیت</th>
                </tr>
              </thead>
              <tbody>
                {deliveries.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-4 text-center text-slate-500">
                      هنوز پیامکی ثبت نشده است.
                    </td>
                  </tr>
                ) : (
                  deliveries.map((d) => (
                    <tr key={d.id} className="border-t border-slate-100 dark:border-slate-800">
                      <td className="p-2.5 font-mono">{d.recipient_masked}</td>
                      <td className="p-2.5">{CATEGORY_LABELS[d.category] || d.category}</td>
                      <td className="p-2.5">{d.provider}</td>
                      <td className="p-2.5">{fmt(d.segment_count)}</td>
                      <td className="p-2.5">{fmt(d.total_cost_toman)}</td>
                      <td className="p-2.5">{STATUS_LABELS[d.status] || d.status}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "ledger" && (
        <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              <tr>
                <th className="p-2.5 text-right">کیف‌پول</th>
                <th className="p-2.5 text-right">نوع سند</th>
                <th className="p-2.5 text-right">تغییر واحد</th>
                <th className="p-2.5 text-right">مانده واحد</th>
                <th className="p-2.5 text-right">تغییر تومان</th>
                <th className="p-2.5 text-right">شرح</th>
              </tr>
            </thead>
            <tbody>
              {ledger.map((row) => (
                <tr key={row.id} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="p-2.5">#{row.wallet_id}</td>
                  <td className="p-2.5">{ENTRY_LABELS[row.entry_type] || row.entry_type}</td>
                  <td
                    className={`p-2.5 font-semibold ${
                      row.delta_units >= 0 ? "text-emerald-600" : "text-rose-600"
                    }`}
                  >
                    {row.delta_units >= 0 ? `+${fmt(row.delta_units)}` : fmt(row.delta_units)}
                  </td>
                  <td className="p-2.5">{fmt(row.balance_after_units)}</td>
                  <td className="p-2.5">{fmt(row.delta_toman)}</td>
                  <td className="p-2.5 text-slate-600 dark:text-slate-300">{row.description || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {subTab === "tariffs" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <form
            onSubmit={handleUpsertTariff}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <Sliders size={16} className="text-indigo-600" /> افزودن / ویرایش تعرفه
            </h3>
            <label className="block text-xs space-y-1">
              <span>پروایدر</span>
              <select
                value={tariffProvider}
                onChange={(e) => setTariffProvider(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
              >
                <option value="kavenegar">kavenegar</option>
                <option value="sms_ir">sms_ir</option>
                <option value="webhook">webhook</option>
                <option value="demo">demo</option>
                <option value="*">* (پشتیبان)</option>
              </select>
            </label>
            <label className="block text-xs space-y-1">
              <span>دسته</span>
              <select
                value={tariffCategory}
                onChange={(e) => setTariffCategory(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
              >
                <option value="otp">otp</option>
                <option value="security">security</option>
                <option value="alert">alert</option>
                <option value="report">report</option>
                <option value="notification">notification</option>
                <option value="promotional">promotional</option>
                <option value="*">* (همه)</option>
              </select>
            </label>
            <label className="block text-xs space-y-1">
              <span>هزینه هر بخش (تومان)</span>
              <input
                type="number"
                min={0}
                value={tariffCost}
                onChange={(e) => setTariffCost(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
                required
              />
            </label>
            <label className="block text-xs space-y-1">
              <span>توضیح</span>
              <input
                type="text"
                value={tariffNote}
                onChange={(e) => setTariffNote(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1.5 bg-transparent"
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-xl bg-indigo-600 py-2 text-xs font-semibold text-white disabled:opacity-50"
            >
              ذخیره تعرفه
            </button>
          </form>

          <div className="lg:col-span-2 overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                <tr>
                  <th className="p-2.5 text-right">پروایدر</th>
                  <th className="p-2.5 text-right">دسته</th>
                  <th className="p-2.5 text-right">قیمت/بخش (تومان)</th>
                  <th className="p-2.5 text-right">آستانه فارسی</th>
                  <th className="p-2.5 text-right">یادداشت</th>
                </tr>
              </thead>
              <tbody>
                {tariffs.map((t) => (
                  <tr key={t.id} className="border-t border-slate-100 dark:border-slate-800">
                    <td className="p-2.5 font-mono">{t.provider}</td>
                    <td className="p-2.5">{t.category === "*" ? "همه (*)" : t.category}</td>
                    <td className="p-2.5 font-semibold">{fmt(t.cost_per_segment_toman)}</td>
                    <td className="p-2.5">
                      {fmt(t.max_chars_fa_single)} / {fmt(t.max_chars_fa_multi)}
                    </td>
                    <td className="p-2.5 text-slate-500">{t.note || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "plans" && plansSummary && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {plansSummary.official_plans.map((p) => (
              <div
                key={p.code}
                className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm inline-flex items-center gap-1">
                    <Crown size={14} className="text-amber-500" /> {p.name}
                  </span>
                  <span className="text-[10px] rounded-full bg-indigo-50 text-indigo-700 px-2 py-0.5">
                    {fmt(p.subscriber_count)} کاربر
                  </span>
                </div>
                <div className="text-lg font-extrabold">
                  {p.price_toman === 0 ? "رایگان" : `${fmt(p.price_toman)} تومان`}
                </div>
                <div className="text-[11px] text-slate-500">
                  AI Credit: <b>{fmt(p.monthly_ai_credits)}</b> · پیامک:{" "}
                  <b>{fmt(p.monthly_sms_quota)}</b> · {fmt(p.duration_days)} روز
                </div>
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-amber-200 bg-amber-50/70 dark:bg-slate-900 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold">نگاشت ایمن و مهاجرت مشترکین پلن‌های قدیمی</h3>
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  نگاشت فعال: <code>normal → basic</code> · <code>pro → professional</code> ·{" "}
                  <code>vip → premium</code> (موجودی و تاریخ انقضا بدون تغییر حفظ می‌شود). تعداد فعلی:{" "}
                  <b>{fmt(plansSummary.legacy_users_total)}</b> کاربر.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleMigrateLegacy(true)}
                  className="rounded-xl border border-amber-500 px-3 py-1.5 text-xs font-semibold text-amber-800"
                >
                  پیش‌نمایش مهاجرت (Dry-run)
                </button>
                <button
                  type="button"
                  disabled={busy || plansSummary.legacy_users_total === 0}
                  onClick={() => void handleMigrateLegacy(false)}
                  className="rounded-xl bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                >
                  اجرای مهاجرت ایمن
                </button>
              </div>
            </div>
            {migrationReport && (
              <div className="rounded-xl bg-white dark:bg-slate-800 p-3 text-xs space-y-1">
                <div className="font-semibold">
                  {migrationReport.dry_run ? "نتیجه پیش‌نمایش:" : "نتیجه مهاجرت نهایی:"}{" "}
                  {fmt(migrationReport.total_affected)} کاربر
                </div>
                <div className="flex flex-wrap gap-3 text-slate-600 dark:text-slate-300">
                  {Object.entries(migrationReport.breakdown).map(([oldCode, info]) => (
                    <span key={oldCode}>
                      {oldCode} → {info.target_code}: {fmt(info.count)} (منتقل‌شده: {fmt(info.migrated)})
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
