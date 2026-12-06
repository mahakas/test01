"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  BookOpenCheck,
  Calculator,
  Check,
  Coins,
  GraduationCap,
  HardDrive,
  Layers,
  LoaderCircle,
  LogIn,
  Mic,
  NotebookPen,
  Route,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import { formatBytes, formatNumber } from "@/lib/i18n";
import type { PublicPlansPayload } from "@/lib/types";

const STAFF_ROLES = new Set(["super_admin", "admin", "moderator", "teacher"]);

export default function PublicLandingPage() {
  const router = useRouter();
  const { user, authReady, preferences, openLoginModal } = useAppContext();
  const lang = preferences.general.language === "en" ? "en" : "fa";
  const en = lang === "en";
  const ArrowIcon = en ? ArrowRight : ArrowLeft;

  const [plansPayload, setPlansPayload] = useState<PublicPlansPayload | null>(null);
  const [plansLoading, setPlansLoading] = useState(true);
  const [plansError, setPlansError] = useState("");

  // Backward-compatible payment callback forwarding if a gateway returns to `/`
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.has("Authority") || params.has("payment_tx")) {
      router.replace(`/app/account/upgrade${window.location.search}`);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    fetch("/api/v1/plans", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error("plans_fetch_failed");
        return (await res.json()) as PublicPlansPayload;
      })
      .then((data) => {
        if (!active) return;
        setPlansPayload(data);
        setPlansError("");
      })
      .catch(() => {
        if (!active) return;
        setPlansError(
          en
            ? "Could not load live plans right now. You can view them inside your account."
            : "دریافت زندهٔ پلن‌ها ممکن نشد. می‌توانید پس از ورود از بخش ارتقای پلن آن‌ها را ببینید."
        );
      })
      .finally(() => {
        if (active) setPlansLoading(false);
      });
    return () => {
      active = false;
    };
  }, [en]);

  const primaryWorkspaceHref = user?.role === "guardian" ? "/app/parent" : "/app";
  const primaryWorkspaceLabel =
    user?.role === "guardian"
      ? en
        ? "Open Parent Portal"
        : "ورود به پنل ولی"
      : user
      ? en
        ? "Continue to Workspace"
        : "ادامه در فضای مطالعه"
      : en
      ? "Enter Study Workspace"
      : "شروع مطالعه در درسیار";

  const isStaff = Boolean(user?.role && STAFF_ROLES.has(user.role));

  const features = [
    {
      href: "/app",
      icon: BookOpen,
      title: en ? "Textbook-Grounded AI Tutor" : "معلم هوشمند مبتنی بر کتاب درسی",
      desc: en
        ? "Answers strictly grounded in official Iranian K-12 textbooks with chapter and printed page citations."
        : "پاسخ‌دهی مستند به متن کتاب‌های درسی رسمی ایران با ارجاع دقیق به فصل و شماره صفحهٔ چاپی.",
    },
    {
      href: "/app/living-book",
      icon: BookOpenCheck,
      title: en ? "Living Book" : "کتاب زنده فصل",
      desc: en
        ? "Interactive chapter reading with inline explanations, examples, and comprehension checks."
        : "مطالعهٔ تعاملی فصل‌ها همراه با توضیح مفاهیم، مثال‌های گام‌به‌گام و آزمونک درک مطلب.",
    },
    {
      href: "/app/podcast",
      icon: Mic,
      title: en ? "Educational Podcasts" : "پادکست آموزشی هوشمند",
      desc: en
        ? "Audio overviews of textbook chapters with synchronized transcript, citations, and follow-up prompts."
        : "خلاصهٔ صوتی دو‌نفره یا آموزشی از فصل‌های کتاب همراه با متن همگام و ارجاعات درسی.",
    },
    {
      href: "/app/deep-solve",
      icon: Calculator,
      title: en ? "Deep Step-by-Step Solve" : "حل عمیق و گام‌به‌گام",
      desc: en
        ? "Structured walkthroughs for math and science exercises with clean LaTeX formulas."
        : "تحلیل و حل مرحله‌به‌مرحلهٔ تمرین‌های ریاضی، فیزیک و شیمی با نمایش دقیق فرمول‌های ریاضی.",
    },
    {
      href: "/app/flashcards",
      icon: Layers,
      title: en ? "Smart Flashcards (SM-2)" : "فلش‌کارت هوشمند مرور فاصله‌دار",
      desc: en
        ? "Auto-generated and manual study decks scheduled with spaced repetition."
        : "ساخت خودکار یا دستی دسته‌های فلش‌کارت با زمان‌بندی علمی مرور فاصله‌دار (SM-2).",
    },
    {
      href: "/app/notebook",
      icon: NotebookPen,
      title: en ? "Block Learning Notebook" : "دفترچهٔ یادداشت هوشمند",
      desc: en
        ? "Save tutor explanations, diagrams, and personal summaries linked back to textbook pages."
        : "ذخیرهٔ پاسخ‌های مهم معلم، خلاصه‌ها و نکته‌ها با اتصال مستقیم به صفحات کتاب درسی.",
    },
    {
      href: "/app/mistakes",
      icon: XCircle,
      title: en ? "Mistake Bank" : "بانک اشتباهات",
      desc: en
        ? "Tracks exam and quiz errors by chapter and error tag for targeted re-practice."
        : "ثبت و دسته‌بندی اشتباهات آزمون‌ها بر اساس فصل و نوع خطا برای تمرین هدفمند.",
    },
    {
      href: "/app/mastery",
      icon: Route,
      title: en ? "Mastery Path & Analytics" : "مسیر تسلط و تحلیل پیشرفت",
      desc: en
        ? "Visualizes chapter-level readiness based on exams, flashcards, and tutor evidence."
        : "نمایش میزان تسلط هر فصل بر پایهٔ شواهد واقعی آزمون، مرور فلش‌کارت و تمرین‌ها.",
    },
  ];

  const activePlans = (plansPayload?.plans ?? []).filter((p) => p.is_active !== false);

  return (
    <div
      dir={en ? "ltr" : "rtl"}
      className="min-h-screen"
      style={{
        background: "var(--bg, #f8fafc)",
        color: "var(--text, #0f172a)",
      }}
    >
      {/* Top public navigation */}
      <header
        className="sticky top-0 z-30 border-b backdrop-blur-md"
        style={{
          borderColor: "var(--border, #e2e8f0)",
          background: "color-mix(in srgb, var(--surface, #ffffff) 88%, transparent)",
        }}
      >
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5 font-bold no-underline" style={{ color: "inherit" }}>
            <span
              className="flex h-9 w-9 items-center justify-center rounded-xl text-white"
              style={{ background: "var(--accent, #2563eb)" }}
            >
              <GraduationCap size={20} />
            </span>
            <span className="text-lg tracking-tight">{en ? "Darsyar" : "درسیار"}</span>
          </Link>

          <nav className="hidden items-center gap-6 text-sm md:flex" aria-label={en ? "Main navigation" : "ناوبری اصلی"}>
            <a href="#features" className="opacity-80 transition hover:opacity-100" style={{ color: "inherit" }}>
              {en ? "Features" : "امکانات"}
            </a>
            <a href="#plans" className="opacity-80 transition hover:opacity-100" style={{ color: "inherit" }}>
              {en ? "Plans" : "تعرفه‌ها"}
            </a>
            <Link href="/app/account/help" className="opacity-80 transition hover:opacity-100" style={{ color: "inherit" }}>
              {en ? "Help" : "راهنما"}
            </Link>
            {isStaff && (
              <Link href="/admin" className="opacity-80 transition hover:opacity-100" style={{ color: "inherit" }}>
                {en ? "Admin Panel" : "پنل مدیریت"}
              </Link>
            )}
          </nav>

          <div className="flex items-center gap-2">
            {authReady && !user && (
              <button
                type="button"
                onClick={() => openLoginModal()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border px-3.5 py-2 text-sm font-medium transition hover:opacity-90"
                style={{
                  borderColor: "var(--border, #cbd5e1)",
                  background: "var(--surface, #ffffff)",
                  color: "inherit",
                }}
              >
                <LogIn size={16} />
                <span>{en ? "Sign in / Register" : "ورود / ثبت‌نام"}</span>
              </button>
            )}
            <Link
              href={primaryWorkspaceHref}
              className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold text-white no-underline transition hover:opacity-95"
              style={{ background: "var(--accent, #2563eb)" }}
            >
              <span>{user ? (en ? "Workspace" : "پنل من") : en ? "Start" : "ورود به پنل"}</span>
              <ArrowIcon size={16} />
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="mx-auto max-w-6xl px-4 pb-16 pt-14 sm:px-6 sm:pt-20">
          <div className="mx-auto max-w-3xl text-center">
            <div
              className="mb-5 inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium"
              style={{
                borderColor: "var(--border, #cbd5e1)",
                background: "var(--surface, #ffffff)",
              }}
            >
              <Sparkles size={14} style={{ color: "var(--accent, #2563eb)" }} />
              <span>
                {en
                  ? "Grounded in Official Iranian K-12 Textbooks"
                  : "مستند به کتاب‌های درسی رسمی نظام آموزشی ایران (پایه ۱ تا ۱۲)"}
              </span>
            </div>

            <h1 className="text-3xl font-extrabold leading-tight tracking-tight sm:text-5xl">
              {en
                ? "Your Private AI Tutor for Every Textbook Page"
                : "معلم خصوصی هوشمند، دقیقاً مطابق متن کتاب درسی تو"}
            </h1>

            <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed opacity-80 sm:text-lg">
              {en
                ? "Ask questions by text, image, or voice and get step-by-step explanations with exact chapter and page citations — plus Living Book, Podcasts, Flashcards, Timed Exams, and Mastery tracking."
                : "پرسش‌های درسی را با متن، عکس یا صدا بپرس و پاسخ‌های گام‌به‌گام با ارجاع دقیق به فصل و شماره صفحه بگیر؛ همراه با کتاب زنده، پادکست آموزشی، فلش‌کارت هوشمند، آزمون زمان‌دار و مسیر تسلط."}
            </p>

            <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
              <Link
                href={primaryWorkspaceHref}
                className="inline-flex items-center gap-2 rounded-2xl px-6 py-3.5 text-base font-bold text-white no-underline shadow-sm transition hover:opacity-95"
                style={{ background: "var(--accent, #2563eb)" }}
              >
                <span>{primaryWorkspaceLabel}</span>
                <ArrowIcon size={18} />
              </Link>

              {!user && (
                <button
                  type="button"
                  onClick={() => openLoginModal()}
                  className="inline-flex cursor-pointer items-center gap-2 rounded-2xl border px-6 py-3.5 text-base font-semibold transition hover:opacity-90"
                  style={{
                    borderColor: "var(--border, #cbd5e1)",
                    background: "var(--surface, #ffffff)",
                    color: "inherit",
                  }}
                >
                  <LogIn size={18} />
                  <span>{en ? "Create Free Account" : "ورود یا ساخت حساب"}</span>
                </button>
              )}

              <a
                href="#plans"
                className="inline-flex items-center gap-2 rounded-2xl border px-5 py-3.5 text-sm font-medium no-underline transition hover:opacity-90"
                style={{
                  borderColor: "var(--border, #cbd5e1)",
                  color: "inherit",
                }}
              >
                {en ? "View Live Plans" : "مشاهدهٔ تعرفه‌ها"}
              </a>
            </div>

            {plansPayload && plansPayload.starter_tokens > 0 && (
              <p className="mt-5 inline-flex items-center gap-1.5 text-xs opacity-75">
                <ShieldCheck size={14} style={{ color: "var(--accent, #2563eb)" }} />
                <span>
                  {en
                    ? `Starter gift on sign-up: ${formatNumber(plansPayload.starter_tokens, lang)} tokens for ${formatNumber(plansPayload.starter_duration_days, lang)} days.`
                    : `هدیهٔ شروع پس از ثبت‌نام: ${formatNumber(plansPayload.starter_tokens, lang)} توکن به مدت ${formatNumber(plansPayload.starter_duration_days, lang)} روز.`}
                </span>
              </p>
            )}
          </div>
        </section>

        {/* Real Implemented Features */}
        <section
          id="features"
          className="border-t py-14"
          style={{ borderColor: "var(--border, #e2e8f0)" }}
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mb-10 max-w-2xl">
              <h2 className="text-2xl font-bold sm:text-3xl">
                {en ? "All Your Study Tools in One Workspace" : "همهٔ ابزارهای واقعی مطالعه در یک پنل یکپارچه"}
              </h2>
              <p className="mt-2 text-sm opacity-75 sm:text-base">
                {en
                  ? "Every card below links directly to an active workspace inside /app."
                  : "هر کارت مستقیماً به بخش فعال متناظر در پنل کاربری درسیار (/app) متصل است."}
              </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {features.map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href + item.title}
                    href={item.href}
                    className="group flex flex-col rounded-2xl border p-5 no-underline transition hover:-translate-y-0.5 hover:shadow-md"
                    style={{
                      borderColor: "var(--border, #e2e8f0)",
                      background: "var(--surface, #ffffff)",
                      color: "inherit",
                    }}
                  >
                    <span
                      className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl"
                      style={{
                        background: "color-mix(in srgb, var(--accent, #2563eb) 12%, transparent)",
                        color: "var(--accent, #2563eb)",
                      }}
                    >
                      <Icon size={20} />
                    </span>
                    <h3 className="text-base font-bold">{item.title}</h3>
                    <p className="mt-2 flex-1 text-xs leading-relaxed opacity-75">{item.desc}</p>
                  </Link>
                );
              })}
            </div>
          </div>
        </section>

        {/* Live Plans from GET /api/v1/plans */}
        <section
          id="plans"
          className="border-t py-14"
          style={{ borderColor: "var(--border, #e2e8f0)" }}
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mb-10 flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-2xl font-bold sm:text-3xl">
                  {en ? "Subscription Plans" : "پلن‌های اشتراک درسیار"}
                </h2>
                <p className="mt-2 text-sm opacity-75">
                  {en
                    ? "Loaded directly from live platform billing settings."
                    : "تعرفه‌ها و سهمیه‌ها به‌صورت زنده از سامانهٔ فروش درسیار بارگذاری می‌شوند."}
                </p>
              </div>
              <Link
                href="/app/account/upgrade"
                className="inline-flex items-center gap-1.5 text-sm font-semibold no-underline"
                style={{ color: "var(--accent, #2563eb)" }}
              >
                <span>{en ? "Compare & Upgrade" : "مقایسه و ارتقای پلن"}</span>
                <ArrowIcon size={15} />
              </Link>
            </div>

            {plansLoading ? (
              <div
                className="flex items-center justify-center gap-2 rounded-2xl border p-10 text-sm opacity-75"
                style={{ borderColor: "var(--border, #e2e8f0)", background: "var(--surface, #ffffff)" }}
              >
                <LoaderCircle size={18} className="animate-spin" />
                <span>{en ? "Loading active plans…" : "در حال بارگذاری پلن‌های فعال…"}</span>
              </div>
            ) : plansError ? (
              <div
                className="rounded-2xl border p-6 text-sm"
                style={{ borderColor: "var(--border, #e2e8f0)", background: "var(--surface, #ffffff)" }}
              >
                <p className="opacity-80">{plansError}</p>
                <Link
                  href="/app/account/upgrade"
                  className="mt-3 inline-flex items-center gap-1.5 font-semibold no-underline"
                  style={{ color: "var(--accent, #2563eb)" }}
                >
                  <span>{en ? "Go to Upgrade Page" : "رفتن به صفحهٔ ارتقای پلن"}</span>
                  <ArrowIcon size={15} />
                </Link>
              </div>
            ) : activePlans.length === 0 ? (
              <div
                className="rounded-2xl border p-6 text-sm opacity-75"
                style={{ borderColor: "var(--border, #e2e8f0)", background: "var(--surface, #ffffff)" }}
              >
                {en ? "No paid plans are currently active." : "در حال حاضر پلن فعالی ثبت نشده است."}
              </div>
            ) : (
              <div className="grid gap-5 md:grid-cols-3">
                {activePlans.map((plan) => (
                  <article
                    key={plan.code}
                    className="flex flex-col rounded-2xl border p-6"
                    style={{
                      borderColor: "var(--border, #e2e8f0)",
                      background: "var(--surface, #ffffff)",
                    }}
                  >
                    <h3 className="text-lg font-bold">{plan.name}</h3>
                    {plan.description && (
                      <p className="mt-1.5 text-xs leading-relaxed opacity-75">{plan.description}</p>
                    )}

                    <div className="mt-5 flex items-baseline gap-1.5">
                      <span className="text-3xl font-extrabold">
                        {formatNumber(plan.price_toman, lang)}
                      </span>
                      <span className="text-xs opacity-70">
                        {en
                          ? `Toman / ${formatNumber(plan.duration_days, lang)} days`
                          : `تومان / ${formatNumber(plan.duration_days, lang)} روز`}
                      </span>
                    </div>

                    <ul className="mt-5 flex-1 space-y-2.5 text-sm">
                      <li className="flex items-center gap-2">
                        <Coins size={15} style={{ color: "var(--accent, #2563eb)" }} />
                        <span>
                          {formatNumber(plan.token_quota, lang)}{" "}
                          {en ? "AI tokens" : "توکن هوش مصنوعی"}
                        </span>
                      </li>
                      <li className="flex items-center gap-2">
                        <HardDrive size={15} style={{ color: "var(--accent, #2563eb)" }} />
                        <span>
                          {formatBytes(plan.storage_quota_bytes, lang)}{" "}
                          {en ? "storage" : "فضای ذخیره‌سازی"}
                        </span>
                      </li>
                      <li className="flex items-center gap-2">
                        <Check size={15} style={{ color: "var(--accent, #2563eb)" }} />
                        <span>
                          {en
                            ? `Effective ${formatNumber(plan.effective_toman_per_1k, lang)} Toman per 1k tokens`
                            : `معادل ${formatNumber(plan.effective_toman_per_1k, lang)} تومان به ازای هر ۱۰۰۰ توکن`}
                        </span>
                      </li>
                    </ul>

                    <Link
                      href={`/app/account/upgrade?plan=${encodeURIComponent(plan.code)}`}
                      className="mt-6 inline-flex items-center justify-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-semibold no-underline transition hover:opacity-90"
                      style={{
                        borderColor: "var(--accent, #2563eb)",
                        color: "var(--accent, #2563eb)",
                      }}
                    >
                      <span>{en ? "Select Plan" : "انتخاب این پلن"}</span>
                      <ArrowIcon size={15} />
                    </Link>
                  </article>
                ))}
              </div>
            )}
          </div>
        </section>
      </main>

      <footer
        className="border-t py-8 text-xs opacity-75"
        style={{ borderColor: "var(--border, #e2e8f0)" }}
      >
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 sm:px-6">
          <span>
            {en
              ? "Darsyar — Persian AI Private Tutor"
              : "درسیار — معلم خصوصی هوش مصنوعی نظام آموزشی ایران"}
          </span>
          <div className="flex items-center gap-4">
            <Link href="/app" style={{ color: "inherit" }}>
              {en ? "Student Panel" : "پنل دانش‌آموز"}
            </Link>
            <Link href="/app/parent" style={{ color: "inherit" }}>
              {en ? "Parent Portal" : "پنل ولی"}
            </Link>
            <Link href="/app/account/help" style={{ color: "inherit" }}>
              {en ? "Help" : "راهنما"}
            </Link>
            {isStaff && (
              <Link href="/admin" style={{ color: "inherit" }}>
                {en ? "Admin" : "مدیریت"}
              </Link>
            )}
          </div>
        </div>
      </footer>
    </div>
  );
}
