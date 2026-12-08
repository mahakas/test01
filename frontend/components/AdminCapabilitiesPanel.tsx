"use client";

import { cardClass, tableClass } from "@/components/ui";
import { Fragment, useCallback, useEffect, useState } from "react";

type CapabilityRow = {
  key: string;
  title_fa: string;
  description_fa: string;
  is_enabled: boolean;
  allowed_roles: string[];
  allowed_plans: string[];
  default_route_key: string | null;
  sort_order?: number;
};

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

const ROLE_OPTIONS: ReadonlyArray<{ code: string; labelFa: string }> = [
  { code: "student", labelFa: "دانش‌آموز" },
  { code: "guardian", labelFa: "والد / ولی" },
  { code: "teacher", labelFa: "معلم" },
  { code: "moderator", labelFa: "ناظر" },
  { code: "admin", labelFa: "مدیر" },
  { code: "super_admin", labelFa: "مدیر ارشد" },
];

const PLAN_OPTIONS: ReadonlyArray<{ code: string; labelFa: string }> = [
  { code: "trial", labelFa: "آزمایشی (trial)" },
  { code: "normal", labelFa: "عادی (normal)" },
  { code: "pro", labelFa: "حرفه‌ای (pro)" },
  { code: "vip", labelFa: "ویژه (vip)" },
];

const CORE_CAPABILITY_KEYS = new Set([
  "chat",
  "solve",
  "quiz",
  "multimodal",
  "flashcards",
  "immersive_reader",
  "deep_solve",
  "quiz_validator",
  "mistake_bank",
  "mastery_path",
  "learning_notebook",
  "web_visualize",
  "living_book",
  "audio_tts",
  "audio_podcast",
]);

function roleLabel(code: string): string {
  return ROLE_OPTIONS.find((item) => item.code === code)?.labelFa ?? code;
}

function planLabel(code: string): string {
  return PLAN_OPTIONS.find((item) => item.code === code)?.labelFa ?? code;
}

function parseExtraPlans(raw: string): string[] {
  return raw
    .split(/[،,\s]+/)
    .map((token) => token.trim().toLowerCase())
    .filter(Boolean);
}

function mergePlans(selected: string[], extraRaw: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const code of [...selected, ...parseExtraPlans(extraRaw)]) {
    const normalized = code.trim().toLowerCase();
    if (normalized && !seen.has(normalized)) {
      seen.add(normalized);
      out.push(normalized);
    }
  }
  return out;
}

async function readErrorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === "string" && payload.detail.trim()) {
      return payload.detail;
    }
  } catch {
    // ignore invalid json
  }
  return fallback;
}

