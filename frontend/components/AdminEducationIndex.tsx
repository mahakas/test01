"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BookOpen, ChevronLeft, RefreshCw, ShieldCheck } from "lucide-react";
import AdminGate from "@/components/AdminGate";
import { ADMIN_CATALOG_MODULES } from "@/lib/adminCatalog";
import { buttonClass, cardClass } from "@/components/ui";

type VerificationQuickStats = {
  textbooks_total: number;
  missing_national_code: number;
  missing_source_url: number;
  needs_verification_textbooks: number;
  needs_verification_programs: number;
  program_availability_total: number;
  needs_verification_textbooks_pct: number;
  needs_verification_programs_pct: number;
  import_runs: number;
};

type BodyProps = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

function AdminEducationIndexBody({ authHeaders, onUnauthorized }: BodyProps) {
  const [counts, setCounts] = useState<Record<string, number> | null>(null);
  const [verification, setVerification] = useState<VerificationQuickStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchCounts = useCallback(async () => {
    const res = await fetch("/api/v1/admin/catalog/overview", {
      cache: "no-store",
      credentials: "same-origin",
      headers: authHeaders,
    });
    if (res.status === 401 || res.status === 403) {
      onUnauthorized();
      return null;
    }
    if (!res.ok) {
      throw new Error("overview load failed");
    }
    const payload = (await res.json()) as {
      counts?: Record<string, number>;
      verification?: VerificationQuickStats;
    };
    return {
      counts: payload.counts ?? {},
      verification: payload.verification ?? null,
    };
  }, [authHeaders, onUnauthorized]);

  const loadCounts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const next = await fetchCounts();
      if (next !== null) {
        setCounts(next.counts);
        setVerification(next.verification);
      }
    } catch {
      setError("دریافت شمارندهٔ ماژول‌های کاتالوگ ناموفق بود؛ همچنان می‌توانید وارد هر بخش شوید.");
    } finally {
      setLoading(false);
    }
  }, [fetchCounts]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = await fetchCounts();
        if (!cancelled && next !== null) {
          setCounts(next.counts);
          setVerification(next.verification);
          setError("");
        }
      } catch {
        if (!cancelled) {
          setError("دریافت شمارندهٔ ماژول‌های کاتالوگ ناموفق بود؛ همچنان می‌توانید وارد هر بخش شوید.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [fetchCounts]);

  return (
    <main className="admin-main admin-education-page" dir="rtl">
      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>
              <BookOpen size={18} /> مدیریت نظام آموزشی و کاتالوگ درسی
            </h2>
            <p className="admin-muted">
              هر ماژول صفحه و لینک مستقل دارد؛ تغییرات بلافاصله در دیتابیس و انتخاب‌گر دانش‌آموز اعمال می‌شود.
            </p>
          </div>
          <button
            type="button"
            className={buttonClass("outline")}
            disabled={loading}
            onClick={() => void loadCounts()}
          >
            <RefreshCw size={14} className={loading ? "spin" : ""} /> بروزرسانی آمار
          </button>
        </div>
        {error && (
          <p className="inline-error" role="status">
            {error}
          </p>
        )}
        <Link
          href="/admin/education/verification"
          className="admin-education-card"
          style={{
            marginBottom: "14px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "12px",
            flexWrap: "wrap",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: "8px", fontWeight: 600 }}>
            <ShieldCheck size={17} /> راستی‌آزمایی رسمی و پایپ‌لاین ورود کاتالوگ ۱۴۰۵–۱۴۰۶ (chap.sch.ir)
          </span>
          {verification ? (
            <small className="admin-muted">
              کتاب‌های بدون کد رسمی: {verification.missing_national_code} از {verification.textbooks_total} ·
              رشته‌های در انتظار بررسی: {verification.needs_verification_programs} از{" "}
              {verification.program_availability_total} · اجراهای ورود: {verification.import_runs}
            </small>
          ) : (
            <small className="admin-muted">ممیزی کد رسمی، لینک مصوبات، ورود JSON/CSV و گزارش اجراها</small>
          )}
          <ChevronLeft size={16} />
        </Link>
        <div className="admin-education-grid">
          {ADMIN_CATALOG_MODULES.map((module) => (
            <Link key={module.href} href={module.href} className="admin-education-card">
              <span>{module.title}</span>
              {loading && counts === null ? (
                <small className="admin-muted">در حال دریافت…</small>
              ) : (
                counts && counts[module.kind] !== undefined && <small>{counts[module.kind]} رکورد</small>
              )}
              <ChevronLeft size={16} />
            </Link>
          ))}
        </div>
      </section>
    </main>
  );
}

/** /admin/education — index of every education-catalog management module. */
export default function AdminEducationIndex() {
  return (
    <AdminGate
      title="مدیریت نظام آموزشی و کاتالوگ درسی"
      description="مدیریت کامل دوره‌ها، پایه‌ها، شاخه‌ها، زمینه‌ها، رشته‌ها، درس‌ها، کتاب‌ها، نسخه‌ها و سال‌های تحصیلی — با حفظ تاریخچه و ثبت ممیزی."
    >
      {({ authHeaders, onUnauthorized }) => (
        <AdminEducationIndexBody authHeaders={authHeaders} onUnauthorized={onUnauthorized} />
      )}
    </AdminGate>
  );
}
