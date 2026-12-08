"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/apiClient";
import { Archive, Bell, RefreshCw, ShieldAlert } from "lucide-react";
import { buttonClass, cardClass } from "@/components/ui";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized?: () => void;
};

type Overview = {
  classrooms_total: number;
  classrooms_active: number;
  active_members: number;
  assignments_total: number;
  submissions_total: number;
  graded_submissions: number;
  parent_links_active: number;
  parent_links_pending: number;
  notifications_total: number;
  deliveries_sent: number;
  deliveries_skipped: number;
};

type AdminRoom = {
  id: string;
  title: string;
  teacher_name: string | null;
  join_code: string | null;
  grade_number: number | null;
  member_count: number;
  assignment_count: number;
  is_active: boolean;
  is_archived: boolean;
};

type AdminLink = {
  id: string;
  guardian_name: string | null;
  student_name: string | null;
  relationship_label: string;
  status: string;
  daily_credit_limit: number | null;
  monthly_credit_limit: number | null;
};

export default function AdminClassroomsPanel({ authHeaders, onUnauthorized }: Props) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [rooms, setRooms] = useState<AdminRoom[]>([]);
  const [links, setLinks] = useState<AdminLink[]>([]);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  const [bcRole, setBcRole] = useState("all");
  const [bcCategory, setBcCategory] = useState("system");
  const [bcTitle, setBcTitle] = useState("");
  const [bcBody, setBcBody] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [oRes, rRes, lRes] = await Promise.allSettled([
        api.get("/api/v1/admin/classrooms/overview", { headers: authHeaders }),
        api.get("/api/v1/admin/classrooms?limit=50", { headers: authHeaders }),
        api.get("/api/v1/admin/classrooms/parent-links?limit=50", { headers: authHeaders }),
      ]);
      if (
        (oRes.status === "rejected" && oRes.reason instanceof ApiError && oRes.reason.status === 401) ||
        (rRes.status === "rejected" && rRes.reason instanceof ApiError && rRes.reason.status === 401) ||
        (lRes.status === "rejected" && lRes.reason instanceof ApiError && lRes.reason.status === 401)
      ) {
        onUnauthorized?.();
        return;
      }
      if (oRes.status === "fulfilled") setOverview(oRes.value as Overview);
      if (rRes.status === "fulfilled")
        setRooms(((rRes.value as { items?: AdminRoom[] }).items ?? []) as AdminRoom[]);
      if (lRes.status === "fulfilled")
        setLinks(((lRes.value as { items?: AdminLink[] }).items ?? []) as AdminLink[]);
    } finally {
      setLoading(false);
    }
  }, [authHeaders, onUnauthorized]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadAll();
    });
    return () => {
      cancelled = true;
    };
  }, [loadAll]);

  const toggleArchive = async (room: AdminRoom) => {
    try {
      await api.patch(
        `/api/v1/admin/classrooms/${encodeURIComponent(room.id)}`,
        { is_archived: !room.is_archived, is_active: room.is_archived },
        { headers: authHeaders },
      );
      setBanner(`وضعیت کلاس «${room.title}» به‌روزرسانی شد.`);
      void loadAll();
    } catch {
      // preserved: silent on failure (old code only acted on res.ok)
    }
  };

  const revokeLink = async (linkId: string) => {
    try {
      await api.post(`/api/v1/admin/classrooms/parent-links/${encodeURIComponent(linkId)}/revoke`, undefined, {
        headers: authHeaders,
      });
      setBanner("اتصال والد-فرزند با ثبت در Audit Log لغو شد.");
      void loadAll();
    } catch {
      // preserved: silent on failure
    }
  };

  const sendBroadcast = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bcTitle.trim() || !bcBody.trim()) return;
    try {
      const data = await api.post<{ recipients: number; sent: number; suppressed: number }>(
        "/api/v1/admin/classrooms/notifications/broadcast",
        {
          target_role: bcRole,
          category: bcCategory,
          title: bcTitle.trim(),
          body: bcBody.trim(),
          channels: ["in_app"],
        },
        { headers: authHeaders },
      );
      setBcTitle("");
      setBcBody("");
      setBanner(
        `اطلاعیه ارسال شد: ${data.sent} ارسال‌شده، ${data.suppressed} متوقف‌شده به‌دلیل خاموش بودن ترجیح کاربر (از ${data.recipients} مخاطب).`,
      );
      void loadAll();
    } catch {
      // preserved: silent on failure (old code only acted on res.ok)
    }
  };

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>نظارت کلاس‌ها، پیوند والد-فرزند و اعلان‌ها</h2>
        <button type="button" className={buttonClass("outline")} onClick={() => void loadAll()} disabled={loading}>
          <RefreshCw size={14} /> بروزرسانی
        </button>
      </div>

      {banner ? (
        <div
          role="status"
          style={{
            padding: "10px 14px",
            borderRadius: 10,
            background: "color-mix(in srgb, var(--color-info) 10%, transparent)",
            border: "1px solid rgba(37,99,235,0.28)",
            fontSize: 13,
          }}
        >
          {banner}
        </div>
      ) : null}

      {overview ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
          <div className={cardClass("admin")} style={{ padding: 12 }}>
            <div style={{ fontSize: 12, opacity: 0.7 }}>کلاس‌های فعال / کل</div>
            <strong style={{ fontSize: 20 }}>
              {overview.classrooms_active} / {overview.classrooms_total}
            </strong>
          </div>
          <div className={cardClass("admin")} style={{ padding: 12 }}>
            <div style={{ fontSize: 12, opacity: 0.7 }}>اعضای فعال کلاس‌ها</div>
            <strong style={{ fontSize: 20 }}>{overview.active_members}</strong>
          </div>
          <div className={cardClass("admin")} style={{ padding: 12 }}>
            <div style={{ fontSize: 12, opacity: 0.7 }}>تصحیح‌شده / ارسال‌شده</div>
            <strong style={{ fontSize: 20 }}>
              {overview.graded_submissions} / {overview.submissions_total}
            </strong>
          </div>
          <div className={cardClass("admin")} style={{ padding: 12 }}>
            <div style={{ fontSize: 12, opacity: 0.7 }}>اتصال والد فعال / در انتظار</div>
            <strong style={{ fontSize: 20 }}>
              {overview.parent_links_active} / {overview.parent_links_pending}
            </strong>
          </div>
          <div className={cardClass("admin")} style={{ padding: 12 }}>
            <div style={{ fontSize: 12, opacity: 0.7 }}>ارسال اعلان / رد ترجیح</div>
            <strong style={{ fontSize: 20 }}>
              {overview.deliveries_sent} / {overview.deliveries_skipped}
            </strong>
          </div>
        </div>
      ) : null}

      <section className={cardClass("admin")} style={{ padding: 14, display: "grid", gap: 10 }}>
        <h3 style={{ margin: 0, fontSize: 15 }}>فهرست کلاس‌های معلمان ({rooms.length})</h3>
        {rooms.length === 0 ? (
          <p style={{ opacity: 0.7, fontSize: 13 }}>هنوز کلاسی ثبت نشده است.</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: "right", borderBottom: "1px solid rgba(0,0,0,0.12)" }}>
                  <th style={{ padding: 8 }}>عنوان کلاس</th>
                  <th style={{ padding: 8 }}>معلم</th>
                  <th style={{ padding: 8 }}>کد عضویت</th>
                  <th style={{ padding: 8 }}>اعضا</th>
                  <th style={{ padding: 8 }}>تکالیف</th>
                  <th style={{ padding: 8 }}>وضعیت</th>
                  <th style={{ padding: 8 }}>عملیات</th>
                </tr>
              </thead>
              <tbody>
                {rooms.map((r) => (
                  <tr key={r.id} style={{ borderBottom: "1px solid rgba(0,0,0,0.06)" }}>
                    <td style={{ padding: 8 }}>{r.title}</td>
                    <td style={{ padding: 8 }}>{r.teacher_name ?? "—"}</td>
                    <td style={{ padding: 8, fontFamily: "monospace" }} dir="ltr">
                      {r.join_code}
                    </td>
                    <td style={{ padding: 8 }}>{r.member_count}</td>
                    <td style={{ padding: 8 }}>{r.assignment_count}</td>
                    <td style={{ padding: 8 }}>{r.is_archived ? "آرشیو" : r.is_active ? "فعال" : "بسته"}</td>
                    <td style={{ padding: 8 }}>
                      <button type="button" className={buttonClass("outline")} onClick={() => void toggleArchive(r)}>
                        <Archive size={13} /> {r.is_archived ? "بازگردانی" : "آرشیو"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className={cardClass("admin")} style={{ padding: 14, display: "grid", gap: 10 }}>
        <h3 style={{ margin: 0, fontSize: 15 }}>نظارت اتصالات دوطرفهٔ والد-فرزند ({links.length})</h3>
        {links.length === 0 ? (
          <p style={{ opacity: 0.7, fontSize: 13 }}>هیچ اتصال والد-فرزندی ثبت نشده است.</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: "right", borderBottom: "1px solid rgba(0,0,0,0.12)" }}>
                  <th style={{ padding: 8 }}>والد</th>
                  <th style={{ padding: 8 }}>دانش‌آموز</th>
                  <th style={{ padding: 8 }}>نسبت</th>
                  <th style={{ padding: 8 }}>وضعیت</th>
                  <th style={{ padding: 8 }}>سقف روزانه/ماهانه</th>
                  <th style={{ padding: 8 }}>عملیات</th>
                </tr>
              </thead>
              <tbody>
                {links.map((l) => (
                  <tr key={l.id} style={{ borderBottom: "1px solid rgba(0,0,0,0.06)" }}>
                    <td style={{ padding: 8 }}>{l.guardian_name ?? "—"}</td>
                    <td style={{ padding: 8 }}>{l.student_name ?? "—"}</td>
                    <td style={{ padding: 8 }}>{l.relationship_label}</td>
                    <td style={{ padding: 8 }}>{l.status}</td>
                    <td style={{ padding: 8 }}>
                      {l.daily_credit_limit ?? "∞"} / {l.monthly_credit_limit ?? "∞"}
                    </td>
                    <td style={{ padding: 8 }}>
                      {l.status === "active" || l.status === "pending_student" ? (
                        <button type="button" className={buttonClass("outline")} onClick={() => void revokeLink(l.id)}>
                          <ShieldAlert size={13} /> لغو
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className={cardClass("admin")} style={{ padding: 14, display: "grid", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Bell size={16} />
          <h3 style={{ margin: 0, fontSize: 15 }}>ارسال اطلاعیهٔ همگانی (با احترام به تنظیمات کاربر)</h3>
        </div>
        <form onSubmit={(e) => void sendBroadcast(e)} style={{ display: "grid", gap: 8 }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <select
              value={bcRole}
              onChange={(e) => setBcRole(e.target.value)}
              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            >
              <option value="all">همهٔ نقش‌ها</option>
              <option value="student">فقط دانش‌آموزان</option>
              <option value="teacher">فقط معلمان</option>
              <option value="guardian">فقط والدین</option>
            </select>
            <select
              value={bcCategory}
              onChange={(e) => setBcCategory(e.target.value)}
              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            >
              <option value="system">سیستمی</option>
              <option value="exam_reminders">یادآور آزمون</option>
              <option value="usage_alerts">هشدار مصرف</option>
              <option value="security_alerts">امنیتی</option>
            </select>
            <input
              value={bcTitle}
              onChange={(e) => setBcTitle(e.target.value)}
              placeholder="عنوان اطلاعیه…"
              required
              style={{ flex: 1, minWidth: 200, padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
            />
          </div>
          <textarea
            rows={2}
            value={bcBody}
            onChange={(e) => setBcBody(e.target.value)}
            placeholder="متن اطلاعیه…"
            required
            style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
          />
          <div>
            <button type="submit" className={buttonClass("primary")}>
              ارسال اطلاعیه
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
