"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  Coins,
  HeartHandshake,
  Link2,
  LogIn,
  ShieldCheck,
  TrendingUp,
  Unlink,
  UserCheck,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import AccountShell from "@/components/AccountShell";
import { buttonClass, cardClass } from "@/components/ui";

type LinkedStudentSummary = {
  link_id: string;
  student_id: string | null;
  status: string;
  relationship_label: string;
  student_name: string | null;
  masked_phone: string | null;
  grade_level: number | null;
  daily_credit_limit: number | null;
  monthly_credit_limit: number | null;
  alert_on_low_score: number | null;
  alert_on_credit_pct: number | null;
  verified_at: string | null;
  expires_at?: string | null;
};

type ParentMeResponse = {
  user: {
    id: string;
    full_name: string;
    phone_number: string;
    email: string | null;
    role: string;
  };
  permissions: string[];
  linked_students: LinkedStudentSummary[];
  pending_links?: LinkedStudentSummary[];
  linking: {
    enabled: boolean;
    status: string;
    message_fa: string;
  };
};

type ChildWeeklyReport = {
  window_days: number;
  student: { id: string; full_name: string; grade_level: number | null; masked_phone: string | null };
  kpis: {
    exams_completed: number;
    avg_exam_score_out_of_20: number | null;
    flashcards_reviewed: number;
    unresolved_mistakes: number;
    planner_tasks_total: number;
    planner_tasks_done: number;
    planner_completion_pct: number;
    avg_bkt_p_know: number | null;
  };
  credits: {
    balance_credits: number;
    reserved_credits: number;
    daily_spent_credits: number;
    monthly_spent_credits: number;
    daily_credit_limit: number | null;
    monthly_credit_limit: number | null;
  };
  recent_exams: Array<{ id: string; title: string; score: number | null; scale: string }>;
  weak_areas: Array<{ book_title: string; skill_key: string; p_know: number }>;
  strong_areas: Array<{ book_title: string; skill_key: string; p_know: number }>;
  alerts: Array<{ code: string; severity: string; title: string; detail: string }>;
};

