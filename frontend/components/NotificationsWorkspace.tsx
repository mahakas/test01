"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CheckCheck, Send, Settings, ShieldCheck, Trash2, X } from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import { buttonClass, cardClass } from "@/components/ui";

type DeliveryRow = {
  id?: string;
  channel: string;
  status: string;
  detail: string | null;
};

type NotificationItem = {
  id: string;
  category: string;
  title: string;
  body: string;
  severity: string;
  action_url: string | null;
  metadata?: Record<string, unknown>;
  is_read: boolean;
  created_at: string | null;
  deliveries?: DeliveryRow[];
};

type StudentLink = {
  link_id: string;
  guardian_name: string | null;
  guardian_phone_masked: string | null;
  relationship_label: string;
  status: string;
  daily_credit_limit: number | null;
  monthly_credit_limit: number | null;
};

const CATEGORY_LABELS: Record<string, string> = {
  all: "همه",
  parent_link: "اتصال والد",
  classroom: "کلاس و تکلیف",
  exam_reminders: "یادآور آزمون",
  usage_alerts: "هشدار مصرف",
  plan_expiry_reminders: "تمدید پلن",
  security_alerts: "امنیت",
  system: "سیستمی",
};

const CHANNEL_LABELS: Record<string, string> = {
  in_app: "درون‌برنامه",
  email: "ایمیل",
  sms: "پیامک",
};

const STATUS_LABELS: Record<string, string> = {
  sent: "ارسال شد",
  skipped_preference: "خاموش در تنظیمات",
  skipped_no_contact: "بدون اطلاعات تماس",
  failed: "ناموفق",
};

