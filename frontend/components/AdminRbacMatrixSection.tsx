"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, LoaderCircle, Lock, RefreshCw, Save, ShieldCheck } from "lucide-react";
import { buttonClass, cardClass, tableClass } from "@/components/ui";

type RbacRoleItem = {
  code: string;
  title_fa: string;
  description_fa: string;
  rank: number;
  is_system: boolean;
  is_locked: boolean;
};

type RbacPermissionItem = {
  key: string;
  category: string;
  title_fa: string;
  description_fa: string;
  sort_order: number;
};

type RbacMatrixPayload = {
  roles: RbacRoleItem[];
  permissions: RbacPermissionItem[];
  matrix: Record<string, string[]>;
  actor: {
    role: string;
    rank: number;
    legacy: boolean;
    can_edit: boolean;
  };
};

const CATEGORY_LABELS: Record<string, string> = {
  learning: "یادگیری",
  parent: "والدین",
  account: "حساب کاربری",
  users: "کاربران",
  content: "محتوا و کاتالوگ",
  ai: "هوش مصنوعی",
  finance: "مالی",
  security: "امنیت و ممیزی",
};

function isMatrixPayload(value: unknown): value is RbacMatrixPayload {
  if (!value || typeof value !== "object") return false;
  const obj = value as Partial<RbacMatrixPayload>;
  return Array.isArray(obj.roles) && Array.isArray(obj.permissions) && Boolean(obj.matrix);
}

function sameSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const left = [...a].sort();
  const right = [...b].sort();
  return left.every((val, idx) => val === right[idx]);
}

