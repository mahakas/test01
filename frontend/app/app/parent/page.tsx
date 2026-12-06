"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  HelpCircle,
  LoaderCircle,
  Lock,
  LogIn,
  LogOut,
  RefreshCw,
  Settings,
  ShieldCheck,
  UserCheck,
  Users,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";

type ParentMePayload = {
  user: {
    id: string;
    full_name: string | null;
    first_name: string | null;
    last_name: string | null;
    phone_number: string | null;
    email: string | null;
    role: string;
    is_active: boolean;
    created_at: string | null;
  };
  permissions: string[];
  linked_students: Array<{ id: string; full_name: string | null }>;
  linking: {
    enabled: boolean;
    status: string;
    message_fa: string;
  };
};

const PERMISSION_LABELS: Record<string, string> = {
  "parent.portal": "دسترسی به پنل والدین",
  "account.self": "مدیریت حساب و تنظیمات شخصی",
};

export default function ParentPortalPage() {
  const { user, authReady, authFetch, openLoginModal, requestLogout } = useAppContext();
  const [data, setData] = useState<ParentMePayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const isGuardianAllowed =
    user?.role === "guardian" || user?.role === "admin" || user?.role === "super_admin";

  const loadParentMe = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await authFetch("/api/v1/parent/me", { method: "GET" });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail ?? "بارگذاری اطلاعات پنل والدین انجام نشد.");
      }
      const payload = (await res.json()) as ParentMePayload;
      setData(payload);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "بارگذاری اطلاعات پنل والدین انجام نشد.");
    } finally {
      setLoading(false);
    }
  }, [authFetch]);

  useEffect(() => {
    if (!authReady || !user || !isGuardianAllowed) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) void loadParentMe();
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [authReady, isGuardianAllowed, loadParentMe, user]);

  const visibleData = authReady && user && isGuardianAllowed ? data : null;

  return (
    <main
      dir="rtl"
      style={{
        minHeight: "100vh",
        padding: "2rem 1rem",
        maxWidth: 920,
        margin: "0 auto",
        display: "flex",
        flexDirection: "column",
        gap: "1.25rem",
      }}
    >
      <header
        className="account-card"
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "1rem",
          padding: "1.25rem 1.5rem",
          borderRadius: "var(--radius-lg, 16px)",
          border: "1px solid var(--border-subtle, #e2e8f0)",
          background: "var(--surface-card, #ffffff)",
        }}
      >
        <div>
          <h1 style={{ display: "flex", alignItems: "center", gap: 8, margin: 0, fontSize: "1.35rem" }}>
            <Users size={22} /> پنل والدین و اولیای گرامی (درسیار)
          </h1>
          <p style={{ margin: "0.35rem 0 0", opacity: 0.78, fontSize: "0.92rem" }}>
            فضای اختصاصی و جداشده برای مدیریت حساب ولی و پیگیری وضعیت اتصال فرزند
          </p>
        </div>
        {user && (
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <Link href="/app/account/profile" className="outline-button">
              <Settings size={15} /> پروفایل و حساب
            </Link>
            <button type="button" className="outline-button" onClick={requestLogout}>
              <LogOut size={15} /> خروج
            </button>
          </div>
        )}
      </header>

      {!authReady && (
        <section
          aria-busy="true"
          style={{
            padding: "2rem",
            textAlign: "center",
            borderRadius: "var(--radius-lg, 16px)",
            border: "1px solid var(--border-subtle, #e2e8f0)",
            background: "var(--surface-card, #ffffff)",
          }}
        >
          <LoaderCircle size={22} className="spin" />
          <p style={{ marginTop: "0.75rem" }}>در حال بررسی نشست کاربری…</p>
        </section>
      )}

      {authReady && !user && (
        <section
          style={{
            padding: "2rem",
            borderRadius: "var(--radius-lg, 16px)",
            border: "1px solid var(--border-subtle, #e2e8f0)",
            background: "var(--surface-card, #ffffff)",
            display: "flex",
            flexDirection: "column",
            alignItems: "flex-start",
            gap: "0.9rem",
          }}
        >
          <h2 style={{ margin: 0, fontSize: "1.1rem" }}>ورود به حساب والد / ولی</h2>
          <p style={{ margin: 0, opacity: 0.85, lineHeight: 1.7 }}>
            برای مشاهدهٔ وضعیت حساب ولی و دسترسی به تنظیمات شخصی، با شماره موبایل ثبت‌شده وارد شوید.
          </p>
          <button
            type="button"
            className="primary-button"
            onClick={() => openLoginModal("برای ورود به پنل والدین، با حساب کاربری ولی وارد شوید.")}
          >
            <LogIn size={16} /> ورود به پنل والدین
          </button>
        </section>
      )}

      {authReady && user && !isGuardianAllowed && (
        <section
          role="alert"
          style={{
            padding: "1.75rem",
            borderRadius: "var(--radius-lg, 16px)",
            border: "1px solid var(--border-subtle, #e2e8f0)",
            background: "var(--surface-card, #ffffff)",
            display: "flex",
            flexDirection: "column",
            gap: "0.75rem",
          }}
        >
          <h2 style={{ display: "flex", alignItems: "center", gap: 8, margin: 0, fontSize: "1.1rem" }}>
            <Lock size={18} /> این صفحه ویژهٔ نقش «والد / ولی» است
          </h2>
          <p style={{ margin: 0, opacity: 0.85 }}>
            نقش فعلی حساب شما با پنل والدین مطابقت ندارد. می‌توانید به فضای یادگیری بازگردید.
          </p>
          <div>
            <Link href="/app" className="outline-button">
              بازگشت به فضای مطالعه
            </Link>
          </div>
        </section>
      )}

      {authReady && user && isGuardianAllowed && (
        <>
          {error && (
            <section
              role="alert"
              style={{
                padding: "1rem 1.25rem",
                borderRadius: "var(--radius-md, 12px)",
                border: "1px solid #fecaca",
                background: "#fef2f2",
                color: "#991b1b",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "1rem",
              }}
            >
              <span>{error}</span>
              <button type="button" className="outline-button" onClick={() => void loadParentMe()}>
                <RefreshCw size={14} /> تلاش مجدد
              </button>
            </section>
          )}

          {loading && !visibleData && (
            <section
              aria-busy="true"
              style={{
                padding: "2rem",
                textAlign: "center",
                borderRadius: "var(--radius-lg, 16px)",
                border: "1px solid var(--border-subtle, #e2e8f0)",
                background: "var(--surface-card, #ffffff)",
              }}
            >
              <LoaderCircle size={20} className="spin" />
              <p>در حال دریافت اطلاعات پنل والدین…</p>
            </section>
          )}

          {visibleData && (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "1rem" }}>
              <section
                style={{
                  padding: "1.35rem",
                  borderRadius: "var(--radius-lg, 16px)",
                  border: "1px solid var(--border-subtle, #e2e8f0)",
                  background: "var(--surface-card, #ffffff)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "0.65rem",
                }}
              >
                <h2 style={{ display: "flex", alignItems: "center", gap: 8, margin: 0, fontSize: "1.05rem" }}>
                  <UserCheck size={18} /> وضعیت حساب ولی
                </h2>
                <p style={{ margin: 0 }}>
                  <b>نام:</b> {visibleData.user.full_name || "ثبت‌نشده"}
                </p>
                <p style={{ margin: 0 }}>
                  <b>شماره موبایل:</b>{" "}
                  <span dir="ltr">{visibleData.user.phone_number || "—"}</span>
                </p>
                {visibleData.user.email && (
                  <p style={{ margin: 0 }}>
                    <b>ایمیل:</b> <span dir="ltr">{visibleData.user.email}</span>
                  </p>
                )}
                <p style={{ margin: 0 }}>
                  <b>وضعیت:</b> {visibleData.user.is_active ? "فعال" : "غیرفعال"}
                </p>
                <div style={{ marginTop: "0.35rem" }}>
                  <b style={{ display: "block", marginBottom: "0.35rem" }}>مجوزهای فعال نقش:</b>
                  <ul style={{ margin: 0, paddingRight: "1.2rem", lineHeight: 1.8 }}>
                    {visibleData.permissions.map((perm) => (
                      <li key={perm}>{PERMISSION_LABELS[perm] ?? perm}</li>
                    ))}
                  </ul>
                </div>
              </section>

              <section
                style={{
                  padding: "1.35rem",
                  borderRadius: "var(--radius-lg, 16px)",
                  border: "1px solid var(--border-subtle, #e2e8f0)",
                  background: "var(--surface-card, #ffffff)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "0.7rem",
                }}
              >
                <h2 style={{ display: "flex", alignItems: "center", gap: 8, margin: 0, fontSize: "1.05rem" }}>
                  <ShieldCheck size={18} /> اتصال فرزند و حریم خصوصی
                </h2>
                <p style={{ margin: 0, lineHeight: 1.75 }}>{visibleData.linking.message_fa}</p>
                <p style={{ margin: 0, opacity: 0.78, fontSize: "0.9rem" }}>
                  فرزندان متصل فعلی: <b>{visibleData.linked_students.length}</b>
                </p>
                <p style={{ margin: 0, opacity: 0.78, fontSize: "0.86rem" }}>
                  جداسازی امنیتی: مسیرهای اختصاصی یادگیری دانش‌آموزان و پنل مدیریت از این حساب جدا
                  هستند.
                </p>
              </section>
            </div>
          )}

          <nav
            aria-label="دسترسی سریع حساب کاربری"
            style={{
              padding: "1.15rem 1.35rem",
              borderRadius: "var(--radius-lg, 16px)",
              border: "1px solid var(--border-subtle, #e2e8f0)",
              background: "var(--surface-card, #ffffff)",
              display: "flex",
              flexWrap: "wrap",
              gap: "0.65rem",
            }}
          >
            <Link href="/app/account/profile" className="outline-button">
              ویرایش پروفایل و رمز عبور
            </Link>
            <Link href="/app/account/settings" className="outline-button">
              تنظیمات عمومی و ظاهر
            </Link>
            <Link href="/app/account/settings/privacy" className="outline-button">
              نشست‌های فعال و امنیت
            </Link>
            <Link href="/app/account/help" className="outline-button">
              <HelpCircle size={15} /> راهنما
            </Link>
            {(user.role === "admin" || user.role === "super_admin") && (
              <Link href="/admin" className="outline-button">
                بازگشت به پنل مدیریت
              </Link>
            )}
          </nav>
        </>
      )}
    </main>
  );
}