/** Feature flags and role/plan allow-lists for the Capability Registry (admin only). */
export default function AdminCapabilitiesPanel({ authHeaders, onUnauthorized }: Props) {
  const [items, setItems] = useState<CapabilityRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Inline edit state
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editRouteKey, setEditRouteKey] = useState("");
  const [editRoles, setEditRoles] = useState<string[]>([]);
  const [editPlans, setEditPlans] = useState<string[]>([]);
  const [editExtraPlans, setEditExtraPlans] = useState("");

  // Create form state
  const [showCreate, setShowCreate] = useState(false);
  const [createKey, setCreateKey] = useState("");
  const [createTitle, setCreateTitle] = useState("");
  const [createDescription, setCreateDescription] = useState("");
  const [createRouteKey, setCreateRouteKey] = useState("");
  const [createEnabled, setCreateEnabled] = useState(true);
  const [createRoles, setCreateRoles] = useState<string[]>([]);
  const [createPlans, setCreatePlans] = useState<string[]>([]);
  const [createExtraPlans, setCreateExtraPlans] = useState("");
  const [creating, setCreating] = useState(false);

  // Two-step in-page delete confirmation
  const [confirmDeleteKey, setConfirmDeleteKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await fetch("/api/v1/admin/capabilities", {
        cache: "no-store",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (response.status === 401 || response.status === 403) {
        onUnauthorized();
        return;
      }
      if (!response.ok) throw new Error("load failed");
      const payload = (await response.json()) as { capabilities: CapabilityRow[] };
      setError("");
      setItems(payload.capabilities);
    } catch {
      setError("بارگذاری قابلیت‌ها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, onUnauthorized]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch-on-mount; setState runs after await
    void load();
  }, [load]);

  function toggleValue(list: string[], code: string): string[] {
    return list.includes(code) ? list.filter((item) => item !== code) : [...list, code];
  }

  function startEdit(item: CapabilityRow) {
    const knownPlanCodes = new Set(PLAN_OPTIONS.map((p) => p.code));
    const knownSelected = item.allowed_plans.filter((p) => knownPlanCodes.has(p));
    const customPlans = item.allowed_plans.filter((p) => !knownPlanCodes.has(p));
    setEditingKey(item.key);
    setEditTitle(item.title_fa);
    setEditDescription(item.description_fa);
    setEditRouteKey(item.default_route_key ?? "");
    setEditRoles([...item.allowed_roles]);
    setEditPlans(knownSelected);
    setEditExtraPlans(customPlans.join(", "));
    setConfirmDeleteKey(null);
    setError("");
    setNotice("");
  }

  async function toggleEnabled(item: CapabilityRow) {
    setBusyKey(item.key);
    setError("");
    setNotice("");
    try {
      const response = await fetch(`/api/v1/admin/capabilities/${encodeURIComponent(item.key)}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ is_enabled: !item.is_enabled }),
      });
      if (response.status === 401 || response.status === 403) {
        onUnauthorized();
        return;
      }
      if (!response.ok) {
        throw new Error(await readErrorDetail(response, "به‌روزرسانی قابلیت ناموفق بود."));
      }
      setNotice(`وضعیت «${item.title_fa}» به‌روزرسانی شد. منوی دانش‌آموز در بارگذاری بعدی تغییر می‌کند.`);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "به‌روزرسانی قابلیت ناموفق بود.");
    } finally {
      setBusyKey(null);
    }
  }

  async function saveEdit(key: string) {
    if (!editTitle.trim()) {
      setError("عنوان فارسی قابلیت الزامی است.");
      return;
    }
    setBusyKey(key);
    setError("");
    setNotice("");
    try {
      const response = await fetch(`/api/v1/admin/capabilities/${encodeURIComponent(key)}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({
          title_fa: editTitle.trim(),
          description_fa: editDescription.trim(),
          default_route_key: editRouteKey.trim() || null,
          allowed_roles: editRoles,
          allowed_plans: mergePlans(editPlans, editExtraPlans),
        }),
      });
      if (response.status === 401 || response.status === 403) {
        onUnauthorized();
        return;
      }
      if (!response.ok) {
        throw new Error(await readErrorDetail(response, "ذخیرهٔ تنظیمات قابلیت ناموفق بود."));
      }
      setEditingKey(null);
      setNotice(`تنظیمات دسترسی و مشخصات «${editTitle.trim()}» ذخیره و در لاگ ممیزی ثبت شد.`);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ذخیرهٔ تنظیمات قابلیت ناموفق بود.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    const key = createKey.trim();
    const title = createTitle.trim();
    if (!key || !title) {
      setError("کلید و عنوان فارسی قابلیت الزامی هستند.");
      return;
    }
    setCreating(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch("/api/v1/admin/capabilities", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({
          key,
          title_fa: title,
          description_fa: createDescription.trim(),
          default_route_key: createRouteKey.trim() || null,
          is_enabled: createEnabled,
          allowed_roles: createRoles,
          allowed_plans: mergePlans(createPlans, createExtraPlans),
          sort_order: items.length + 1,
        }),
      });
      if (response.status === 401 || response.status === 403) {
        onUnauthorized();
        return;
      }
      if (!response.ok) {
        throw new Error(await readErrorDetail(response, "ایجاد قابلیت جدید ناموفق بود."));
      }
      setCreateKey("");
      setCreateTitle("");
      setCreateDescription("");
      setCreateRouteKey("");
      setCreateEnabled(true);
      setCreateRoles([]);
      setCreatePlans([]);
      setCreateExtraPlans("");
      setShowCreate(false);
      setNotice(`قابلیت «${title}» (${key}) ایجاد و در لاگ ممیزی ثبت شد.`);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ایجاد قابلیت جدید ناموفق بود.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(item: CapabilityRow) {
    setBusyKey(item.key);
    setError("");
    setNotice("");
    try {
      const response = await fetch(`/api/v1/admin/capabilities/${encodeURIComponent(item.key)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (response.status === 401 || response.status === 403) {
        onUnauthorized();
        return;
      }
      if (!response.ok) {
        throw new Error(await readErrorDetail(response, "حذف قابلیت ناموفق بود."));
      }
      setConfirmDeleteKey(null);
      if (editingKey === item.key) setEditingKey(null);
      setNotice(`قابلیت سفارشی «${item.title_fa}» حذف شد.`);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "حذف قابلیت ناموفق بود.");
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <section className="admin-panel" dir="rtl">
      <header className="admin-panel-head">
        <div>
          <h2>قابلیت‌ها و پرچم‌های فعال‌سازی</h2>
          <p>
            منوی دانش‌آموز و گاردهای سرور از روی این فهرست کنترل می‌شوند. خالی‌بودن فهرست نقش یا
            بسته به معنای دسترسی آزاد برای همه است.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn primary"
          onClick={() => {
            setShowCreate((prev) => !prev);
            setError("");
            setNotice("");
          }}
        >
          {showCreate ? "بستن فرم افزودن" : "افزودن قابلیت جدید"}
        </button>
      </header>

      {showCreate && (
        <form className={cardClass("admin")} onSubmit={(e) => void handleCreate(e)} aria-label="فرم افزودن قابلیت جدید">
          <h3>تعریف قابلیت سفارشی</h3>
          <div className="form-row">
            <label className="form-field">
              <span>کلید یکتا (لاتین)</span>
              <input
                dir="ltr"
                value={createKey}
                onChange={(e) => setCreateKey(e.target.value)}
                placeholder="مثلاً study_planner"
                required
              />
            </label>
            <label className="form-field">
              <span>عنوان فارسی</span>
              <input
                value={createTitle}
                onChange={(e) => setCreateTitle(e.target.value)}
                placeholder="مثلاً برنامه‌ریز مطالعه"
                required
              />
            </label>
            <label className="form-field">
              <span>کلید مسیر مدل (اختیاری)</span>
              <input
                dir="ltr"
                value={createRouteKey}
                onChange={(e) => setCreateRouteKey(e.target.value)}
                placeholder="chat"
              />
            </label>
          </div>
          <label className="form-field">
            <span>توضیح فارسی</span>
            <input
              value={createDescription}
              onChange={(e) => setCreateDescription(e.target.value)}
              placeholder="شرح کوتاه عملکرد این قابلیت"
            />
          </label>
          <fieldset className="form-field">
            <legend>نقش‌های مجاز (خالی = همه)</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
              {ROLE_OPTIONS.map((role) => (
                <label key={role.code} style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={createRoles.includes(role.code)}
                    onChange={() => setCreateRoles((prev) => toggleValue(prev, role.code))}
                  />
                  <span>{role.labelFa}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="form-field">
            <legend>بسته‌های مجاز (خالی = همه)</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
              {PLAN_OPTIONS.map((plan) => (
                <label key={plan.code} style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={createPlans.includes(plan.code)}
                    onChange={() => setCreatePlans((prev) => toggleValue(prev, plan.code))}
                  />
                  <span>{plan.labelFa}</span>
                </label>
              ))}
            </div>
            <input
              dir="ltr"
              value={createExtraPlans}
              onChange={(e) => setCreateExtraPlans(e.target.value)}
              placeholder="کد بسته‌های اضافی (با ویرگول)"
              style={{ marginTop: "0.4rem" }}
            />
          </fieldset>
          <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center", marginBottom: "0.75rem" }}>
            <input
              type="checkbox"
              checked={createEnabled}
              onChange={(e) => setCreateEnabled(e.target.checked)}
            />
            <span>بلافاصله فعال باشد</span>
          </label>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button type="submit" className="admin-btn primary" disabled={creating}>
              {creating ? "در حال ثبت…" : "ثبت قابلیت"}
            </button>
            <button type="button" className="admin-btn" onClick={() => setShowCreate(false)}>
              انصراف
            </button>
          </div>
        </form>
      )}

      {error && <p className="admin-error">{error}</p>}
      {notice && <p className="admin-notice">{notice}</p>}

      {loading ? (
        <p>در حال بارگذاری…</p>
      ) : items.length === 0 ? (
        <p className="admin-muted">هیچ قابلیتی ثبت نشده است.</p>
      ) : (
        <table className={tableClass("admin")}>
          <thead>
            <tr>
              <th>قابلیت</th>
              <th>کلید</th>
              <th>مسیر پیش‌فرض</th>
              <th>نقش‌های مجاز</th>
              <th>بسته‌های مجاز</th>
              <th>وضعیت و اقدام</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const isCore = CORE_CAPABILITY_KEYS.has(item.key);
              const isEditing = editingKey === item.key;
              const isBusy = busyKey === item.key;
              return (
                <Fragment key={item.key}>
                  <tr>
                    <td>
                      <strong>{item.title_fa}</strong>
                      <div className="admin-muted">{item.description_fa}</div>
                    </td>
                    <td dir="ltr">{item.key}</td>
                    <td dir="ltr">{item.default_route_key || "—"}</td>
                    <td>
                      {item.allowed_roles.length
                        ? item.allowed_roles.map(roleLabel).join("، ")
                        : "همه"}
                    </td>
                    <td>
                      {item.allowed_plans.length
                        ? item.allowed_plans.map(planLabel).join("، ")
                        : "همه"}
                    </td>
                    <td>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", alignItems: "center" }}>
                        <button
                          type="button"
                          className={`admin-btn ${item.is_enabled ? "primary" : ""}`}
                          disabled={isBusy}
                          onClick={() => void toggleEnabled(item)}
                          aria-pressed={item.is_enabled}
                        >
                          {item.is_enabled ? "فعال" : "غیرفعال"}
                        </button>
                        <button
                          type="button"
                          className="admin-btn"
                          disabled={isBusy}
                          onClick={() => (isEditing ? setEditingKey(null) : startEdit(item))}
                        >
                          {isEditing ? "بستن ویرایش" : "ویرایش دسترسی"}
                        </button>
                        {!isCore &&
                          (confirmDeleteKey === item.key ? (
                            <>
                              <button
                                type="button"
                                className="admin-btn"
                                disabled={isBusy}
                                onClick={() => void handleDelete(item)}
                              >
                                تأیید حذف
                              </button>
                              <button
                                type="button"
                                className="admin-btn"
                                disabled={isBusy}
                                onClick={() => setConfirmDeleteKey(null)}
                              >
                                لغو
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="admin-btn"
                              disabled={isBusy}
                              onClick={() => setConfirmDeleteKey(item.key)}
                            >
                              حذف
                            </button>
                          ))}
                      </div>
                    </td>
                  </tr>
                  {isEditing && (
                    <tr>
                      <td colSpan={6}>
                        <div style={{ display: "grid", gap: "0.65rem", padding: "0.6rem 0" }}>
                          <div className="form-row">
                            <label className="form-field">
                              <span>عنوان فارسی</span>
                              <input
                                value={editTitle}
                                onChange={(e) => setEditTitle(e.target.value)}
                              />
                            </label>
                            <label className="form-field">
                              <span>مسیر پیش‌فرض مدل</span>
                              <input
                                dir="ltr"
                                value={editRouteKey}
                                onChange={(e) => setEditRouteKey(e.target.value)}
                                placeholder="خالی = بدون تغییر"
                              />
                            </label>
                          </div>
                          <label className="form-field">
                            <span>توضیح فارسی</span>
                            <input
                              value={editDescription}
                              onChange={(e) => setEditDescription(e.target.value)}
                            />
                          </label>
                          <fieldset className="form-field">
                            <legend>نقش‌های مجاز (خالی = همه)</legend>
                            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
                              {ROLE_OPTIONS.map((role) => (
                                <label
                                  key={role.code}
                                  style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}
                                >
                                  <input
                                    type="checkbox"
                                    checked={editRoles.includes(role.code)}
                                    onChange={() => setEditRoles((prev) => toggleValue(prev, role.code))}
                                  />
                                  <span>{role.labelFa}</span>
                                </label>
                              ))}
                            </div>
                          </fieldset>
                          <fieldset className="form-field">
                            <legend>بسته‌های مجاز (خالی = همه)</legend>
                            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
                              {PLAN_OPTIONS.map((plan) => (
                                <label
                                  key={plan.code}
                                  style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}
                                >
                                  <input
                                    type="checkbox"
                                    checked={editPlans.includes(plan.code)}
                                    onChange={() => setEditPlans((prev) => toggleValue(prev, plan.code))}
                                  />
                                  <span>{plan.labelFa}</span>
                                </label>
                              ))}
                            </div>
                            <input
                              dir="ltr"
                              value={editExtraPlans}
                              onChange={(e) => setEditExtraPlans(e.target.value)}
                              placeholder="کد بسته‌های اضافی (با ویرگول)"
                              style={{ marginTop: "0.4rem" }}
                            />
                          </fieldset>
                          <div style={{ display: "flex", gap: "0.5rem" }}>
                            <button
                              type="button"
                              className="admin-btn primary"
                              disabled={isBusy}
                              onClick={() => void saveEdit(item.key)}
                            >
                              {isBusy ? "در حال ذخیره…" : "ذخیره تغییرات"}
                            </button>
                            <button
                              type="button"
                              className="admin-btn"
                              disabled={isBusy}
                              onClick={() => setEditingKey(null)}
                            >
                              انصراف
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}
