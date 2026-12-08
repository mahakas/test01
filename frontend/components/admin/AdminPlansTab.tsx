"use client";

import type React from "react";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Coins, Crown, LoaderCircle, RefreshCw, Save } from "lucide-react";
import { buildAuthHeaders, formatFaNumber, type BillingSettingsData } from "@/components/admin/adminTypes";
import type { PlanItem } from "@/lib/types";
import { buttonClass, cx, cardClass } from "@/components/ui";

export type AdminPlansTabProps = {
  activeToken: string | null;
  onUnauthorized: () => void;
  refreshSignal: number;
  onPlansLoaded?: (plans: PlanItem[]) => void;
};

export default function AdminPlansTab({
  activeToken,
  onUnauthorized,
  refreshSignal,
  onPlansLoaded,
}: AdminPlansTabProps) {
  const [billingSettings, setBillingSettings] = useState<BillingSettingsData>({
    token_price_per_1k_toman: 1200,
    starter_tokens: 15000,
    starter_duration_days: 7,
    starter_storage_bytes: 100 * 1024 * 1024,
  });
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [billingLoading, setBillingLoading] = useState(false);
  const [billingSaving, setBillingSaving] = useState(false);
  const [savingPlanCode, setSavingPlanCode] = useState<string | null>(null);
  const [billingMessage, setBillingMessage] = useState("");
  const [billingError, setBillingError] = useState("");

  const getActiveToken = useCallback(() => activeToken, [activeToken]);
  const lockAdminPanel = onUnauthorized;

  const fetchBillingData = useCallback(
    async (tokenOverride?: string | null) => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      setBillingLoading(true);
      setBillingError("");
      try {
        const response = await fetch("/api/v1/admin/billing", {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = (await response.json()) as {
          settings?: BillingSettingsData;
          plans?: PlanItem[];
          detail?: string;
        };
        if (!response.ok) throw new Error(payload.detail ?? "خطا در دریافت تنظیمات پلن‌ها");
        if (payload.settings) setBillingSettings(payload.settings);
        if (payload.plans) setPlans(payload.plans);
      } catch (cause) {
        setBillingError(cause instanceof Error ? cause.message : "خطا در دریافت تنظیمات");
      } finally {
        setBillingLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );



  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fetchBillingData();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [fetchBillingData, refreshSignal]);

  useEffect(() => {
    if (plans.length > 0) onPlansLoaded?.(plans);
  }, [onPlansLoaded, plans]);

  const handleSaveBillingSettings = async (event: React.FormEvent) => {
    event.preventDefault();
    const token = getActiveToken();
    setBillingSaving(true);
    setBillingError("");
    setBillingMessage("");
    try {
      const response = await fetch("/api/v1/admin/billing/settings", {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...buildAuthHeaders(token) },
        body: JSON.stringify(billingSettings),
      });
      if (response.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await response.json()) as { settings?: BillingSettingsData; detail?: string };
      if (!response.ok) throw new Error(payload.detail ?? "ذخیره تنظیمات توکن انجام نشد");
      if (payload.settings) setBillingSettings(payload.settings);
      setBillingMessage("قیمت توکن و تنظیمات هدیه ثبت‌نام با موفقیت ذخیره شد.");
    } catch (cause) {
      setBillingError(cause instanceof Error ? cause.message : "خطا در ذخیره تنظیمات");
    } finally {
      setBillingSaving(false);
    }
  };

  const handleSavePlan = async (plan: PlanItem) => {
    const token = getActiveToken();
    setSavingPlanCode(plan.code);
    setBillingError("");
    setBillingMessage("");
    try {
      const response = await fetch(`/api/v1/admin/billing/plans/${plan.code}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...buildAuthHeaders(token) },
        body: JSON.stringify({
          name: plan.name,
          description: plan.description,
          price_toman: Number(plan.price_toman),
          token_quota: Number(plan.token_quota),
          duration_days: Number(plan.duration_days),
          storage_quota_bytes: Number(plan.storage_quota_bytes || 104_857_600),
          is_active: plan.is_active,
        }),
      });
      if (response.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await response.json()) as { plan?: PlanItem; detail?: string };
      if (!response.ok) throw new Error(payload.detail ?? "ذخیره پلن انجام نشد");
      if (payload.plan) {
        setPlans((prev) => prev.map((item) => (item.code === plan.code ? payload.plan! : item)));
      }
      setBillingMessage(`تغییرات پلن «${plan.name}» با موفقیت ذخیره شد.`);
    } catch (cause) {
      setBillingError(cause instanceof Error ? cause.message : "خطا در ذخیره پلن");
    } finally {
      setSavingPlanCode(null);
    }
  };



  return (
          <div className="admin-billing-stack">
            {billingMessage && <div className="success-note admin-banner"><CheckCircle2 size={15} />{billingMessage}</div>}
            {billingError && <div className="inline-error admin-banner">{billingError}</div>}

            <section className={cardClass("admin")}>
              <div className="card-heading">
                <div>
                  <h2>قیمت پایهٔ توکن و اعتبار هدیهٔ ثبت‌نام</h2>
                  <p>ارزش معادل هر ۱٬۰۰۰ توکن مصرفی به تومان و سهمیهٔ اولیه کاربران تازه‌وارد.</p>
                </div>
                <span className="step-badge"><Coins size={14} /></span>
              </div>
              <form className="admin-form" onSubmit={handleSaveBillingSettings}>
                <div className="form-row">
                  <label className="form-field">
                    <span>قیمت هر ۱٬۰۰۰ توکن (تومان)</span>
                    <input
                      type="number"
                      min={1}
                      value={billingSettings.token_price_per_1k_toman}
                      onChange={(e) =>
                        setBillingSettings((prev) => ({
                          ...prev,
                          token_price_per_1k_toman: Number(e.target.value),
                        }))
                      }
                    />
                  </label>
                  <label className="form-field">
                    <span>توکن هدیه ثبت‌نام جدید</span>
                    <input
                      type="number"
                      min={0}
                      value={billingSettings.starter_tokens}
                      onChange={(e) =>
                        setBillingSettings((prev) => ({
                          ...prev,
                          starter_tokens: Number(e.target.value),
                        }))
                      }
                    />
                  </label>
                  <label className="form-field">
                    <span>مدت اعتبار هدیه (روز)</span>
                    <input
                      type="number"
                      min={1}
                      value={billingSettings.starter_duration_days}
                      onChange={(e) =>
                        setBillingSettings((prev) => ({
                          ...prev,
                          starter_duration_days: Number(e.target.value),
                        }))
                      }
                    />
                  </label>
                  <label className="form-field">
                    <span>فضای ذخیره هدیه (مگابایت)</span>
                    <input
                      type="number"
                      min={1}
                      max={10240}
                      value={Math.max(
                        1,
                        Math.round((billingSettings.starter_storage_bytes ?? 25 * 1024 * 1024) / (1024 * 1024))
                      )}
                      onChange={(e) =>
                        setBillingSettings((prev) => ({
                          ...prev,
                          starter_storage_bytes: Math.max(1, Number(e.target.value)) * 1024 * 1024,
                        }))
                      }
                    />
                  </label>
                </div>
                <div className="admin-inline-actions">
                  <button className={buttonClass("primary")} type="submit" disabled={billingSaving || billingLoading}>
                    {billingSaving ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
                    ذخیره تنظیمات توکن
                  </button>
                </div>
              </form>
            </section>

            <section className="admin-plans-grid">
              {plans.map((plan) => (
                <article key={plan.code} className={cardClass("admin")}>
                  <div className="card-heading">
                    <div>
                      <h2>پلن {plan.name} ({plan.code})</h2>
                      <p>تعرفه مؤثر: {formatFaNumber(plan.token_quota > 0 ? Math.round((plan.price_toman * 1000) / plan.token_quota) : 0)} تومان / ۱٬۰۰۰ توکن</p>
                    </div>
                    <label className="plan-active-toggle">
                      <input
                        type="checkbox"
                        checked={plan.is_active}
                        onChange={(e) =>
                          setPlans((prev) =>
                            prev.map((item) =>
                              item.code === plan.code ? { ...item, is_active: e.target.checked } : item
                            )
                          )
                        }
                      />
                      <span>فعال</span>
                    </label>
                  </div>
                  <div className="admin-form">
                    <label className="form-field">
                      <span>عنوان پلن</span>
                      <input
                        value={plan.name}
                        onChange={(e) =>
                          setPlans((prev) =>
                            prev.map((item) => (item.code === plan.code ? { ...item, name: e.target.value } : item))
                          )
                        }
                      />
                    </label>
                    <label className="form-field">
                      <span>قیمت پلن (تومان)</span>
                      <input
                        type="number"
                        min={0}
                        value={plan.price_toman}
                        onChange={(e) =>
                          setPlans((prev) =>
                            prev.map((item) =>
                              item.code === plan.code ? { ...item, price_toman: Number(e.target.value) } : item
                            )
                          )
                        }
                      />
                    </label>
                    <div className="form-row">
                      <label className="form-field">
                        <span>میزان توکن (سهمیه)</span>
                        <input
                          type="number"
                          min={1}
                          value={plan.token_quota}
                          onChange={(e) =>
                            setPlans((prev) =>
                              prev.map((item) =>
                                item.code === plan.code ? { ...item, token_quota: Number(e.target.value) } : item
                              )
                            )
                          }
                        />
                      </label>
                      <label className="form-field">
                        <span>زمان استفاده (روز)</span>
                        <input
                          type="number"
                          min={1}
                          value={plan.duration_days}
                          onChange={(e) =>
                            setPlans((prev) =>
                              prev.map((item) =>
                                item.code === plan.code ? { ...item, duration_days: Number(e.target.value) } : item
                              )
                            )
                          }
                        />
                      </label>
                      <label className="form-field">
                        <span>حجم فایل (مگابایت)</span>
                        <input
                          type="number"
                          min={1}
                          max={102400}
                          value={Math.max(1, Math.round((plan.storage_quota_bytes || 104_857_600) / (1024 * 1024)))}
                          onChange={(e) =>
                            setPlans((prev) =>
                              prev.map((item) =>
                                item.code === plan.code
                                  ? {
                                      ...item,
                                      storage_quota_bytes: Math.max(1, Number(e.target.value)) * 1024 * 1024,
                                    }
                                  : item
                              )
                            )
                          }
                        />
                      </label>
                    </div>
                    <label className="form-field">
                      <span>توضیحات نمایشی</span>
                      <input
                        value={plan.description}
                        onChange={(e) =>
                          setPlans((prev) =>
                            prev.map((item) =>
                              item.code === plan.code ? { ...item, description: e.target.value } : item
                            )
                          )
                        }
                      />
                    </label>
                    <button
                      type="button"
                      className={cx(buttonClass("primary"), "admin-submit")}
                      disabled={savingPlanCode === plan.code}
                      onClick={() => void handleSavePlan(plan)}
                    >
                      {savingPlanCode === plan.code ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
                      ذخیره تغییرات پلن {plan.name}
                    </button>
                  </div>
                </article>
              ))}
            </section>
          </div>
  );
}
