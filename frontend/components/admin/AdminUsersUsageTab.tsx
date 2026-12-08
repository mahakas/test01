"use client";

import type React from "react";
import { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  CheckCircle2,
  Download,
  KeyRound,
  LoaderCircle,
  Pencil,
  RefreshCw,
  Save,
  Search,
  ShieldOff,
  XCircle,
} from "lucide-react";
import {
  actionLabels,
  buildAuthHeaders,
  formatFaDate,
  formatFaDateTime,
  formatFaNumber,
  providerLabels,
  type AdminUserSessionRow,
  type AdminUsersSummary,
  type AdminUserUsageReport,
} from "@/components/admin/adminTypes";
import type { PlanItem, StudentUser } from "@/lib/types";
import { buttonClass, cardClass, tableClass } from "@/components/ui";

export type AdminUsersUsageTabProps = {
  activeToken: string | null;
  onUnauthorized: () => void;
  refreshSignal: number;
  jumpUserId: string | null;
  onClearJumpUser: () => void;
};

export default function AdminUsersUsageTab({
  activeToken,
  onUnauthorized,
  refreshSignal,
  jumpUserId,
  onClearJumpUser,
}: AdminUsersUsageTabProps) {
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [users, setUsers] = useState<StudentUser[]>([]);
  const [usersSummary, setUsersSummary] = useState<AdminUsersSummary | null>(null);
  const [usersLoading, setUsersLoading] = useState(false);
  const [userSearch, setUserSearch] = useState("");
  const [userPlanFilter, setUserPlanFilter] = useState("all");
  const [editingUser, setEditingUser] = useState<StudentUser | null>(null);
  const [editUserPlan, setEditUserPlan] = useState("trial");
  const [editUserApplyPlanDefaults, setEditUserApplyPlanDefaults] = useState(true);
  const [editUserAddTokens, setEditUserAddTokens] = useState("");
  const [editUserDurationDays, setEditUserDurationDays] = useState("");
  const [editUserActive, setEditUserActive] = useState(true);
  const [userSaving, setUserSaving] = useState(false);
  const [userMessage, setUserMessage] = useState("");
  const [userError, setUserError] = useState("");
  const [userSessions, setUserSessions] = useState<AdminUserSessionRow[]>([]);
  const [userSessionsLoading, setUserSessionsLoading] = useState(false);
  const [revokingSessions, setRevokingSessions] = useState(false);
  const [usageReportUserId, setUsageReportUserId] = useState<string | null>(null);
  const [usageReport, setUsageReport] = useState<AdminUserUsageReport | null>(null);
  const [usageReportLoading, setUsageReportLoading] = useState(false);
  const [usageReportError, setUsageReportError] = useState("");

  const getActiveToken = useCallback(() => activeToken, [activeToken]);
  const lockAdminPanel = onUnauthorized;

  const fetchPlansForSelect = useCallback(async () => {
    const response = await fetch("/api/v1/admin/billing", {
      cache: "no-store",
      credentials: "same-origin",
      headers: buildAuthHeaders(getActiveToken()),
    });
    if (response.status === 401 || response.status === 403) {
      lockAdminPanel();
      return;
    }
    if (!response.ok) return;
    const payload = (await response.json()) as { plans?: PlanItem[] };
    setPlans(payload.plans ?? []);
  }, [getActiveToken, lockAdminPanel]);

  const fetchUsersData = useCallback(
    async (searchTerm?: string, planFilter?: string) => {
      const token = getActiveToken();
      setUsersLoading(true);
      setUserError("");
      try {
        const params = new URLSearchParams();
        const qVal = searchTerm !== undefined ? searchTerm : userSearch;
        const pVal = planFilter !== undefined ? planFilter : userPlanFilter;
        if (qVal.trim()) params.set("q", qVal.trim());
        if (pVal && pVal !== "all") params.set("plan", pVal);
        const response = await fetch(`/api/v1/admin/users?${params.toString()}`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = (await response.json()) as {
          summary?: AdminUsersSummary;
          users?: StudentUser[];
          detail?: string;
        };
        if (!response.ok) throw new Error(payload.detail ?? "خطا در دریافت لیست کاربران");
        if (payload.summary) setUsersSummary(payload.summary);
        if (payload.users) setUsers(payload.users);
      } catch (cause) {
        setUserError(cause instanceof Error ? cause.message : "خطا در دریافت کاربران");
      } finally {
        setUsersLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel, userPlanFilter, userSearch]
  );

  const fetchUserUsageReport = useCallback(
    async (userId: string) => {
      const token = getActiveToken();
      setUsageReportUserId(userId);
      setUsageReportLoading(true);
      setUsageReportError("");
      try {
        const response = await fetch(`/api/v1/admin/users/${userId}/usage?limit=100`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = (await response.json()) as AdminUserUsageReport & { detail?: string };
        if (!response.ok) throw new Error(payload.detail ?? "خطا در دریافت گزارش مصرف کاربر");
        setUsageReport(payload);
      } catch (cause) {
        setUsageReportError(cause instanceof Error ? cause.message : "خطا در دریافت گزارش مصرف");
      } finally {
        setUsageReportLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );

  const downloadUserUsageCsv = useCallback(() => {
    if (!usageReport) return;
    const rows = [
      ["id", "created_at", "action", "book_title", "prompt_tokens", "completion_tokens", "total_tokens", "cost_toman"],
      ...usageReport.logs.map((log) => [
        String(log.id),
        log.created_at ?? "",
        actionLabels[log.action] ?? log.action,
        (log.book_title ?? "").replace(/"/g, '""'),
        String(log.prompt_tokens),
        String(log.completion_tokens),
        String(log.total_tokens),
        String(log.cost_toman),
      ]),
    ];
    const csv = "\uFEFF" + rows.map((r) => r.map((v) => `"${v}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `token-usage-${usageReport.user.phone_number}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }, [usageReport]);



  const fetchUserSessions = useCallback(
    async (userId: string) => {
      const token = getActiveToken();
      setUserSessionsLoading(true);
      try {
        const res = await fetch(`/api/v1/admin/users/${userId}/sessions`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (res.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = (await res.json()) as { sessions?: AdminUserSessionRow[] };
        if (res.ok && payload.sessions) setUserSessions(payload.sessions);
      } catch {
        setUserSessions([]);
      } finally {
        setUserSessionsLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );

  const handleRevokeUserSessions = async (userId: string) => {
    const token = getActiveToken();
    setRevokingSessions(true);
    setUserMessage("");
    setUserError("");
    try {
      const res = await fetch(`/api/v1/admin/users/${userId}/revoke-sessions`, {
        method: "POST",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await res.json()) as { revoked_count?: number; detail?: string };
      if (!res.ok) throw new Error(payload.detail ?? "بستن نشست‌های کاربر انجام نشد");
      setUserMessage(`${formatFaNumber(payload.revoked_count ?? 0)} نشست فعال کاربر با موفقیت لغو شد.`);
      await fetchUserSessions(userId);
    } catch (cause) {
      setUserError(cause instanceof Error ? cause.message : "خطا در بستن نشست‌ها");
    } finally {
      setRevokingSessions(false);
    }
  };



  const selectUserForEdit = (u: StudentUser) => {
    setEditingUser(u);
    setEditUserPlan(u.plan_code);
    setEditUserApplyPlanDefaults(false);
    setEditUserAddTokens("");
    setEditUserDurationDays("");
    setEditUserActive(u.is_active);
    setUserMessage("");
    setUserError("");
    void fetchUserSessions(u.id);
  };

  const handleSaveUser = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editingUser) return;
    const token = getActiveToken();
    setUserSaving(true);
    setUserError("");
    setUserMessage("");
    try {
      const body: Record<string, unknown> = {
        plan_code: editUserPlan,
        apply_plan_defaults: editUserApplyPlanDefaults,
        is_active: editUserActive,
      };
      if (editUserAddTokens.trim() !== "") {
        body.add_tokens = Number(editUserAddTokens);
      }
      if (editUserDurationDays.trim() !== "") {
        body.duration_days = Number(editUserDurationDays);
      }
      const response = await fetch(`/api/v1/admin/users/${editingUser.id}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...buildAuthHeaders(token) },
        body: JSON.stringify(body),
      });
      if (response.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await response.json()) as { user?: StudentUser; detail?: string };
      if (!response.ok || !payload.user) throw new Error(payload.detail ?? "به‌روزرسانی کاربر انجام نشد");
      setUserMessage(`اطلاعات کاربر ${payload.user.phone_number} با موفقیت به‌روزرسانی شد.`);
      setEditingUser(payload.user);
      setEditUserAddTokens("");
      setEditUserDurationDays("");
      setEditUserApplyPlanDefaults(false);
      await fetchUsersData();
      if (usageReportUserId === payload.user.id) {
        await fetchUserUsageReport(payload.user.id);
      }
    } catch (cause) {
      setUserError(cause instanceof Error ? cause.message : "خطا در به‌روزرسانی کاربر");
    } finally {
      setUserSaving(false);
    }
  };



  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fetchUsersData();
      void fetchPlansForSelect();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [fetchPlansForSelect, fetchUsersData, refreshSignal]);

  useEffect(() => {
    if (!jumpUserId) return;
    const target = jumpUserId;
    const timer = window.setTimeout(() => {
      void fetchUserUsageReport(target);
      onClearJumpUser();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [fetchUserUsageReport, jumpUserId, onClearJumpUser]);

  return (
          <div className="admin-billing-stack">
            {usersSummary && (
              <div className="admin-kpi-grid">
                <div className={cardClass("kpi")}><span>کل کاربران</span><b>{formatFaNumber(usersSummary.total_users)}</b></div>
                <div className={cardClass("kpi")}><span>کاربران با پلن خریداری‌شده</span><b>{formatFaNumber(usersSummary.paid_users)}</b></div>
                <div className={cardClass("kpi")}><span>مجموع توکن مصرفی</span><b>{formatFaNumber(usersSummary.total_tokens_used)}</b></div>
                <div className={cardClass("kpi")}><span>درآمد پرداخت‌ها (تومان)</span><b>{formatFaNumber(usersSummary.total_revenue_toman)}</b></div>
              </div>
            )}

            <section className={cardClass("admin")}>
              <div className="users-toolbar">
                <div className="users-search">
                  <Search size={15} />
                  <input
                    placeholder="جستجو با شماره موبایل یا نام..."
                    value={userSearch}
                    onChange={(e) => setUserSearch(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void fetchUsersData(userSearch, userPlanFilter);
                    }}
                  />
                </div>
                <select
                  value={userPlanFilter}
                  onChange={(e) => {
                    setUserPlanFilter(e.target.value);
                    void fetchUsersData(userSearch, e.target.value);
                  }}
                >
                  <option value="all">همه پلن‌ها</option>
                  <option value="trial">هدیه ثبت‌نام</option>
                  <option value="normal">اقتصادی</option>
                  <option value="pro">حرفه‌ای</option>
                  <option value="vip">هوشمندانه</option>
                </select>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void fetchUsersData(userSearch, userPlanFilter)}
                >
                  بروزرسانی لیست
                </button>
              </div>

              {userMessage && <div className="success-note admin-banner"><CheckCircle2 size={15} />{userMessage}</div>}
              {userError && <div className="inline-error admin-banner">{userError}</div>}

              {usersLoading ? (
                <div className="review-loading"><LoaderCircle className="spin" size={18} /><span>در حال دریافت کاربران...</span></div>
              ) : users.length === 0 ? (
                <div className="review-empty">هنوز کاربری ثبت‌نام نکرده است.</div>
              ) : (
                <div className={tableClass("users-wrap")}>
                  <table className={tableClass("users")}>
                    <thead>
                      <tr>
                        <th>موبایل / نام</th>
                        <th>پلن فعلی</th>
                        <th>توکن باقی‌مانده</th>
                        <th>مصرف امروز / کل</th>
                        <th>ارزش مصرف (تومان)</th>
                        <th>اعتبار باقی‌مانده</th>
                        <th>وضعیت</th>
                        <th>عملیات</th>
                      </tr>
                    </thead>
                    <tbody>
                      {users.map((u) => (
                        <tr
                          key={u.id}
                          className={editingUser?.id === u.id || usageReportUserId === u.id ? "selected" : ""}
                        >
                          <td>
                            <b dir="ltr">{u.phone_number}</b>
                            <small>{u.full_name || "بدون نام"}</small>
                          </td>
                          <td><span className={`badge-pill ${u.is_expired ? "failed" : "done"}`}>{u.plan_title}</span></td>
                          <td>{formatFaNumber(u.tokens_remaining)} / {formatFaNumber(u.tokens_total)}</td>
                          <td>{formatFaNumber(u.tokens_used_today)} / {formatFaNumber(u.tokens_used_total)}</td>
                          <td>{formatFaNumber(u.used_value_toman)}</td>
                          <td>{u.is_expired ? "منقضی" : `${formatFaNumber(u.days_remaining)} روز`}</td>
                          <td>{u.is_active ? "فعال" : "مسدود"}</td>
                          <td>
                            <div className="user-row-actions">
                              <button
                                type="button"
                                className={buttonClass("outline")}
                                onClick={() => void fetchUserUsageReport(u.id)}
                              >
                                <BarChart3 size={14} />
                                گزارش مصرف
                              </button>
                              <button
                                type="button"
                                className={buttonClass("outline")}
                                onClick={() => selectUserForEdit(u)}
                              >
                                ویرایش / شارژ
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {usageReportUserId && (
              <section className={cardClass("admin")}>
                <div className="card-heading">
                  <div>
                    <h2>
                      گزارش مصرف توکن کاربر{" "}
                      <span dir="ltr">{usageReport?.user.phone_number ?? ""}</span>
                      {usageReport?.user.full_name ? ` (${usageReport.user.full_name})` : ""}
                    </h2>
                    <p>ریز مصرف به تفکیک نوع فعالیت، تاریخچه روزانه، درخواست‌ها و تراکنش‌های پرداختی.</p>
                  </div>
                  <div className="report-head-actions">
                    <button
                      type="button"
                      className={buttonClass("outline")}
                      disabled={usageReportLoading}
                      onClick={() => void fetchUserUsageReport(usageReportUserId)}
                    >
                      <RefreshCw size={14} className={usageReportLoading ? "spin" : ""} />
                      بروزرسانی
                    </button>
                    {usageReport && usageReport.logs.length > 0 && (
                      <button
                        type="button"
                        className={buttonClass("outline")}
                        onClick={downloadUserUsageCsv}
                      >
                        <Download size={14} />
                        خروجی CSV
                      </button>
                    )}
                    <button
                      type="button"
                      className="icon-button"
                      onClick={() => {
                        setUsageReportUserId(null);
                        setUsageReport(null);
                        setUsageReportError("");
                      }}
                      aria-label="بستن گزارش"
                    >
                      <XCircle size={18} />
                    </button>
                  </div>
                </div>

                {usageReportError && <div className="inline-error admin-banner">{usageReportError}</div>}

                {usageReportLoading && !usageReport ? (
                  <div className="review-loading">
                    <LoaderCircle className="spin" size={18} />
                    <span>در حال دریافت گزارش مصرف توکن کاربر...</span>
                  </div>
                ) : usageReport ? (
                  <div className="user-report-stack">
                    <div className="admin-kpi-grid">
                      <div className={cardClass("kpi")}>
                        <span>مصرف امروز</span>
                        <b>{formatFaNumber(usageReport.user.tokens_used_today)} توکن</b>
                      </div>
                      <div className={cardClass("kpi")}>
                        <span>مجموع مصرف کل</span>
                        <b>{formatFaNumber(usageReport.user.tokens_used_total)} توکن</b>
                      </div>
                      <div className={cardClass("kpi")}>
                        <span>ارزش کل مصرف (تومان)</span>
                        <b>{formatFaNumber(usageReport.user.used_value_toman)} تومان</b>
                      </div>
                      <div className={cardClass("kpi")}>
                        <span>توکن باقی‌مانده</span>
                        <b>{formatFaNumber(usageReport.user.tokens_remaining)} توکن</b>
                      </div>
                    </div>

                    <div className="user-report-split">
                      <div className="user-report-panel">
                        <h3>تفکیک بر اساس نوع فعالیت</h3>
                        {usageReport.by_action.length === 0 ? (
                          <div className="usage-empty">هنوز هیچ مصرفی ثبت نشده است.</div>
                        ) : (
                          <div className={tableClass("users-wrap")}>
                            <table className={tableClass("users", "compact")}>
                              <thead>
                                <tr>
                                  <th>فعالیت</th>
                                  <th>تعداد</th>
                                  <th>ورودی / خروجی</th>
                                  <th>کل توکن</th>
                                  <th>هزینه (تومان)</th>
                                </tr>
                              </thead>
                              <tbody>
                                {usageReport.by_action.map((item) => (
                                  <tr key={item.action}>
                                    <td><b>{actionLabels[item.action] ?? item.action}</b></td>
                                    <td>{formatFaNumber(item.count)}</td>
                                    <td>{formatFaNumber(item.prompt_tokens)} / {formatFaNumber(item.completion_tokens)}</td>
                                    <td><b>{formatFaNumber(item.total_tokens)}</b></td>
                                    <td>{formatFaNumber(item.cost_toman)}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>

                      <div className="user-report-panel">
                        <h3>گزارش روزانه (۳۰ روز اخیر)</h3>
                        {usageReport.daily.length === 0 ? (
                          <div className="usage-empty">در ۳۰ روز گذشته مصرفی ثبت نشده است.</div>
                        ) : (
                          <div className={tableClass("users-wrap", "user-report-scroll")}>
                            <table className={tableClass("users", "compact")}>
                              <thead>
                                <tr>
                                  <th>تاریخ</th>
                                  <th>درخواست</th>
                                  <th>توکن مصرفی</th>
                                  <th>هزینه (تومان)</th>
                                </tr>
                              </thead>
                              <tbody>
                                {usageReport.daily.map((day) => (
                                  <tr key={day.date}>
                                    <td><b>{formatFaDate(day.date)}</b></td>
                                    <td>{formatFaNumber(day.requests)}</td>
                                    <td><b>{formatFaNumber(day.total_tokens)}</b></td>
                                    <td>{formatFaNumber(day.cost_toman)}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="user-report-panel">
                      <h3>ریز درخواست‌های مصرف توکن ({formatFaNumber(usageReport.logs.length)} مورد اخیر)</h3>
                      {usageReport.logs.length === 0 ? (
                        <div className="usage-empty">هیچ درخواستی ثبت نشده است.</div>
                      ) : (
                        <div className={tableClass("users-wrap", "user-report-scroll")}>
                          <table className={tableClass("users", "compact")}>
                            <thead>
                              <tr>
                                <th>تاریخ و ساعت</th>
                                <th>نوع فعالیت</th>
                                <th>کتاب درسی</th>
                                <th>ورودی / خروجی</th>
                                <th>مجموع توکن</th>
                                <th>هزینه (تومان)</th>
                              </tr>
                            </thead>
                            <tbody>
                              {usageReport.logs.map((log) => (
                                <tr key={log.id}>
                                  <td><small>{formatFaDateTime(log.created_at)}</small></td>
                                  <td><b>{actionLabels[log.action] ?? log.action}</b></td>
                                  <td>{log.book_title || (log.book_id ? `کتاب #${log.book_id}` : "—")}</td>
                                  <td>{formatFaNumber(log.prompt_tokens)} / {formatFaNumber(log.completion_tokens)}</td>
                                  <td><b>{formatFaNumber(log.total_tokens)}</b></td>
                                  <td>{formatFaNumber(log.cost_toman)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    <div className="user-report-panel">
                      <h3>تاریخچهٔ پرداخت‌ها و تخصیص پلن‌ها</h3>
                      {usageReport.transactions.length === 0 ? (
                        <div className="usage-empty">تراکنش یا تخصیص پلنی برای این کاربر ثبت نشده است.</div>
                      ) : (
                        <div className={tableClass("users-wrap", "user-report-scroll")}>
                          <table className={tableClass("users", "compact")}>
                            <thead>
                              <tr>
                                <th>تاریخ</th>
                                <th>پلن</th>
                                <th>روش / درگاه</th>
                                <th>مبلغ (تومان)</th>
                                <th>توکن و مدت</th>
                                <th>وضعیت / پیگیری</th>
                              </tr>
                            </thead>
                            <tbody>
                              {usageReport.transactions.map((tx) => (
                                <tr key={tx.id}>
                                  <td><small>{formatFaDateTime(tx.paid_at ?? tx.created_at)}</small></td>
                                  <td><b>{tx.plan_name}</b></td>
                                  <td>{providerLabels[tx.provider] ?? tx.provider}</td>
                                  <td>{formatFaNumber(tx.amount_toman)}</td>
                                  <td>{formatFaNumber(tx.tokens_granted)} توکن · {formatFaNumber(tx.duration_days)} روز</td>
                                  <td>
                                    <span className={`badge-pill ${tx.status === "paid" ? "done" : "failed"}`}>
                                      {tx.status === "paid" ? "تأییدشده" : tx.status}
                                    </span>
                                    {tx.ref_id && <small dir="ltr">Ref: {tx.ref_id}</small>}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                ) : null}
              </section>
            )}

            {editingUser && (
              <section className={cardClass("admin")}>
                <div className="card-heading">
                  <div>
                    <h2>مدیریت حساب کاربر <span dir="ltr">{editingUser.phone_number}</span></h2>
                    <p>تخصیص پلن، افزایش توکن، تغییر مدت اعتبار یا فعال/غیرفعال‌سازی دسترسی.</p>
                  </div>
                  <button type="button" className="icon-button" onClick={() => setEditingUser(null)} aria-label="بستن">
                    <XCircle size={18} />
                  </button>
                </div>
                <form className="admin-form" onSubmit={handleSaveUser}>
                  <div className="form-row">
                    <label className="form-field">
                      <span>تغییر پلن</span>
                      <select value={editUserPlan} onChange={(e) => setEditUserPlan(e.target.value)}>
                        <option value="trial">هدیه ثبت‌نام (trial)</option>
                        {plans.map((p) => (
                          <option key={p.code} value={p.code}>
                            {p.name} ({formatFaNumber(p.token_quota)} توکن / {p.duration_days} روز)
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      <span>افزایش / کاهش توکن (اختیاری)</span>
                      <input
                        type="number"
                        placeholder="مثلاً 100000"
                        value={editUserAddTokens}
                        onChange={(e) => setEditUserAddTokens(e.target.value)}
                      />
                    </label>
                    <label className="form-field">
                      <span>تمدید اعتبار از امروز (روز، اختیاری)</span>
                      <input
                        type="number"
                        min={1}
                        placeholder="مثلاً 30"
                        value={editUserDurationDays}
                        onChange={(e) => setEditUserDurationDays(e.target.value)}
                      />
                    </label>
                  </div>
                  <div className="admin-inline-checks">
                    <label className="plan-active-toggle">
                      <input
                        type="checkbox"
                        checked={editUserApplyPlanDefaults}
                        onChange={(e) => setEditUserApplyPlanDefaults(e.target.checked)}
                      />
                      <span>سهمیه توکن و مدت روز پلن انتخابی را روی حساب اعمال کن</span>
                    </label>
                    <label className="plan-active-toggle">
                      <input
                        type="checkbox"
                        checked={editUserActive}
                        onChange={(e) => setEditUserActive(e.target.checked)}
                      />
                      <span>حساب کاربری فعال باشد</span>
                    </label>
                  </div>
                  <div className="admin-inline-actions" style={{ gap: 10, flexWrap: "wrap" }}>
                    <button type="submit" className={buttonClass("primary")} disabled={userSaving}>
                      {userSaving ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
                      اعمال تغییرات کاربر
                    </button>
                    <button
                      type="button"
                      className={buttonClass("outline")}
                      disabled={revokingSessions}
                      onClick={() => void handleRevokeUserSessions(editingUser.id)}
                    >
                      {revokingSessions ? <LoaderCircle className="spin" size={15} /> : <ShieldOff size={15} />}
                      بستن تمام نشست‌های فعال کاربر
                    </button>
                  </div>
                </form>

                <div className="admin-sub-divider" style={{ margin: "18px 0 12px" }} />
                <div className="card-heading" style={{ marginBottom: 10 }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 13 }}>نشست‌های ورود اخیر کاربر</h3>
                    <p style={{ margin: "4px 0 0", fontSize: 11 }}>دستگاه‌ها و آی‌پی‌های ورود این دانش‌آموز</p>
                  </div>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    disabled={userSessionsLoading}
                    onClick={() => void fetchUserSessions(editingUser.id)}
                  >
                    <RefreshCw size={13} className={userSessionsLoading ? "spin" : ""} /> بروزرسانی نشست‌ها
                  </button>
                </div>
                {userSessionsLoading ? (
                  <div className="review-loading">
                    <LoaderCircle className="spin" size={16} />
                    <span>در حال دریافت نشست‌ها...</span>
                  </div>
                ) : userSessions.length === 0 ? (
                  <div className="usage-empty">هیچ نشستی برای این کاربر ثبت نشده است.</div>
                ) : (
                  <div className={tableClass("users-wrap", "user-report-scroll")}>
                    <table className={tableClass("users", "compact")}>
                      <thead>
                        <tr>
                          <th>دستگاه / مرورگر</th>
                          <th>IP</th>
                          <th>وضعیت</th>
                          <th>آخرین فعالیت</th>
                        </tr>
                      </thead>
                      <tbody>
                        {userSessions.map((sess) => (
                          <tr key={sess.id}>
                            <td><small dir="ltr">{sess.user_agent || "نامشخص"}</small></td>
                            <td><small dir="ltr">{sess.ip_address || "—"}</small></td>
                            <td>
                              <span className={`badge-pill ${sess.is_active ? "done" : "failed"}`}>
                                {sess.is_active ? "فعال" : sess.revoked_at ? "لغوشده" : "منقضی"}
                              </span>
                            </td>
                            <td><small>{formatFaDateTime(sess.last_seen_at)}</small></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            )}
          </div>
  );
}
