"use client";

import Link from "next/link";
import type React from "react";
import { ArrowRight, Eye, EyeOff, LoaderCircle, LockKeyhole } from "lucide-react";
import { buttonClass, cx } from "@/components/ui";

export type AdminLoginScreenProps = {
  authState: "checking" | "locked";
  legacyLoginEnabled: boolean;
  username: string;
  password: string;
  showPassword: boolean;
  authBusy: boolean;
  authError: string;
  onUsernameChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onTogglePassword: () => void;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
};

export default function AdminLoginScreen({
  authState,
  legacyLoginEnabled,
  username,
  password,
  showPassword,
  authBusy,
  authError,
  onUsernameChange,
  onPasswordChange,
  onTogglePassword,
  onSubmit,
}: AdminLoginScreenProps) {
  const setUsername = onUsernameChange;
  const setPassword = onPasswordChange;
  const setShowPassword = (_updater: (prev: boolean) => boolean) => onTogglePassword();
  const handleLogin = onSubmit;

  if (authState === "checking") {
    return (
      <main className="admin-login-shell" dir="rtl">
        <div className="admin-login-card">
          <div className="admin-login-icon">
            <LoaderCircle size={24} className="spin" />
          </div>
          <h1>بررسی دسترسی مدیریت...</h1>
        </div>
      </main>
    );
  }

  if (authState === "locked") {
    return (
      <main className="admin-login-shell" dir="rtl">
        <section className="admin-login-card" aria-labelledby="admin-login-title">
          <div className="admin-login-icon">
            <LockKeyhole size={24} />
          </div>
          <span className="eyebrow">دسترسی محدود</span>
          <h1 id="admin-login-title">ورود به پنل مدیریت درسیار</h1>
          <p>این بخش از محیط دانش‌آموز جداست و فقط مدیران سامانه به آن دسترسی دارند.</p>
          {legacyLoginEnabled ? (
            <form onSubmit={handleLogin} className="admin-form">
            <label className="form-field">
              <span>نام کاربری</span>
              <input
                type="text"
                dir="ltr"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                placeholder="admin"
                autoComplete="username"
                autoFocus
              />
            </label>
            <label className="form-field">
              <span>رمز عبور</span>
              <div className="password-input-wrap">
                <input
                  type={showPassword ? "text" : "password"}
                  dir="ltr"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="رمز عبور را وارد کنید"
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "مخفی کردن رمز" : "نمایش رمز"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </label>
            {authError && <div className="inline-error">{authError}</div>}
            <button className={cx(buttonClass("primary"), "admin-submit")} type="submit" disabled={authBusy}>
              {authBusy ? <LoaderCircle size={17} className="spin" /> : <LockKeyhole size={17} />}
              ورود به پنل مدیریت
            </button>
            </form>
          ) : (
            <p className="inline-error">
              ورود با رمز مشترک در production غیرفعال است. ابتدا از صفحهٔ اصلی با حساب کاربری دارای نقش مدیر وارد شوید و سپس این صفحه را دوباره باز کنید. <Link href="/">رفتن به صفحهٔ اصلی</Link>
            </p>
          )}
          <Link className="back-link admin-login-back" href="/">
            <ArrowRight size={16} /> بازگشت به سایت
          </Link>
        </section>
      </main>
    );
  }


  return null;
}
