"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  LayoutGrid,
  LoaderCircle,
  Lock,
  RefreshCw,
  Save,
  Unlock,
} from "lucide-react";
import { api, ApiError } from "@/lib/apiClient";
import type {  AdminWidgetDefinition,
  AdminWidgetPreviewItem,
  AdminWidgetsPayload,
} from "@/lib/dashboardWidgets";
import { buttonClass, cardClass } from "@/components/ui";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

type WidgetDraft = {
  title_fa: string;
  is_enabled: boolean;
  is_pinned: boolean;
  default_column: 1 | 2 | 3;
  default_span: 1 | 2 | 3;
  default_order: number;
  required_capability: string;
  allowed_roles: string[];
  allowed_plans: string[];
};

const ROLE_LABELS: Record<string, string> = {
  student: "دانش‌آموز",
  teacher: "معلم",
  guardian: "والد / ولی",
  moderator: "ناظر",
  admin: "ادمین",
  super_admin: "مدیر ارشد",
};

const HIDDEN_REASON_LABELS: Record<string, string> = {
  disabled_globally: "غیرفعال سراسری",
  disabled_for_role: "غیرفعال برای این نقش",
  role_restricted: "محدودیت نقش",
  plan_restricted: "محدودیت پلن",
  capability_disabled: "قابلیت مرتبط غیرفعال است",
  capability_missing: "قابلیت مرتبط یافت نشد",
};

function makeDraft(w: AdminWidgetDefinition): WidgetDraft {
  return {
    title_fa: w.title_fa,
    is_enabled: w.is_enabled,
    is_pinned: w.is_pinned,
    default_column: w.default_column,
    default_span: w.default_span,
    default_order: w.default_order,
    required_capability: w.required_capability ?? "",
    allowed_roles: [...w.allowed_roles],
    allowed_plans: [...w.allowed_plans],
  };
}