/** Dynamic DB-backed RBAC permissions matrix for `/admin/roles` (Phase 1 — T1.1). */
export default function AdminRbacMatrixSection({
  authHeaders,
  onUnauthorized,
}: {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
}) {
  const [data, setData] = useState<RbacMatrixPayload | null>(null);
  const [draft, setDraft] = useState<Record<string, string[]>>({});
  const [loading, setLoading] = useState(true);
  const [savingRole, setSavingRole] = useState<string | null>(null);
  const [reauthPassword, setReauthPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const fetchMatrix = useCallback(async () => {
    const res = await fetch("/api/v1/admin/roles/matrix", {
      cache: "no-store",
      credentials: "same-origin",
      headers: authHeaders,
    });
    if (res.status === 401 || res.status === 403) {
      onUnauthorized();
      return null;
    }
    if (!res.ok) {
      throw new Error("matrix load failed");
    }
    const payload = (await res.json()) as unknown;
    if (!isMatrixPayload(payload)) return null;
    return payload;
  }, [authHeaders, onUnauthorized]);

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const payload = await fetchMatrix();
      if (payload) {
        setData(payload);
        setDraft(
          Object.fromEntries(
            Object.entries(payload.matrix).map(([role, perms]) => [role, [...perms]])
          )
        );
      }
    } catch {
      setError("بارگذاری ماتریس مجوزهای نقش‌ها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  }, [fetchMatrix]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const payload = await fetchMatrix();
        if (!cancelled && payload) {
          setData(payload);
          setDraft(
            Object.fromEntries(
              Object.entries(payload.matrix).map(([role, perms]) => [role, [...perms]])
            )
          );
          setError("");
        }
      } catch {
        if (!cancelled) setError("بارگذاری ماتریس مجوزهای نقش‌ها ناموفق بود.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [fetchMatrix]);

  const togglePermission = (roleCode: string, permKey: string) => {
    setDraft((prev) => {
      const current = prev[roleCode] ?? [];
      const next = current.includes(permKey)
        ? current.filter((key) => key !== permKey)
        : [...current, permKey];
      return { ...prev, [roleCode]: next };
    });
    setNotice("");
    setError("");
  };

  const saveRole = async (role: RbacRoleItem) => {
    if (!reauthPassword.trim()) {
      setError("برای ثبت تغییر مجوزها، وارد کردن رمز عبور فعلی مدیر ارشد الزامی است.");
      return;
    }
    setSavingRole(role.code);
    setError("");
    setNotice("");
    try {
      const res = await fetch(`/api/v1/admin/roles/${encodeURIComponent(role.code)}/permissions`, {
        method: "PUT",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Reauth-Password": reauthPassword,
          ...authHeaders,
        },
        body: JSON.stringify({ permissions: draft[role.code] ?? [] }),
      });
      if (res.status === 401) {
        const payload = (await res.json().catch(() => ({}))) as { detail?: string };
        setError(payload.detail ?? "رمز تأیید هویت نامعتبر یا نشست منقضی است.");
        return;
      }
      const payload = (await res.json().catch(() => ({}))) as {
        permissions?: string[];
        added?: string[];
        removed?: string[];
        detail?: string;
      };
      if (!res.ok) {
        throw new Error(payload.detail ?? "ذخیرهٔ مجوزهای نقش انجام نشد.");
      }
      const updated = payload.permissions ?? [];
      setData((prev) =>
        prev ? { ...prev, matrix: { ...prev.matrix, [role.code]: updated } } : prev
      );
      setDraft((prev) => ({ ...prev, [role.code]: [...updated] }));
      setReauthPassword("");
      setNotice(
        `مجوزهای نقش «${role.title_fa}» ذخیره و در لاگ ممیزی ثبت شد (${(payload.added ?? []).length} افزوده، ${(payload.removed ?? []).length} حذف).`
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ذخیرهٔ مجوزهای نقش انجام نشد.");
    } finally {
      setSavingRole(null);
    }
  };

  if (!loading && !data && !error) {
    return null;
  }

  const canEdit = Boolean(data?.actor.can_edit);

  return (
    <section className={cardClass("admin")} aria-label="ماتریس مجوزهای نقش‌ها">
      <div className="card-heading">
        <div>
          <h2>
            <ShieldCheck size={18} /> ماتریس مجوزهای نقش‌ها (RBAC پویا)
          </h2>
          <p className="admin-muted">
            مجوزهای ذخیره‌شده در دیتابیس برای ۶ نقش رسمی سامانه. هر تغییر بلافاصله در لاگ ممیزی
            ثبت و کش دسترسی‌ها تازه‌سازی می‌شود.
          </p>
        </div>
        <button
          type="button"
          className={buttonClass("outline")}
          disabled={loading}
          onClick={() => void reload()}
        >
          <RefreshCw size={14} className={loading ? "spin" : ""} /> بروزرسانی
        </button>
      </div>

      {data && !canEdit && (
        <div className="admin-warning" role="note" style={{ marginBottom: "0.75rem" }}>
          <Lock size={15} />
          <span>
            حالت خواندنی: فقط حساب کاربری با نقش <b>مدیر ارشد (super_admin)</b> اجازهٔ ویرایش
            ماتریس مجوزها را دارد.
          </span>
        </div>
      )}

      {data && canEdit && (
        <div className="form-row" style={{ marginBottom: "0.75rem", alignItems: "flex-end" }}>
          <label className="form-field" style={{ maxWidth: 340 }}>
            <span>رمز عبور فعلی مدیر ارشد (تأیید مجدد برای ذخیره)</span>
            <input
              type="password"
              dir="ltr"
              value={reauthPassword}
              onChange={(event) => setReauthPassword(event.target.value)}
              placeholder="X-Reauth-Password"
              autoComplete="current-password"
            />
          </label>
        </div>
      )}

      {error && <p className="inline-error">{error}</p>}
      {notice && (
        <p className="admin-notice">
          <CheckCircle2 size={14} style={{ display: "inline", marginLeft: 6 }} />
          {notice}
        </p>
      )}

      {loading ? (
        <p className="admin-muted">
          <LoaderCircle size={14} className="spin" style={{ display: "inline", marginLeft: 6 }} />
          در حال بارگذاری ماتریس مجوزها…
        </p>
      ) : data ? (
        <div style={{ overflowX: "auto" }}>
          <table className={tableClass("admin")}>
            <thead>
              <tr>
                <th>مجوز</th>
                <th>دسته</th>
                {data.roles.map((role) => (
                  <th key={role.code} style={{ textAlign: "center", minWidth: 110 }}>
                    <div>{role.title_fa}</div>
                    <small className="admin-muted" dir="ltr">
                      {role.code} ({role.rank})
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.permissions.map((perm) => (
                <tr key={perm.key}>
                  <td>
                    <b>{perm.title_fa}</b>
                    <div className="admin-muted">{perm.description_fa}</div>
                    <small className="admin-muted" dir="ltr">
                      {perm.key}
                    </small>
                  </td>
                  <td>{CATEGORY_LABELS[perm.category] ?? perm.category}</td>
                  {data.roles.map((role) => {
                    const checked = (draft[role.code] ?? []).includes(perm.key);
                    const exclusiveSuper =
                      perm.key === "admin.rbac.manage" && role.code !== "super_admin";
                    const disabled =
                      !canEdit || role.is_locked || exclusiveSuper || savingRole === role.code;
                    return (
                      <td key={role.code} style={{ textAlign: "center" }}>
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={disabled}
                          aria-label={`${perm.title_fa} — ${role.title_fa}`}
                          onChange={() => togglePermission(role.code, perm.key)}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
            {canEdit && (
              <tfoot>
                <tr>
                  <td colSpan={2}>
                    <b>ذخیرهٔ تغییرات هر نقش</b>
                  </td>
                  {data.roles.map((role) => {
                    const original = data.matrix[role.code] ?? [];
                    const current = draft[role.code] ?? [];
                    const dirty = !sameSet(original, current);
                    return (
                      <td key={role.code} style={{ textAlign: "center" }}>
                        {role.is_locked ? (
                          <span className="admin-muted">قفل‌شده</span>
                        ) : (
                          <button
                            type="button"
                            className={`admin-btn${dirty ? " primary" : ""}`}
                            disabled={!dirty || savingRole === role.code}
                            onClick={() => void saveRole(role)}
                          >
                            {savingRole === role.code ? (
                              <LoaderCircle size={13} className="spin" />
                            ) : (
                              <Save size={13} />
                            )}{" "}
                            ذخیره {role.title_fa}
                          </button>
                        )}
                      </td>
                    );
                  })}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      ) : null}
    </section>
  );
}