export default function ParentPortalPage() {
  const { user, authReady, authFetch, openLoginModal, preferences } = useAppContext();
  const lang = preferences.general.language === "en" ? "en" : "fa";
  const [data, setData] = useState<ParentMeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Two-way link request form
  const [studentPhone, setStudentPhone] = useState("");
  const [relLabel, setRelLabel] = useState("مادر");
  const [selectedChildId, setSelectedChildId] = useState<string | null>(null);
  const [report, setReport] = useState<ChildWeeklyReport | null>(null);

  // Spending cap form
  const [dailyCap, setDailyCap] = useState("");
  const [monthlyCap, setMonthlyCap] = useState("");
  const [lowScoreAlert, setLowScoreAlert] = useState("12");
  const [creditPctAlert, setCreditPctAlert] = useState("80");

  const isGuardianAllowed =
    user?.role === "guardian" || user?.role === "admin" || user?.role === "super_admin";

  const loadParentMe = useCallback(async () => {
    if (!authReady || !isGuardianAllowed) return;
    setLoading(true);
    setError(null);
    try {
      const res = await authFetch("/api/v1/parent/me", { method: "GET" });
      if (!res.ok) {
        const errPayload = (await res.json().catch(() => ({}))) as { detail?: string };
        setError(errPayload.detail ?? "خطا در دریافت اطلاعات پنل والدین.");
        return;
      }
      const payload = (await res.json()) as ParentMeResponse;
      setData(payload);
      const activeIds = (payload.linked_students ?? [])
        .map((c) => c.student_id)
        .filter((id): id is string => Boolean(id));
      setSelectedChildId((prev) => (prev && activeIds.includes(prev) ? prev : activeIds[0] ?? null));
    } catch {
      setError("ارتباط با سرور برقرار نشد.");
    } finally {
      setLoading(false);
    }
  }, [authFetch, authReady, isGuardianAllowed]);

  const loadChildReport = useCallback(
    async (studentId: string) => {
      const res = await authFetch(
        `/api/v1/parent/children/${encodeURIComponent(studentId)}/report?days=7`,
        { method: "GET" },
      );
      if (res.ok) {
        const rep = (await res.json()) as ChildWeeklyReport;
        setReport(rep);
        setDailyCap(rep.credits.daily_credit_limit !== null ? String(rep.credits.daily_credit_limit) : "");
        setMonthlyCap(rep.credits.monthly_credit_limit !== null ? String(rep.credits.monthly_credit_limit) : "");
      }
    },
    [authFetch],
  );

  useEffect(() => {
    if (!authReady || !isGuardianAllowed) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadParentMe();
    });
    return () => {
      cancelled = true;
    };
  }, [authReady, isGuardianAllowed, loadParentMe]);

  useEffect(() => {
    if (!selectedChildId || !data?.linking.enabled) return;
    const activeLink = data.linked_students.find((c) => c.student_id === selectedChildId);
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      if (activeLink) {
        setLowScoreAlert(activeLink.alert_on_low_score !== null ? String(activeLink.alert_on_low_score) : "12");
        setCreditPctAlert(activeLink.alert_on_credit_pct !== null ? String(activeLink.alert_on_credit_pct) : "80");
      }
      void loadChildReport(selectedChildId);
    });
    return () => {
      cancelled = true;
    };
  }, [data, loadChildReport, selectedChildId]);

  const handleRequestLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!studentPhone.trim()) return;
    setBanner(null);
    const res = await authFetch("/api/v1/parent/links", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ student_phone: studentPhone.trim(), relationship_label: relLabel }),
    });
    const payload = (await res.json().catch(() => ({}))) as { detail?: string; message_fa?: string };
    if (!res.ok) {
      setBanner(payload.detail ?? "خطا در ثبت درخواست اتصال.");
      return;
    }
    setStudentPhone("");
    setBanner(payload.message_fa ?? "درخواست اتصال و کد تأیید ۶ رقمی به دانش‌آموز ارسال شد.");
    void loadParentMe();
  };

  const handleSaveLimits = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChildId) return;
    setBanner(null);
    const res = await authFetch(
      `/api/v1/parent/children/${encodeURIComponent(selectedChildId)}/limits`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          daily_credit_limit: dailyCap.trim() === "" ? null : Number(dailyCap),
          monthly_credit_limit: monthlyCap.trim() === "" ? null : Number(monthlyCap),
          alert_on_low_score: lowScoreAlert.trim() === "" ? null : Number(lowScoreAlert),
          alert_on_credit_pct: creditPctAlert.trim() === "" ? null : Number(creditPctAlert),
        }),
      },
    );
    const payload = (await res.json().catch(() => ({}))) as { detail?: string };
    if (!res.ok) {
      setBanner(payload.detail ?? "خطا در ذخیرهٔ سقف مصرف.");
      return;
    }
    setBanner("سقف مصرف AI Credit و تنظیمات هشدار با موفقیت ذخیره و فعال شد.");
    void loadParentMe();
    void loadChildReport(selectedChildId);
  };

  const handleRevoke = async (linkId: string) => {
    const res = await authFetch(`/api/v1/parent/links/${encodeURIComponent(linkId)}`, {
      method: "DELETE",
    });
    if (res.ok) {
      setBanner("اتصال لغو شد و دسترسی به داده‌های دانش‌آموز بلافاصله بسته شد.");
      setReport(null);
      void loadParentMe();
    }
  };

  return (
    <AccountShell
      title="پنل والد / ولی"
      subtitle="اتصال امن دوطرفه به حساب فرزند، گزارش پیشرفت هفتگی، کنترل سقف مصرف AI Credit و هشدارهای هوشمند."
      requireAuth={false}
    >
      <div className="parent-portal-content" dir={lang === "en" ? "ltr" : "rtl"}>
        {user && isGuardianAllowed ? (
          <div className="parent-portal-actions">
            <Link href="/app/parent/school" className={buttonClass("outline")}>
              <HeartHandshake size={15} /> مدرسه والدین و مشاور
            </Link>
          </div>
        ) : null}
      {!authReady ? (
        <div className={cardClass("account")}>در حال بررسی نشست…</div>
      ) : !user ? (
        <div className={cardClass("account")} style={{ textAlign: "center", padding: 32 }}>
          <ShieldCheck size={32} style={{ margin: "0 auto 12px" }} />
          <h2>ورود به پنل والدین</h2>
          <p style={{ opacity: 0.78, marginBottom: 16 }}>
            برای مشاهدهٔ وضعیت پیشرفت فرزند و مدیریت سقف مصرف، با حساب والد خود وارد شوید.
          </p>
          <button type="button" className={buttonClass("primary")} onClick={() => openLoginModal()}>
            <LogIn size={15} /> ورود به پنل والدین
          </button>
        </div>
      ) : !isGuardianAllowed ? (
        <div className={cardClass("account")} role="alert" style={{ display: "grid", gap: 12 }}>
          <h2>دسترسی ویژهٔ حساب والد / ولی</h2>
          <p style={{ margin: 0 }}>
            این بخش تنها برای حساب‌های با نقش <strong>والد / ولی</strong> در دسترس است. برای
            تأیید درخواست اتصال والدین خود می‌توانید به مرکز اعلان‌ها مراجعه کنید.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <Link href="/app" className={buttonClass("primary")}>
              <ArrowRight size={15} /> بازگشت به فضای مطالعه
            </Link>
            <Link href="/app/notifications" className={buttonClass("outline")}>
              <Bell size={15} /> مرکز اعلان‌ها
            </Link>
          </div>
        </div>
      ) : loading && !data ? (
        <div className={cardClass("account")}>در حال بارگذاری پنل والدین…</div>
      ) : error ? (
        <div className={cardClass("account")} role="alert">
          {error}
        </div>
      ) : data ? (
        <div className="parent-portal-data" dir={lang === "en" ? "ltr" : "rtl"}>
          <section
            className={cardClass("account")}
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 12,
            }}
          >
            <div>
              <div style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, opacity: 0.75 }}>
                <UserCheck size={14} /> حساب والد تأییدشده
              </div>
              <h2 style={{ margin: "4px 0 0", fontSize: 19 }}>{data.user.full_name}</h2>
              <p style={{ margin: "6px 0 0", fontSize: 13, opacity: 0.82, lineHeight: 1.7 }}>
                {data.linking.message_fa}
              </p>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <Link href="/app/notifications" className={buttonClass("outline")}>
                <Bell size={14} /> اعلان‌ها
              </Link>
              <Link href="/app/account/profile" className={buttonClass("outline")}>
                ویرایش پروفایل و رمز عبور
              </Link>
            </div>
          </section>

          {banner ? (
            <div
              role="status"
              style={{
                padding: "10px 14px",
                borderRadius: 10,
                background: "color-mix(in srgb, var(--color-info) 10%, transparent)",
                border: "1px solid color-mix(in srgb, var(--teal) 28%, var(--line))",
                fontSize: 13,
              }}
            >
              {banner}
            </div>
          ) : null}

          {data.linking.enabled ? (
            <>
              <section className={cardClass("account")} style={{ display: "grid", gap: 10 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Link2 size={17} />
                  <h3 style={{ margin: 0, fontSize: 15.5 }}>اتصال دوطرفه به حساب دانش‌آموز</h3>
                </div>
                <form
                  onSubmit={(e) => void handleRequestLink(e)}
                  style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 8 }}
                >
                  <input
                    type="tel"
                    dir="ltr"
                    required
                    value={studentPhone}
                    onChange={(e) => setStudentPhone(e.target.value)}
                    placeholder="09123456789"
                    aria-label="شماره موبایل دانش‌آموز"
                    style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                  />
                  <select
                    aria-label="نسبت با دانش‌آموز"
                    value={relLabel}
                    onChange={(e) => setRelLabel(e.target.value)}
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                  >
                    <option value="مادر">مادر</option>
                    <option value="پدر">پدر</option>
                    <option value="ولی قانونی">ولی قانونی</option>
                  </select>
                  <button type="submit" className={buttonClass("primary")}>
                    ارسال کد تأیید ۶ رقمی
                  </button>
                </form>

                {data.pending_links && data.pending_links.length > 0 ? (
                  <div style={{ display: "grid", gap: 6, marginTop: 4 }}>
                    {data.pending_links.map((p) => (
                      <div
                        key={p.link_id}
                        style={{
                          padding: "8px 12px",
                          borderRadius: 8,
                          background: "color-mix(in srgb, var(--warning) 10%, transparent)",
                          display: "flex",
                          flexWrap: "wrap",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 8,
                          fontSize: 12.5,
                        }}
                      >
                        <span>
                          در انتظار تأیید دانش‌آموز (<span dir="ltr">{p.masked_phone}</span>) — نسبت:{" "}
                          {p.relationship_label}
                        </span>
                        <button
                          type="button"
                          className={buttonClass("outline")}
                          onClick={() => void handleRevoke(p.link_id)}
                        >
                          لغو درخواست
                        </button>
                      </div>
                    ))}
                  </div>
                ) : null}
              </section>

              {data.linked_students.length > 0 ? (
                <>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {data.linked_students.map((child) => (
                      <button
                        key={child.link_id}
                        type="button"
                        className={
                          child.student_id === selectedChildId ? "primary-button" : "outline-button"
                        }
                        onClick={() => child.student_id && setSelectedChildId(child.student_id)}
                      >
                        {child.student_name ?? "دانش‌آموز"}
                        {child.grade_level ? ` (پایه ${child.grade_level})` : ""}
                      </button>
                    ))}
                  </div>

                  {report ? (
                    <div style={{ display: "grid", gap: 14 }}>
                      {report.alerts.length > 0 ? (
                        <section
                          className={cardClass("account")}
                          style={{
                            borderInlineStart: "4px solid var(--warning)",
                            display: "grid",
                            gap: 8,
                          }}
                        >
                          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                            <AlertTriangle size={17} color="var(--amber)" />
                            <h3 style={{ margin: 0, fontSize: 15 }}>هشدارهای هوشمند ({report.alerts.length})</h3>
                          </div>
                          {report.alerts.map((al, i) => (
                            <div key={`${al.code}-${i}`} style={{ fontSize: 13 }}>
                              <strong>{al.title}:</strong> {al.detail}
                            </div>
                          ))}
                        </section>
                      ) : null}

                      <section
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))",
                          gap: 10,
                        }}
                      >
                        <div className={cardClass("account")}>
                          <div style={{ fontSize: 12, opacity: 0.7 }}>آزمون‌های ۷ روز اخیر</div>
                          <strong style={{ fontSize: 22 }}>{report.kpis.exams_completed}</strong>
                        </div>
                        <div className={cardClass("account")}>
                          <div style={{ fontSize: 12, opacity: 0.7 }}>میانگین نمره (از ۲۰)</div>
                          <strong style={{ fontSize: 22 }}>
                            {report.kpis.avg_exam_score_out_of_20 ?? "—"}
                          </strong>
                        </div>
                        <div className={cardClass("account")}>
                          <div style={{ fontSize: 12, opacity: 0.7 }}>مرور فلش‌کارت (FSRS)</div>
                          <strong style={{ fontSize: 22 }}>{report.kpis.flashcards_reviewed}</strong>
                        </div>
                        <div className={cardClass("account")}>
                          <div style={{ fontSize: 12, opacity: 0.7 }}>انجام برنامهٔ هفتگی</div>
                          <strong style={{ fontSize: 22 }}>{report.kpis.planner_completion_pct}٪</strong>
                        </div>
                        <div className={cardClass("account")}>
                          <div style={{ fontSize: 12, opacity: 0.7 }}>اشتباهات باز</div>
                          <strong style={{ fontSize: 22 }}>{report.kpis.unresolved_mistakes}</strong>
                        </div>
                      </section>

                      <section className={cardClass("account")} style={{ display: "grid", gap: 10 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <TrendingUp size={17} />
                          <h3 style={{ margin: 0, fontSize: 15 }}>نقاط ضعف و قوت (BKT)</h3>
                        </div>
                        {report.weak_areas.length === 0 ? (
                          <p style={{ margin: 0, fontSize: 13, opacity: 0.7 }}>
                            هنوز شواهد BKT کافی ثبت نشده است.
                          </p>
                        ) : (
                          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                            {report.weak_areas.map((w, idx) => (
                              <span
                                key={`${w.skill_key}-${idx}`}
                                style={{
                                  padding: "4px 10px",
                                  borderRadius: 999,
                                  fontSize: 12,
                                  background:
                                    w.p_know < 0.5 ? "color-mix(in srgb, var(--color-danger) 12%, transparent)" : "color-mix(in srgb, var(--color-warning) 14%, transparent)",
                                }}
                              >
                                {w.book_title} · {w.skill_key}: {Math.round(w.p_know * 100)}٪
                              </span>
                            ))}
                          </div>
                        )}
                      </section>

                      <section className={cardClass("account")} style={{ display: "grid", gap: 12 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <Coins size={17} />
                          <h3 style={{ margin: 0, fontSize: 15 }}>محدودیت مصرف AI Credit و هشدارها</h3>
                        </div>
                        <div style={{ fontSize: 13, opacity: 0.85 }}>
                          موجودی فعلی: <strong>{report.credits.balance_credits}</strong> کردیت · مصرف
                          امروز: <strong>{report.credits.daily_spent_credits}</strong> · مصرف این ماه:{" "}
                          <strong>{report.credits.monthly_spent_credits}</strong>
                        </div>
                        <form
                          onSubmit={(e) => void handleSaveLimits(e)}
                          style={{
                            display: "grid",
                            gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))",
                            gap: 10,
                          }}
                        >
                          <label style={{ display: "grid", gap: 4, fontSize: 12.5 }}>
                            سقف روزانه (خالی = نامحدود)
                            <input
                              type="number"
                              min={0}
                              value={dailyCap}
                              onChange={(e) => setDailyCap(e.target.value)}
                              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                            />
                          </label>
                          <label style={{ display: "grid", gap: 4, fontSize: 12.5 }}>
                            سقف ماهانه (خالی = نامحدود)
                            <input
                              type="number"
                              min={0}
                              value={monthlyCap}
                              onChange={(e) => setMonthlyCap(e.target.value)}
                              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                            />
                          </label>
                          <label style={{ display: "grid", gap: 4, fontSize: 12.5 }}>
                            هشدار نمره زیر (از ۲۰)
                            <input
                              type="number"
                              step="0.5"
                              min={0}
                              max={20}
                              value={lowScoreAlert}
                              onChange={(e) => setLowScoreAlert(e.target.value)}
                              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                            />
                          </label>
                          <label style={{ display: "grid", gap: 4, fontSize: 12.5 }}>
                            هشدار مصرف (٪ از سقف)
                            <input
                              type="number"
                              min={10}
                              max={100}
                              value={creditPctAlert}
                              onChange={(e) => setCreditPctAlert(e.target.value)}
                              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid var(--line-strong)", background: "var(--elevated)", color: "var(--ink)", minHeight: "var(--control-h)" }}
                            />
                          </label>
                          <div style={{ display: "flex", alignItems: "flex-end", gap: 8 }}>
                            <button type="submit" className={buttonClass("primary")}>
                              ذخیرهٔ سقف‌ها
                            </button>
                          </div>
                        </form>
                        <div>
                          {data.linked_students
                            .filter((c) => c.student_id === selectedChildId)
                            .map((c) => (
                              <button
                                key={c.link_id}
                                type="button"
                                className={buttonClass("outline")}
                                onClick={() => void handleRevoke(c.link_id)}
                                style={{ fontSize: 12 }}
                              >
                                <Unlink size={13} /> قطع اتصال این دانش‌آموز
                              </button>
                            ))}
                        </div>
                      </section>
                    </div>
                  ) : null}
                </>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
      </div>
    </AccountShell>
  );
}