export default function AdminWidgetsPanel({ authHeaders, onUnauthorized }: Props) {
  const [payload, setPayload] = useState<AdminWidgetsPayload | null>(null);
  const [drafts, setDrafts] = useState<Record<string, WidgetDraft>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [feedbackByKey, setFeedbackByKey] = useState<Record<string, { ok: boolean; text: string }>>({});

  const [previewRole, setPreviewRole] = useState("student");
  const [previewPlan, setPreviewPlan] = useState("trial");
  const [previewItems, setPreviewItems] = useState<AdminWidgetPreviewItem[] | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  const loadWidgets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      let data: AdminWidgetsPayload;
      try {
        data = await api.get<AdminWidgetsPayload>("/api/v1/admin/widgets", {
          headers: authHeaders,
          fallbackMessage: "بارگذاری فهرست ویجت‌ها ناموفق بود.",
        });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          onUnauthorized();
          return;
        }
        if (e instanceof ApiError && e.kind === "network") {
          setError("خطای شبکه هنگام دریافت تنظیمات ویجت‌ها.");
          return;
        }
        setError(e instanceof Error ? e.message : "بارگذاری فهرست ویجت‌ها ناموفق بود.");
        return;
      }
      if (!Array.isArray(data.widgets)) {
        setError("بارگذاری فهرست ویجت‌ها ناموفق بود.");
        return;
      }
      setPayload(data);
      const nextDrafts: Record<string, WidgetDraft> = {};
      for (const w of data.widgets) {
        nextDrafts[w.key] = makeDraft(w);
      }
      setDrafts(nextDrafts);
    } catch {
      setError("خطای شبکه هنگام دریافت تنظیمات ویجت‌ها.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, onUnauthorized]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadWidgets();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadWidgets]);

  const handleLoadPreview = async () => {
    setPreviewLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ preview_role: previewRole, preview_plan: previewPlan });
      let body: AdminWidgetsPayload;
      try {
        body = await api.get<AdminWidgetsPayload>(`/api/v1/admin/widgets?${qs.toString()}`, {
          headers: authHeaders,
          fallbackMessage: "دریافت پیش‌نمایش نقش ناموفق بود.",
        });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          onUnauthorized();
          return;
        }
        if (e instanceof ApiError && e.kind === "network") {
          setError("خطای شبکه هنگام دریافت پیش‌نمایش ساختار نقش.");
          return;
        }
        setError(e instanceof Error ? e.message : "دریافت پیش‌نمایش نقش ناموفق بود.");
        return;
      }
      setPreviewItems(body.preview ?? []);
    } catch {
      setError("خطای شبکه هنگام دریافت پیش‌نمایش ساختار نقش.");
    } finally {
      setPreviewLoading(false);
    }
  };

  const updateDraft = (key: string, patch: Partial<WidgetDraft>) => {
    setDrafts((prev) => {
      const current = prev[key];
      if (!current) return prev;
      return { ...prev, [key]: { ...current, ...patch } };
    });
  };

  const toggleListValue = (key: string, field: "allowed_roles" | "allowed_plans", value: string) => {
    setDrafts((prev) => {
      const current = prev[key];
      if (!current) return prev;
      const list = current[field];
      const exists = list.includes(value);
      const next = exists ? list.filter((v) => v !== value) : [...list, value];
      return { ...prev, [key]: { ...current, [field]: next } };
    });
  };

  const handleSaveWidget = async (key: string) => {
    const draft = drafts[key];
    if (!draft) return;
    setSavingKey(key);
    setFeedbackByKey((prev) => {
      const copy = { ...prev };
      delete copy[key];
      return copy;
    });
    try {
      let body: { widget?: AdminWidgetDefinition };
      try {
        body = await api.put(`/api/v1/admin/widgets/${encodeURIComponent(key)}`, {
          title_fa: draft.title_fa.trim(),
          is_enabled: draft.is_enabled,
          is_pinned: draft.is_pinned,
          default_column: draft.default_column,
          default_span: draft.default_span,
          default_order: draft.default_order,
          required_capability: draft.required_capability || null,
          allowed_roles: draft.allowed_roles,
          allowed_plans: draft.allowed_plans,
        }, {
          headers: authHeaders,
          fallbackMessage: "ذخیرهٔ تنظیمات ویجت ناموفق بود.",
        });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          onUnauthorized();
          return;
        }
        setFeedbackByKey((prev) => ({
          ...prev,
          [key]: {
            ok: false,
            text: e instanceof ApiError && e.kind === "network"
              ? "خطای شبکه هنگام ذخیرهٔ ویجت."
              : e instanceof Error
                ? e.message
                : "ذخیرهٔ تنظیمات ویجت ناموفق بود.",
          },
        }));
        return;
      }
      if (!body?.widget) {
        setFeedbackByKey((prev) => ({
          ...prev,
          [key]: { ok: false, text: "ذخیرهٔ تنظیمات ویجت ناموفق بود." },
        }));
        return;
      }
      const updated = body.widget;
      setPayload((prev) => {
        if (!prev) return prev;
        const nextList = prev.widgets
          .map((item) => (item.key === updated.key ? updated : item))
          .sort((a, b) => a.default_order - b.default_order || a.key.localeCompare(b.key));
        return { ...prev, widgets: nextList };
      });
      setDrafts((prev) => ({ ...prev, [updated.key]: makeDraft(updated) }));
      setFeedbackByKey((prev) => ({
        ...prev,
        [key]: { ok: true, text: "تغییرات ذخیره و در گزارش ممیزی ثبت شد." },
      }));
      if (previewItems !== null) {
        void handleLoadPreview();
      }
    } catch {
      setFeedbackByKey((prev) => ({
        ...prev,
        [key]: { ok: false, text: "خطای شبکه هنگام ذخیرهٔ ویجت." },
      }));
    } finally {
      setSavingKey(null);
    }
  };

  const widgets = payload?.widgets ?? [];
  const enabledCount = widgets.filter((w) => w.is_enabled).length;
  const pinnedCount = widgets.filter((w) => w.is_pinned).length;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Header & Summary */}
      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2 style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
              <LayoutGrid size={18} />
              مدیریت ویجت‌های داشبورد (`/app`)
            </h2>
            <p>
              فعال/غیرفعال‌سازی، قفل‌کردن (`is_pinned`)، ترتیب و ستون پیش‌فرض و محدودیت نقش/بسته برای
              هر ۱۱ ویجت واقعی داشبورد. هر تغییر فوراً در <code>GET /api/v1/dashboard/widgets</code>{" "}
              اعمال و در <code>admin_action_logs</code> ثبت می‌شود.
            </p>
          </div>
          <button
            type="button"
            className={buttonClass("outline")}
            onClick={() => void loadWidgets()}
            disabled={loading}
          >
            {loading ? <LoaderCircle className="spin" size={14} /> : <RefreshCw size={14} />}
            <span>بروزرسانی</span>
          </button>
        </div>

        {payload && (
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: "0.88rem" }}>
            <span className="step-badge">کل ویجت‌ها: {widgets.length}</span>
            <span className="step-badge">فعال: {enabledCount}</span>
            <span className="step-badge">قفل‌شده (ثابت): {pinnedCount}</span>
          </div>
        )}

        {error && (
          <div className="inline-error" role="alert" style={{ marginTop: 12, display: "flex", gap: 6, alignItems: "center" }}>
            <AlertCircle size={15} />
            <span>{error}</span>
          </div>
        )}
      </section>

      {/* Role/Plan Live Preview */}
      {payload && (
        <section className={cardClass("admin")} aria-label="پیش‌نمایش ساختار داشبورد بر اساس نقش">
          <div className="card-heading">
            <div>
              <h3 style={{ margin: 0, display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Eye size={16} />
                پیش‌نمایش ساختار هر نقش و پلن
              </h3>
              <p style={{ margin: "4px 0 0", fontSize: "0.85rem", opacity: 0.8 }}>
                بررسی زندهٔ ویجت‌های نمایان و دلیل پنهان‌شدن هر ویجت از سمت سرور.
              </p>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: "0.85rem" }}>
                نقش:
                <select
                  aria-label="نقش پیش‌نمایش"
                  value={previewRole}
                  onChange={(e) => setPreviewRole(e.target.value)}
                >
                  {payload.known_roles.map((r) => (
                    <option key={r} value={r}>
                      {ROLE_LABELS[r] ?? r}
                    </option>
                  ))}
                </select>
              </label>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: "0.85rem" }}>
                پلن:
                <select
                  aria-label="پلن پیش‌نمایش"
                  value={previewPlan}
                  onChange={(e) => setPreviewPlan(e.target.value)}
                >
                  {payload.known_plans.map((p) => (
                    <option key={p.code} value={p.code}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className={buttonClass("outline")}
                onClick={() => void handleLoadPreview()}
                disabled={previewLoading}
              >
                {previewLoading ? <LoaderCircle className="spin" size={14} /> : <Eye size={14} />}
                <span>پیش‌نمایش نقش</span>
              </button>
            </div>
          </div>

          {previewItems && (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(210px, 1fr))",
                gap: 10,
                marginTop: 12,
              }}
            >
              {previewItems.map((it) => (
                <div
                  key={it.key}
                  style={{
                    padding: "10px 12px",
                    borderRadius: 10,
                    border: "1px solid var(--border, #e2e8f0)",
                    opacity: it.visible ? 1 : 0.55,
                    fontSize: "0.84rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                    <strong>{it.title_fa}</strong>
                    <span>{it.is_pinned ? "🔒" : ""}</span>
                  </div>
                  <div style={{ fontSize: "0.78rem", opacity: 0.78, marginTop: 4 }}>
                    {it.visible
                      ? `نمایش · ستون ${it.column} · ترتیب ${it.order}`
                      : `مخفی (${HIDDEN_REASON_LABELS[it.hidden_reason ?? ""] ?? it.hidden_reason})`}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Widget Editor Cards */}
      {loading && !payload ? (
        <section className={cardClass("admin")}>
          <div className="review-loading">
            <LoaderCircle className="spin" size={16} />
            <span>در حال بارگذاری ویجت‌ها…</span>
          </div>
        </section>
      ) : (
        widgets.map((w) => {
          const draft = drafts[w.key];
          if (!draft) return null;
          const fb = feedbackByKey[w.key];
          const isSaving = savingKey === w.key;

          return (
            <section
              key={w.key}
              className={cardClass("admin")}
              data-admin-widget={w.key}
              aria-label={`تنظیمات ویجت ${w.title_fa}`}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: 12,
                  flexWrap: "wrap",
                  marginBottom: 12,
                }}
              >
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>{w.title_fa}</strong>
                    <code dir="ltr" style={{ fontSize: "0.78rem", opacity: 0.75 }}>
                      {w.key}
                    </code>
                    {w.required_capability && (
                      <span className="step-badge" dir="ltr">
                        cap: {w.required_capability}
                        {w.required_capability_enabled === false ? " (OFF)" : ""}
                      </span>
                    )}
                  </div>
                  <p style={{ margin: "4px 0 0", fontSize: "0.84rem", opacity: 0.8 }}>
                    {w.description_fa}
                  </p>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: "0.85rem", cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={draft.is_enabled}
                      onChange={(e) => updateDraft(w.key, { is_enabled: e.target.checked })}
                      aria-label={`فعال‌بودن ${w.title_fa}`}
                    />
                    <span>{draft.is_enabled ? "فعال" : "غیرفعال"}</span>
                  </label>

                  <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: "0.85rem", cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={draft.is_pinned}
                      onChange={(e) => updateDraft(w.key, { is_pinned: e.target.checked })}
                      aria-label={`قفل‌بودن ${w.title_fa}`}
                    />
                    {draft.is_pinned ? <Lock size={13} /> : <Unlock size={13} />}
                    <span>قفل (غیرقابل مخفی)</span>
                  </label>
                </div>
              </div>

              <div className="form-row" style={{ gap: 12, flexWrap: "wrap" }}>
                <label className="form-field" style={{ flex: "1 1 180px" }}>
                  <span>عنوان فارسی</span>
                  <input
                    type="text"
                    value={draft.title_fa}
                    onChange={(e) => updateDraft(w.key, { title_fa: e.target.value })}
                  />
                </label>

                <label className="form-field" style={{ flex: "0 1 110px" }}>
                  <span>ستون (۱ تا ۳)</span>
                  <select
                    aria-label={`ستون پیش‌فرض ${w.title_fa}`}
                    value={draft.default_column}
                    onChange={(e) =>
                      updateDraft(w.key, {
                        default_column: Number(e.target.value) as 1 | 2 | 3,
                      })
                    }
                  >
                    <option value={1}>۱</option>
                    <option value={2}>۲</option>
                    <option value={3}>۳</option>
                  </select>
                </label>

                <label className="form-field" style={{ flex: "0 1 110px" }}>
                  <span>عرض (span)</span>
                  <select
                    aria-label={`عرض ${w.title_fa}`}
                    value={draft.default_span}
                    onChange={(e) =>
                      updateDraft(w.key, {
                        default_span: Number(e.target.value) as 1 | 2 | 3,
                      })
                    }
                  >
                    <option value={1}>۱ ستون</option>
                    <option value={2}>۲ ستون</option>
                    <option value={3}>تمام عرض</option>
                  </select>
                </label>

                <label className="form-field" style={{ flex: "0 1 110px" }}>
                  <span>ترتیب نمایش</span>
                  <input
                    type="number"
                    min={0}
                    max={10000}
                    aria-label={`ترتیب ${w.title_fa}`}
                    value={draft.default_order}
                    onChange={(e) =>
                      updateDraft(w.key, { default_order: Math.max(0, Number(e.target.value) || 0) })
                    }
                  />
                </label>

                <label className="form-field" style={{ flex: "1 1 180px" }}>
                  <span>قابلیت پیش‌نیاز</span>
                  <select
                    aria-label={`قابلیت پیش‌نیاز ${w.title_fa}`}
                    value={draft.required_capability}
                    onChange={(e) => updateDraft(w.key, { required_capability: e.target.value })}
                  >
                    <option value="">بدون وابستگی</option>
                    {(payload?.capabilities ?? []).map((cap) => (
                      <option key={cap.key} value={cap.key}>
                        {cap.title_fa} ({cap.key}){cap.is_enabled ? "" : " — خاموش"}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="form-row" style={{ gap: 16, marginTop: 10, flexWrap: "wrap", fontSize: "0.82rem" }}>
                <div style={{ flex: "1 1 260px" }}>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>
                    نقش‌های مجاز <span style={{ opacity: 0.65 }}>(خالی = همه)</span>
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {(payload?.known_roles ?? []).map((role) => (
                      <label key={role} style={{ display: "inline-flex", alignItems: "center", gap: 4, cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={draft.allowed_roles.includes(role)}
                          onChange={() => toggleListValue(w.key, "allowed_roles", role)}
                        />
                        <span>{ROLE_LABELS[role] ?? role}</span>
                      </label>
                    ))}
                  </div>
                </div>

                <div style={{ flex: "1 1 260px" }}>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>
                    بسته‌های مجاز <span style={{ opacity: 0.65 }}>(خالی = همه)</span>
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {(payload?.known_plans ?? []).map((plan) => (
                      <label key={plan.code} style={{ display: "inline-flex", alignItems: "center", gap: 4, cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={draft.allowed_plans.includes(plan.code)}
                          onChange={() => toggleListValue(w.key, "allowed_plans", plan.code)}
                        />
                        <span>{plan.name}</span>
                      </label>
                    ))}
                  </div>
                </div>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 12, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className={buttonClass("primary")}
                  onClick={() => void handleSaveWidget(w.key)}
                  disabled={isSaving}
                >
                  {isSaving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}
                  <span>ذخیرهٔ {w.title_fa}</span>
                </button>

                {fb && (
                  <span
                    role="status"
                    className={fb.ok ? "success-note" : "inline-error"}
                    style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: "0.84rem" }}
                  >
                    {fb.ok ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                    {fb.text}
                  </span>
                )}
              </div>
            </section>
          );
        })
      )}
    </div>
  );
}
