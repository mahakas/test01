"use client";

import AdminSideNav, { parseAdminTabParam, type AdminNavKey } from "@/components/AdminSideNav";
import { api, ApiError } from "@/lib/apiClient";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";
import AdminUsersPanel from "@/components/AdminUsersPanel";
import AdminBooksWorkspace from "@/components/admin/AdminBooksWorkspace";
import AdminLoginScreen from "@/components/admin/AdminLoginScreen";
import AdminPlansTab from "@/components/admin/AdminPlansTab";
import AdminUsersUsageTab from "@/components/admin/AdminUsersUsageTab";
import {
  buildAuthHeaders,
  readStoredAdminToken,
  storeAdminToken,
} from "@/components/admin/adminTypes";
import type { PendingBookJump } from "@/components/admin/useAdminBooksState";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowRight,
  BookOpen,
  Cpu,
  Crown,
  LogOut,
  MessageSquareWarning,
  Monitor,
  Moon,
  Palette,
  ShieldCheck,
  Sun,
  Users,
  Zap,
} from "lucide-react";
import AdminAppearancePanel, { type AdminPreferencesPatch } from "@/components/AdminAppearancePanel";
import AdminIntegrationsPanel, { type AdminSystemSettingsPayload } from "@/components/AdminIntegrationsPanel";
import AdminObservabilityPanel from "@/components/AdminObservabilityPanel";
import AdminFeedbackPanel from "@/components/AdminFeedbackPanel";
import AdminOverviewPanel, { type AdminOverviewData } from "@/components/AdminOverviewPanel";
import AdminOverviewReports from "@/components/AdminOverviewReports";
import AdminProvidersPanel from "@/components/AdminProvidersPanel";
import AdminRolesQuotasPanel from "@/components/AdminRolesQuotasPanel";
import AdminKbPanel from "@/components/AdminKbPanel";
import AdminFlashcardsPanel from "@/components/AdminFlashcardsPanel";
import AdminPhase5Panel from "@/components/AdminPhase5Panel";
import AdminPhase6Panel from "@/components/AdminPhase6Panel";
import AdminPodcastsPanel from "@/components/AdminPodcastsPanel";
import AdminSkillsPanel from "@/components/AdminSkillsPanel";
import AdminCapabilitiesPanel from "@/components/AdminCapabilitiesPanel";
import AdminWidgetsPanel from "@/components/AdminWidgetsPanel";
import AdminAgentStudioPanel from "@/components/AdminAgentStudioPanel";
import AdminRagControlPanel from "@/components/AdminRagControlPanel";
import AdminCreditsPanel from "@/components/AdminCreditsPanel";
import AdminVerificationPanel from "@/components/AdminVerificationPanel";
import AdminExamsPanel from "@/components/AdminExamsPanel";
import AdminClassroomsPanel from "@/components/AdminClassroomsPanel";
import AdminSmsWalletPanel from "@/components/AdminSmsWalletPanel";
import AdminParentSchoolPanel from "@/components/AdminParentSchoolPanel";
import GlobalSearch, { type SearchItem } from "@/components/GlobalSearch";
import {
  applyPreferencesToDocument,
  DEFAULT_PREFERENCES,
  normalizePreferencesClient,
  readCachedAdminPreferences,
  resolveEffectiveColorMode,
  writeCachedAdminPreferences,
} from "@/lib/preferences";
import type { UserPreferences } from "@/lib/types";