export default function NotificationsWorkspace() {
  const { user, authReady, authFetch, openLoginModal } = useAppContext();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [filterCat, setFilterCat] = useState<string>("all");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [testCat, setTestCat] = useState("exam_reminders");
  const [studentLinks, setStudentLinks] = useState<StudentLink[]>([]);
  const [codeByLink, setCodeByLink] = useState<Record<string, string>>({});

  const isStudent = user?.role === "student";

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    try {
      const qs = new URLSearchParams({ limit: "60" });
      if (unreadOnly) qs.set("unread_only", "true");
      if (filterCat !== "all") qs.set("category", filterCat);
      const res = await authFetch(`/api/v1/notifications?${qs.toString()}`, { method: "GET" });
      if (res.ok) {
        const data = (await res.json()) as {
          items?: NotificationItem[];
          unread_count?: number;
        };
        setItems(data.items ?? []);
        setUnreadCount(Number(data.unread_count ?? 0));
      }
      if (isStudent) {
        const lRes = await authFetch("/api/v1/parent/student/links", { method: "GET" });
        if (lRes.ok) {
          const lData = (await lRes.json()) as { items?: StudentLink[] };
          setStudentLinks(lData.items ?? []);
        }
      }
    } finally {
      setLoading(false);
    }
  }, [authFetch, filterCat, isStudent, unreadOnly, user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadAll();
    });
    return () => {
      cancelled = true;
    };
  }, [loadAll, user]);

  if (!authReady) {
    return <div className={cardClass("account")}>در حال بررسی نشست…</div>;
  }
  if (!user) {
    return (
      <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
        <Bell size={28} style={{ margin: "0 auto 12px" }} />
        <h2>مرکز اعلان‌ها</h2>
        <p style={{ opacity: 0.75, marginBottom: 16 }}>
          برای مشاهدهٔ اعلان‌ها و تأیید درخواست‌های اتصال وارد حساب خود شوید.
        </p>
        <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
          ورود به حساب
        </button>
      </div>
    );
  }

  const handleMarkRead = async (id: string) => {
    const res = await authFetch(`/api/v1/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
    if (res.ok) void loadAll();
  };

  const handleMarkAll = async () => {
    const res = await authFetch("/api/v1/notifications/read-all", { method: "POST" });
    if (res.ok) {
      setBanner("همهٔ اعلان‌ها به عنوان خوانده‌شده علامت خوردند.");
      void loadAll();
    }
  };

  const handleDelete = async (id: string) => {
    const res = await authFetch(`/api/v1/notifications/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (res.ok) void loadAll();
  };

  const handleTestDispatch = async () => {
    setBanner(null);
    const res = await authFetch("/api/v1/notifications/test-dispatch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: testCat,
        title: `اعلان آزمایشی (${CATEGORY_LABELS[testCat] ?? testCat})`,
        body: "این پیام با رعایت کامل تنظیمات اعلان‌های شما بررسی و ارسال شد.",
        channels: ["in_app", "email", "sms"],
      }),
    });
    if (res.ok) {
      const data = (await res.json()) as { suppressed?: boolean; reason?: string; sent?: boolean };
      if (data.suppressed) {
        setBanner("ارسال اعلان متوقف شد چون این دسته در تنظیمات اعلان‌های شما خاموش است.");
      } else {
        setBanner("اعلان آزمایشی مطابق تنظیمات کانال‌های فعال ثبت شد.");
      }
      void loadAll();
    }
  };

  const handleLinkRespond = async (linkId: string, action: "approve" | "reject") => {
    setBanner(null);
    const code = (codeByLink[linkId] ?? "").trim();
    const res = await authFetch(`/api/v1/parent/student/links/${encodeURIComponent(linkId)}/respond`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, code: action === "approve" ? code : undefined }),
    });
    const data = (await res.json().catch(() => ({}))) as { detail?: string };
    if (!res.ok) {
      setBanner(data.detail ?? "خطا در ثبت پاسخ اتصال والد.");
      return;
    }
    setBanner(action === "approve" ? "اتصال والد با موفقیت تأیید شد." : "درخواست اتصال رد شد.");
    void loadAll();
  };

  const handleRevokeLink = async (linkId: string) => {
    const res = await authFetch(`/api/v1/parent/links/${encodeURIComponent(linkId)}`, {
      method: "DELETE",
    });
    if (res.ok) {
      setBanner("دسترسی والد لغو شد.");
      void loadAll();
    }
  };

  const pendingParentLinks = studentLinks.filter((l) => l.status === "pending_student");
  const activeParentLinks = studentLinks.filter((l) => l.status === "active");

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <div
        className={cardClass("account")}
        style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", justifyContent: "space-between" }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>مرکز اعلان‌ها ({unreadCount} خوانده‌نشده)</h1>
          <p style={{ margin: "4px 0 0", fontSize: 13, opacity: 0.75 }}>
            همهٔ اعلان‌های درون‌برنامه‌ای، ایمیل و پیامک با رعایت مستقیم ترجیحات شما مدیریت می‌شوند.
          </p>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {unreadCount > 0 ? (
            <button type="button" className={buttonClass("outline")} onClick={() => void handleMarkAll()}>
              <CheckCheck size={15} /> خواندن همه
            </button>
          ) : null}
          <Link href="/app/account/settings/notifications" className={buttonClass("outline")}>
            <Settings size={15} /> تنظیمات اعلان‌ها
          </Link>
        </div>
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

      {isStudent && (pendingParentLinks.length > 0 || activeParentLinks.length > 0) ? (
        <section className={cardClass("account")} style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheck size={18} />
            <h2 style={{ margin: 0, fontSize: 16 }}>تأیید دوطرفه و مدیریت اتصال والد / ولی</h2>
          </div>
          {pendingParentLinks.map((lnk) => (
            <div
              key={lnk.link_id}
              style={{
                padding: 12,
                borderRadius: 10,
                border: "1px solid rgba(234,179,8,0.45)",
                background: "rgba(234,179,8,0.08)",
                display: "flex",
                flexWrap: "wrap",
                gap: 10,
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <div>
                <strong>{lnk.guardian_name ?? "والد / ولی"}</strong> ({lnk.relationship_label}) ·{" "}
                <span dir="ltr">{lnk.guardian_phone_masked}</span>
                <div style={{ fontSize: 12, opacity: 0.8 }}>
                  کد ۶ رقمی ارسال‌شده در اعلان زیر را وارد کنید تا اتصال فعال شود.
                </div>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  placeholder="کد ۶ رقمی"
                  aria-label="کد تأیید ۶ رقمی اتصال والد"
                  value={codeByLink[lnk.link_id] ?? ""}
                  onChange={(e) =>
                    setCodeByLink((prev) => ({ ...prev, [lnk.link_id]: e.target.value }))
                  }
                  style={{ width: 120, padding: "6px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
                />
                <button
                  type="button"
                  className={buttonClass("primary")}
                  onClick={() => void handleLinkRespond(lnk.link_id, "approve")}
                >
                  <Check size={14} /> تأیید
                </button>
                <button
                  type="button"
                  className={buttonClass("outline")}
                  onClick={() => void handleLinkRespond(lnk.link_id, "reject")}
                >
                  <X size={14} /> رد
                </button>
              </div>
            </div>
          ))}
          {activeParentLinks.map((lnk) => (
            <div
              key={lnk.link_id}
              style={{
                padding: 10,
                borderRadius: 10,
                border: "1px solid rgba(22,163,74,0.35)",
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 8,
              }}
            >
              <span style={{ fontSize: 13 }}>
                متصل به <strong>{lnk.guardian_name}</strong> ({lnk.relationship_label})
                {lnk.daily_credit_limit !== null ? ` · سقف روزانه: ${lnk.daily_credit_limit} کردیت` : ""}
              </span>
              <button
                type="button"
                className={buttonClass("outline")}
                onClick={() => void handleRevokeLink(lnk.link_id)}
              >
                لغو دسترسی
              </button>
            </div>
          ))}
        </section>
      ) : null}

      <section
        className={cardClass("account")}
        style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", justifyContent: "space-between" }}
      >
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {Object.entries(CATEGORY_LABELS).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setFilterCat(k)}
              className={filterCat === k ? buttonClass("primary") : buttonClass("outline")}
              style={{ fontSize: 12, padding: "5px 10px" }}
            >
              {label}
            </button>
          ))}
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12.5, marginInlineStart: 8 }}>
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => setUnreadOnly(e.target.checked)}
            />
            فقط خوانده‌نشده‌ها
          </label>
        </div>

        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <select
            aria-label="دسته اعلان آزمایشی"
            value={testCat}
            onChange={(e) => setTestCat(e.target.value)}
            style={{ padding: "5px 8px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)", fontSize: 12 }}
          >
            <option value="exam_reminders">یادآور آزمون</option>
            <option value="usage_alerts">هشدار مصرف</option>
            <option value="plan_expiry_reminders">تمدید پلن</option>
            <option value="security_alerts">امنیت</option>
          </select>
          <button type="button" className={buttonClass("outline")} onClick={() => void handleTestDispatch()}>
            <Send size={13} /> تست ارسال
          </button>
        </div>
      </section>

      <section style={{ display: "grid", gap: 10 }}>
        {loading ? (
          <div className={cardClass("account")}>در حال بارگذاری اعلان‌ها…</div>
        ) : items.length === 0 ? (
          <div className={cardClass("account")} style={{ textAlign: "center", padding: 28, opacity: 0.75 }}>
            هیچ اعلانی در این فیلتر وجود ندارد.
          </div>
        ) : (
          items.map((item) => (
            <article
              key={item.id}
              className={cardClass("account")}
              style={{
                borderInlineStart: item.is_read ? "3px solid transparent" : "3px solid #2563eb",
                display: "grid",
                gap: 8,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "flex-start" }}>
                <div>
                  <span style={{ fontSize: 11, opacity: 0.7 }}>
                    {CATEGORY_LABELS[item.category] ?? item.category}
                  </span>
                  <h3 style={{ margin: "2px 0 0", fontSize: 15 }}>{item.title}</h3>
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  {!item.is_read ? (
                    <button
                      type="button"
                      className={buttonClass("outline")}
                      onClick={() => void handleMarkRead(item.id)}
                      style={{ fontSize: 12, padding: "4px 8px" }}
                    >
                      خواندم
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    aria-label="حذف اعلان"
                    onClick={() => void handleDelete(item.id)}
                    style={{ padding: "4px 8px" }}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
              <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.8 }}>{item.body}</p>
              {item.deliveries && item.deliveries.length > 0 ? (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {item.deliveries.map((d, idx) => (
                    <span
                      key={d.id ?? `${item.id}-${d.channel}-${idx}`}
                      style={{
                        fontSize: 11,
                        padding: "2px 8px",
                        borderRadius: 999,
                        background:
                          d.status === "sent" ? "rgba(22,163,74,0.12)" : "rgba(100,116,139,0.14)",
                      }}
                    >
                      {CHANNEL_LABELS[d.channel] ?? d.channel}: {STATUS_LABELS[d.status] ?? d.status}
                    </span>
                  ))}
                </div>
              ) : null}
              {item.action_url ? (
                <div>
                  <Link href={item.action_url} style={{ fontSize: 12.5, color: "var(--color-info)" }}>
                    باز کردن بخش مرتبط ←
                  </Link>
                </div>
              ) : null}
            </article>
          ))
        )}
      </section>
    </div>
  );
}