function AdminPageBody() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const adminTab: AdminNavKey = parseAdminTabParam(searchParams.get("tab"));
  const tabMetadata = ADMIN_TAB_METADATA[adminTab];
  const setAdminTab = useCallback(
    (next: AdminNavKey) => {
      const target = next === "overview" ? "/admin" : `/admin?tab=${encodeURIComponent(next)}`;
      router.replace(target, { scroll: false });
    },
    [router]
  );

  const [authState, setAuthState] = useState<"checking" | "locked" | "authenticated">("checking");
  const [legacyLoginEnabled, setLegacyLoginEnabled] = useState(true);
  const tokenRef = useRef<string | null>(null);
  const [activeTokenState, setActiveTokenState] = useState<string | null>(null);
  const [systemMode, setSystemMode] = useState<"demo" | "production">("demo");
  const [overviewData, setOverviewData] = useState<AdminOverviewData | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewError, setOverviewError] = useState("");
  const [adminPreferences, setAdminPreferences] = useState<UserPreferences>(DEFAULT_PREFERENCES);
  const [systemIsDark, setSystemIsDark] = useState(false);
  const [appearanceSaving, setAppearanceSaving] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");
  const [plansRefreshSignal, setPlansRefreshSignal] = useState(0);
  const [usersRefreshSignal, setUsersRefreshSignal] = useState(0);
  const [pendingBookJump, setPendingBookJump] = useState<PendingBookJump>(null);
  const [jumpUserId, setJumpUserId] = useState<string | null>(null);

  const getActiveToken = useCallback((): string | null => {
    return tokenRef.current ?? readStoredAdminToken();
  }, []);

  const setActiveToken = useCallback((token: string | null) => {
    tokenRef.current = token;
    setActiveTokenState(token);
    storeAdminToken(token);
  }, []);

  const lockAdminPanel = useCallback(() => {
    setActiveToken(null);
    setAuthState("locked");
    setOverviewData(null);
    setPendingBookJump(null);
    setJumpUserId(null);
  }, [setActiveToken]);

  const fetchAdminPreferences = useCallback(
    async (tokenOverride?: string | null): Promise<UserPreferences | null> => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      try {
        const payload = await api.get<{ preferences?: UserPreferences }>("/api/v1/admin/preferences", {
          headers: buildAuthHeaders(token),
        });
        if (!payload.preferences) return null;
        const normalized = normalizePreferencesClient(payload.preferences);
        setAdminPreferences(normalized);
        writeCachedAdminPreferences(normalized);
        return normalized;
      } catch {
        return null;
      }
    },
    [getActiveToken]
  );

  const patchAdminPreferences = useCallback(
    async (patch: AdminPreferencesPatch) => {
      const optimistic = normalizePreferencesClient({
        general: { ...adminPreferences.general, ...(patch.general ?? {}) },
        appearance: {
          ...adminPreferences.appearance,
          ...(patch.appearance ?? {}),
          light: { ...adminPreferences.appearance.light, ...(patch.appearance?.light ?? {}) },
          dark: { ...adminPreferences.appearance.dark, ...(patch.appearance?.dark ?? {}) },
        },
        notifications: adminPreferences.notifications,
        privacy: adminPreferences.privacy,
      });
      setAdminPreferences(optimistic);
      writeCachedAdminPreferences(optimistic);

      const token = getActiveToken();
      if (!token && authState !== "authenticated") return;
      setAppearanceSaving(true);
      try {
        let payload: { preferences?: UserPreferences };
        try {
          payload = await api.put<{ preferences?: UserPreferences }>("/api/v1/admin/preferences", patch, {
            headers: buildAuthHeaders(token),
            fallbackMessage: "ذخیره تنظیمات ظاهری انجام نشد.",
          });
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) {
            lockAdminPanel();
            throw new Error("نشست مدیریت منقضی شده است؛ لطفاً دوباره وارد شوید.");
          }
          throw e;
        }
        if (!payload.preferences) {
          throw new Error("ذخیره تنظیمات ظاهری انجام نشد.");
        }
        const normalized = normalizePreferencesClient(payload.preferences);
        setAdminPreferences(normalized);
        writeCachedAdminPreferences(normalized);
      } finally {
        setAppearanceSaving(false);
      }
    },
    [adminPreferences, authState, getActiveToken, lockAdminPanel]
  );

  const resetAdminPreferences = useCallback(async () => {
    const token = getActiveToken();
    setAppearanceSaving(true);
    try {
      let payload: { preferences?: UserPreferences };
      try {
        payload = await api.post<{ preferences?: UserPreferences }>(
          "/api/v1/admin/preferences/reset",
          { section: "appearance" },
          { headers: buildAuthHeaders(token), fallbackMessage: "بازنشانی تنظیمات انجام نشد." },
        );
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          lockAdminPanel();
          throw new Error("نشست مدیریت منقضی شده است.");
        }
        throw e;
      }
      if (!payload.preferences) {
        throw new Error("بازنشانی تنظیمات انجام نشد.");
      }
      const normalized = normalizePreferencesClient(payload.preferences);
      setAdminPreferences(normalized);
      writeCachedAdminPreferences(normalized);
    } finally {
      setAppearanceSaving(false);
    }
  }, [getActiveToken, lockAdminPanel]);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handler = (event: MediaQueryListEvent) => setSystemIsDark(event.matches);
    const timer = window.setTimeout(() => {
      setSystemIsDark(mq.matches);
      const cached = readCachedAdminPreferences();
      if (cached) setAdminPreferences(cached);
    }, 0);
    mq.addEventListener?.("change", handler);
    return () => {
      window.clearTimeout(timer);
      mq.removeEventListener?.("change", handler);
    };
  }, []);

  useEffect(() => {
    applyPreferencesToDocument(adminPreferences, systemIsDark);
  }, [adminPreferences, systemIsDark]);



  const fetchOverviewData = useCallback(
    async (tokenOverride?: string | null) => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      setOverviewLoading(true);
      setOverviewError("");
      try {
        let payload: AdminOverviewData;
        try {
          payload = await api.get<AdminOverviewData>("/api/v1/admin/overview", {
            headers: buildAuthHeaders(token),
            fallbackMessage: "خطا در دریافت نمای کلی سیستم",
          });
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) {
            lockAdminPanel();
            return;
          }
          throw e;
        }
        setOverviewData(payload);
        if (payload.system?.mode) {
          setSystemMode(payload.system.mode);
        }
      } catch (cause) {
        setOverviewError(cause instanceof Error ? cause.message : "خطا در دریافت نمای کلی");
      } finally {
        setOverviewLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );



  useEffect(() => {
    let active = true;
    const storedToken = getActiveToken();
    const readSession = async (token: string | null) => {
      // NOTE (BUG-API-01): auth/session, auth/login and auth/logout intentionally stay on
    // raw fetch — a 401 here means bad credentials/expired login, not an API session to
    // auto-expire, so the apiClient session-expired event must not fire for them.
    const response = await fetch("/api/v1/admin/auth/session", {
        cache: "no-store",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
      });
      if (!response.ok) return null;
      return (await response.json()) as {
        authenticated?: boolean;
        auth_method?: "rbac" | "shared_password" | null;
        legacy_login_enabled?: boolean;
      };
    };
    readSession(null)
      .then(async (initialSession) => {
        let session = initialSession;
        if (!session?.authenticated && session?.legacy_login_enabled !== false && storedToken) {
          session = await readSession(storedToken);
        }
        if (!active) return;
        setLegacyLoginEnabled(session?.legacy_login_enabled !== false);
        if (!session?.authenticated) {
          setActiveToken(null);
          setAuthState("locked");
          return;
        }
        // Keep the login-issued token whenever the session is authenticated:
        // header auth (X-Admin-Token) is CSRF-exempt and keeps admin mutations
        // working behind proxies, where cookie-only PUTs fail the CSRF Origin
        // check (visual QA finding: the quick theme toggle never persisted).
        const sessionToken = session.auth_method === "rbac" ? null : storedToken;
        setActiveToken(sessionToken);
        await Promise.all([
          fetchAdminPreferences(sessionToken),
          fetchOverviewData(sessionToken),
        ]);
        if (!active) return;
        setAuthState("authenticated");
      })
      .catch(() => {
        if (!active) return;
        setAuthState("locked");
      });
    return () => {
      active = false;
    };
  }, [fetchAdminPreferences, fetchOverviewData, getActiveToken, setActiveToken]);

  const handleLogin = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setAuthError("لطفاً نام کاربری و رمز عبور مدیر را وارد کنید.");
      return;
    }
    setAuthBusy(true);
    setAuthError("");
    try {
      const response = await fetch("/api/v1/admin/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username: username.trim(), password }),
      });
      const payload = (await response.json().catch(() => ({}))) as {
        detail?: string;
        authenticated?: boolean;
        token?: string;
      };
      if (!response.ok || !payload.authenticated || !payload.token) {
        throw new Error(payload.detail ?? "نام کاربری یا رمز عبور مدیر نادرست است.");
      }
      setActiveToken(payload.token);
      await Promise.all([
        fetchAdminPreferences(payload.token),
        fetchOverviewData(payload.token),
      ]);
      setPassword("");
      setAuthState("authenticated");
    } catch (cause) {
      setAuthError(cause instanceof Error ? cause.message : "خطا در ورود به پنل مدیریت");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = async () => {
    const token = getActiveToken();
    await fetch("/api/v1/admin/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: buildAuthHeaders(token),
    }).catch(() => undefined);
    lockAdminPanel();
  };

  const effectiveAdminColorMode = resolveEffectiveColorMode(adminPreferences, systemIsDark);
  const diffMarkersEnabled = adminPreferences.appearance.diff_markers !== false;
  const authHeadersMemo = useMemo(() => buildAuthHeaders(activeTokenState), [activeTokenState]);

  const cycleQuickColorMode = () => {
    const current = adminPreferences.appearance.color_mode;
    const next = current === "light" ? "dark" : current === "dark" ? "system" : "light";
    void patchAdminPreferences({ appearance: { color_mode: next } });
  };

  const handleAdminJumpBook = useCallback(
    (targetBookId: number, pageIndex?: number) => {
      setAdminTab("books");
      setPendingBookJump({ bookId: targetBookId, pageIndex });
    },
    [setAdminTab]
  );

  const handleAdminJumpUser = useCallback(
    (userId: string) => {
      setAdminTab("users");
      setUsersRefreshSignal((n) => n + 1);
      setJumpUserId(userId);
    },
    [setAdminTab]
  );

  const clearPendingBookJump = useCallback(() => setPendingBookJump(null), []);
  const clearJumpUser = useCallback(() => setJumpUserId(null), []);
  const markOverviewDirty = useCallback(() => {
    void fetchOverviewData();
  }, [fetchOverviewData]);

  const adminQuickCommands = useMemo<SearchItem[]>(
    () => [
      {
        id: "cmd-overview",
        category: "commands",
        title: "نمای کلی سیستم، آمار زنده و تراکنش‌ها",
        subtitle: "وضعیت سرویس‌ها، صفحه‌های نیازمند بازبینی، تراکنش‌ها و لاگ مصرف",
        badge: "تب",
        icon: "nav",
        onSelect: () => {
          setAdminTab("overview");
          void fetchOverviewData();
        },
      },
      {
        id: "cmd-integrations",
        category: "commands",
        title: "API هوش مصنوعی، مدل‌ها، پیامک و درگاه پرداخت",
        subtitle: "تنظیم کلید API، تست مدل‌ها، pgvector/Qdrant، کاوه‌نگار و زرین‌پال",
        badge: "سیستم",
        icon: "nav",
        onSelect: () => setAdminTab("integrations"),
      },
      {
        id: "cmd-books",
        category: "commands",
        title: "کتاب‌ها و پردازش PDF / Markdown",
        subtitle: "آپلود کتاب جدید، بررسی وضعیت، ایندکس برداری و بازبینی صفحه‌ها",
        badge: "تب",
        icon: "book",
        onSelect: () => setAdminTab("books"),
      },
      {
        id: "cmd-plans",
        category: "commands",
        title: "مدیریت پلن‌ها، فضای ذخیره و قیمت توکن",
        subtitle: "ویرایش تعرفه پلن‌ها، حجم مجاز و هدیه ثبت‌نام",
        badge: "تب",
        icon: "plan",
        onSelect: () => {
          setAdminTab("plans");
          setPlansRefreshSignal((n) => n + 1);
        },
      },
      {
        id: "cmd-users",
        category: "commands",
        title: "مدیریت کاربران، نشست‌ها و سهمیه‌ها",
        subtitle: "لیست کاربران، گزارش مصرف، شارژ دستی و لغو نشست‌ها",
        badge: "تب",
        icon: "user",
        onSelect: () => {
          setAdminTab("users");
          setUsersRefreshSignal((n) => n + 1);
        },
      },
      {
        id: "cmd-appearance",
        category: "commands",
        title: "تنظیمات ظاهر، تم، فونت و Diff Markers",
        subtitle: "حالت روشن/تاریک/سیستم، رنگ‌بندی، کنتراست و دسترس‌پذیری",
        badge: "ظاهر",
        icon: "appearance",
        onSelect: () => setAdminTab("appearance"),
      },
    ],
    [fetchOverviewData, setAdminTab]
  );

  if (authState === "checking" || authState === "locked") {
    return (
      <AdminLoginScreen
        authState={authState}
        legacyLoginEnabled={legacyLoginEnabled}
        username={username}
        password={password}
        showPassword={showPassword}
        authBusy={authBusy}
        authError={authError}
        onUsernameChange={setUsername}
        onPasswordChange={setPassword}
        onTogglePassword={() => setShowPassword((prev) => !prev)}
        onSubmit={handleLogin}
      />
    );
  }

  const handleAdminNavSelect = (key: AdminNavKey) => {
    setAdminTab(key);
    if (key === "overview") void fetchOverviewData();
    if (key === "plans") setPlansRefreshSignal((n) => n + 1);
    if (key === "users") setUsersRefreshSignal((n) => n + 1);
  };

  return (
    <main className="admin-shell" dir="rtl">
      <header className="admin-topbar">
        <div className="admin-brand">
          <div className="brand-mark">د</div>
          <div>
            <b>مدیریت درسیار</b>
            <span>مرکز محتوای آموزشی</span>
          </div>
        </div>
        <div className="admin-topbar-actions">
          <button
            type="button"
            className={`admin-theme-chip ${systemMode === "production" ? "live-mode" : ""}`}
            onClick={() => setAdminTab("integrations")}
            title="وضعیت اجرای هوش مصنوعی و تنظیمات API"
          >
            <Zap size={14} />
            <span>{systemMode === "production" ? "تولید AI" : "حالت دمو"}</span>
          </button>
          <button
            type="button"
            className="admin-theme-chip"
            onClick={cycleQuickColorMode}
            title="تغییر سریع حالت رنگ (روشن / تاریک / سیستم)"
            aria-label="تغییر سریع حالت رنگ"
          >
            {adminPreferences.appearance.color_mode === "system" ? (
              <Monitor size={15} />
            ) : effectiveAdminColorMode === "dark" ? (
              <Moon size={15} />
            ) : (
              <Sun size={15} />
            )}
            <span>
              {adminPreferences.appearance.color_mode === "system"
                ? "سیستم"
                : effectiveAdminColorMode === "dark"
                ? "تاریک"
                : "روشن"}
            </span>
          </button>
          <button
            type="button"
            className={`admin-theme-chip ${adminTab === "appearance" ? "active" : ""}`}
            onClick={() => setAdminTab("appearance")}
            title="تنظیمات ظاهر و دسترس‌پذیری"
          >
            <Palette size={15} />
            <span>ظاهر</span>
          </button>
          <Link className="back-link" href="/app">
            <ArrowRight size={17} /> مشاهدهٔ سایت
          </Link>
          <button type="button" className="admin-logout-btn" onClick={() => void handleLogout()}>
            <LogOut size={15} /> خروج
          </button>
          <GlobalSearch
            mode="admin"
            authToken={activeTokenState}
            isAuthenticated
            quickCommands={adminQuickCommands}
            onAdminSelectBook={handleAdminJumpBook}
            onAdminSelectUser={handleAdminJumpUser}
            onAdminSelectPlan={() => {
              setAdminTab("plans");
              setPlansRefreshSignal((n) => n + 1);
            }}
          />
        </div>
      </header>
      <div className="admin-body">
        <AdminSideNav active={adminTab} onSelect={handleAdminNavSelect} />
        <div className="admin-content">
          <div className="admin-heading">
            <div>
              <span className="eyebrow">مرکز کنترل جامع مدیریت درسیار</span>
              <h1>{tabMetadata.title}</h1>
              <p>{tabMetadata.description}</p>
            </div>
            <div className="admin-heading-mark">
              {adminTab === "overview" ? (
                <Activity size={25} />
              ) : adminTab === "books" ? (
                <BookOpen size={25} />
              ) : adminTab === "plans" ? (
                <Crown size={25} />
              ) : adminTab === "users" ? (
                <Users size={25} />
              ) : adminTab === "integrations" ? (
                <Cpu size={25} />
              ) : adminTab === "feedback" ? (
                <MessageSquareWarning size={25} />
              ) : (
                <Palette size={25} />
              )}
            </div>
          </div>

          <div className="admin-warning admin-protected-note">
            <ShieldCheck size={18} />
            <span>
              <b>دسترسی ویژهٔ مدیران</b> · مسیر /admin از محیط دانش‌آموز جدا شده است. در محیط عملیاتی از حساب دارای نقش مدیریتی استفاده کنید؛ ورود با رمز مشترک غیرفعال است.
            </span>
          </div>

          {adminTab === "overview" && (
            <>
              <AdminOverviewPanel
                overview={overviewData}
                loading={overviewLoading}
                error={overviewError}
                onRefresh={() => void fetchOverviewData()}
                onJumpToTab={(tab) => {
                  setAdminTab(tab);
                  if (tab === "plans") setPlansRefreshSignal((n) => n + 1);
                  if (tab === "users") setUsersRefreshSignal((n) => n + 1);
                }}
                onJumpToBookPage={handleAdminJumpBook}
                onJumpToUser={handleAdminJumpUser}
              />
              <AdminOverviewReports authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
            </>
          )}

          {adminTab === "integrations" && (
            <AdminIntegrationsPanel
              authHeaders={authHeadersMemo}
              onUnauthorized={lockAdminPanel}
              onSettingsApplied={(payload: AdminSystemSettingsPayload) => {
                setSystemMode(payload.config.demo_mode ? "demo" : "production");
              }}
            />
          )}

          {adminTab === "providers" && (
            <AdminProvidersPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "feedback" && (
            <AdminFeedbackPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} days={7} />
          )}

          {adminTab === "observability" && (
            <AdminObservabilityPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "roles" && (
            <AdminRolesQuotasPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "kb" && (
            <AdminKbPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "skills" && (
            <AdminSkillsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "capabilities" && (
            <AdminCapabilitiesPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "widgets" && (
            <AdminWidgetsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "agents" && (
            <AdminAgentStudioPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "rag" && (
            <AdminRagControlPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "credits" && (
            <AdminCreditsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "sms" && (
            <AdminSmsWalletPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "parent_school" && (
            <AdminParentSchoolPanel
              authHeaders={authHeadersMemo}
              onUnauthorized={lockAdminPanel}
            />
          )}

          {adminTab === "verification" && (
            <AdminVerificationPanel
              authHeaders={authHeadersMemo}
              onUnauthorized={lockAdminPanel}
            />
          )}

          {adminTab === "flashcards" && (
            <AdminFlashcardsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "exams" && (
            <AdminExamsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "classrooms" && (
            <AdminClassroomsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "deep_learning" && (
            <AdminPhase5Panel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "rich_study" && (
            <AdminPhase6Panel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "podcasts" && (
            <AdminPodcastsPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
          )}

          {adminTab === "appearance" && (
            <AdminAppearancePanel
              preferences={adminPreferences}
              systemIsDark={systemIsDark}
              saving={appearanceSaving}
              onPatchPreferences={patchAdminPreferences}
              onResetPreferences={resetAdminPreferences}
            />
          )}

          {adminTab === "plans" && (
            <AdminPlansTab
              activeToken={activeTokenState}
              onUnauthorized={lockAdminPanel}
              refreshSignal={plansRefreshSignal}
            />
          )}

          {adminTab === "users" && (
            <>
              <div className="admin-users-shell">
                <AdminUsersPanel authHeaders={authHeadersMemo} onUnauthorized={lockAdminPanel} />
              </div>
              <AdminUsersUsageTab
                activeToken={activeTokenState}
                onUnauthorized={lockAdminPanel}
                refreshSignal={usersRefreshSignal}
                jumpUserId={jumpUserId}
                onClearJumpUser={clearJumpUser}
              />
            </>
          )}

          {adminTab === "books" && (
            <AdminBooksWorkspace
              activeToken={activeTokenState}
              onUnauthorized={lockAdminPanel}
              diffMarkersEnabled={diffMarkersEnabled}
              codeFontSize={adminPreferences.appearance.code_font_size}
              pendingJump={pendingBookJump}
              onClearPendingJump={clearPendingBookJump}
              onOverviewDirty={markOverviewDirty}
            />
          )}
        </div>
      </div>
    </main>
  );
}

// `useSearchParams` needs a Suspense boundary during static prerendering; the admin
// shell itself is client-only, so a minimal placeholder is enough.
export default function AdminPage() {
  return (
    <Suspense
      fallback={
        <main className="admin-shell" dir="rtl">
          <div className="admin-loading-state">در حال بارگذاری پنل مدیریت…</div>
        </main>
      }
    >
      <AdminPageBody />
    </Suspense>
  );
}
