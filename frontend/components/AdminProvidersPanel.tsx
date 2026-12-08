"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ensureCsrfToken } from "@/lib/apiClient";
import { toast } from "@/lib/toast";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  KeyRound,
  LoaderCircle,
  Plus,
  Pencil,
  RefreshCw,
  RotateCcw,
  Route,
  Save,
  Search,
  ShieldAlert,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { buttonClass, cx, cardClass, tableClass } from "@/components/ui";

export type AdminProvider = {
  id: number;
  name: string;
  provider_type: string;
  base_url: string | null;
  capabilities: string[];
  is_active: boolean;
  has_api_key: boolean;
  api_key_masked: string;
  last_test_status: string | null;
  last_test_latency_ms: number | null;
  last_test_at: string | null;
};

export type AdminFeatureRoute = {
  id: number;
  feature_key: string;
  provider_id: number;
  model_name: string;
  temperature: number;
  max_tokens: number | null;
  fallback_provider_id: number | null;
  fallback_model_name: string | null;
  fallback_chain?: { provider_id: number; model_name: string | null }[];
  is_active: boolean;
};

export type CircuitBreakerSnapshot = {
  provider_id?: number;
  provider_key: string;
  state: "closed" | "open" | "half_open";
  consecutive_failures: number;
  failure_threshold: number;
  total_failures: number;
  total_opened: number;
  retry_after_seconds: number;
  cooldown_seconds: number;
  last_error: string | null;
  half_open_in_flight: number;
};

export type CircuitBreakerOverview = {
  enabled: boolean;
  backend: "redis" | "memory" | string;
  failure_threshold: number;
  cooldown_seconds: number;
  half_open_max_calls: number;
  open_count: number;
  half_open_count: number;
  by_provider_id: Record<string, CircuitBreakerSnapshot>;
};

type ProviderListPayload = {
  providers: AdminProvider[];
  provider_types: string[];
  capabilities: string[];
  media_generation?: MediaGenerationReadiness;
  circuit_breakers?: CircuitBreakerOverview;
};

type MediaGenerationAction = {
  key: "image_generation" | "video_generation";
  label_fa: string;
  reason_fa: string;
  enabled: boolean;
  status: string;
  checks: {
    adapter_registered: boolean;
    route_registered: boolean;
    provider_capability_registered: boolean;
  };
};

type MediaGenerationReadiness = {
  provider_calls_made: boolean;
  actions: MediaGenerationAction[];
};

type LocalBgeReadiness = {
  backend_enabled: boolean;
  ready: boolean;
  model_id: string;
  dimension: number;
  checks: {
    python_executable: boolean;
    sentence_transformers: boolean;
    cached_model: boolean;
    expected_profile: boolean;
  };
  issues: string[];
  provider_calls_made: boolean;
  model_loaded: boolean;
  network_used: boolean;
};

type RouteListPayload = {
  routes: AdminFeatureRoute[];
  providers: { id: number; name: string; is_active: boolean; capabilities: string[] }[];
  feature_keys: { key: string; label_fa: string }[];
};

type Physics3StageSource = {
  pdf_page_index: number;
  printed_page_number: number | null;
  chapter_title: string | null;
  review_status: string;
  score: number;
  excerpt: string;
};

type Physics3StagePayload = {
  mode: "owner_only_staging";
  provider_called: boolean;
  review_status: string;
  answer?: string;
  results?: Physics3StageSource[];
  sources?: Physics3StageSource[];
};

const PROVIDER_TYPE_LABELS: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  gemini: "Google Gemini",
  openai_compatible: "سازگار با OpenAI",
  local: "لوکال / سرور اختصاصی",
};

const CAPABILITY_LABELS: Record<string, string> = {
  chat: "گفت‌وگو",
  vision: "تحلیل تصویر ورودی",
  stt: "گفتار به متن",
  tts: "متن به گفتار",
  embedding: "بردارسازی",
};

export default function AdminProvidersPanel({
  authHeaders,
  onUnauthorized,
}: {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
}) {
  const [providers, setProviders] = useState<AdminProvider[]>([]);
  const [providerTypes, setProviderTypes] = useState<string[]>([]);
  const [capabilities, setCapabilities] = useState<string[]>([]);
  const [mediaReadiness, setMediaReadiness] = useState<MediaGenerationReadiness | null>(null);
  const [circuitBreakers, setCircuitBreakers] = useState<CircuitBreakerOverview | null>(null);
  const [localBgeReadiness, setLocalBgeReadiness] = useState<LocalBgeReadiness | null>(null);
  const [routePayload, setRoutePayload] = useState<RouteListPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [providerModels, setProviderModels] = useState<Record<number, string[]>>({});
  const [modelsBusyId, setModelsBusyId] = useState<number | null>(null);
  const [stageQuery, setStageQuery] = useState("");
  const [stageBusyMode, setStageBusyMode] = useState<"search" | "ask" | null>(null);
  const [stageResult, setStageResult] = useState<Physics3StagePayload | null>(null);
  const [stageError, setStageError] = useState("");

  // New-provider form
  const [formName, setFormName] = useState("");
  const [formType, setFormType] = useState("openai");
  const [formBaseUrl, setFormBaseUrl] = useState("");
  const [formApiKey, setFormApiKey] = useState("");
  const [formCaps, setFormCaps] = useState<string[]>(["chat"]);
  const [editingProviderId, setEditingProviderId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editType, setEditType] = useState("openai");
  const [editBaseUrl, setEditBaseUrl] = useState("");
  const [editApiKey, setEditApiKey] = useState("");
  const [editCaps, setEditCaps] = useState<string[]>([]);
  const [clearEditApiKey, setClearEditApiKey] = useState(false);

  const handle = useCallback(
    (status: number) => {
      if (status === 401) onUnauthorized();
      return status >= 200 && status < 300;
    },
    [onUnauthorized],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [providersRes, routesRes, bgeRes] = await Promise.all([
        fetch("/api/v1/admin/providers", {
          credentials: "same-origin",
          headers: authHeaders,
        }),
        fetch("/api/v1/admin/routes", {
          credentials: "same-origin",
          headers: authHeaders,
        }),
        fetch("/api/v1/admin/providers/local-bge-readiness", {
          credentials: "same-origin",
          headers: authHeaders,
        }),
      ]);
      if (!handle(providersRes.status) || !handle(routesRes.status)) {
        setError("دسترسی مدیریت منقضی شده است.");
        return;
      }
      const providerData = (await providersRes.json()) as ProviderListPayload;
      setProviders(providerData.providers);
      setProviderTypes(providerData.provider_types);
      setCapabilities(providerData.capabilities);
      setMediaReadiness(providerData.media_generation ?? null);
      setCircuitBreakers(providerData.circuit_breakers ?? null);
      setRoutePayload((await routesRes.json()) as RouteListPayload);
      setLocalBgeReadiness(
        bgeRes.ok ? ((await bgeRes.json()) as LocalBgeReadiness) : null,
      );
    } catch {
      setError("بارگذاری تنظیمات ارائه‌دهنده‌ها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, handle]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const activeProviders = useMemo(
    () => providers.filter((provider) => provider.is_active),
    [providers],
  );

  async function createProvider(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (!formName.trim()) {
      setError("نام ارائه‌دهنده را وارد کنید.");
      return;
    }
    const response = await fetch("/api/v1/admin/providers", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...authHeaders },
      body: JSON.stringify({
        name: formName.trim(),
        provider_type: formType,
        base_url: formBaseUrl.trim() || null,
        api_key: formApiKey.trim() || null,
        capabilities: formCaps,
        is_active: true,
      }),
    });
    if (!handle(response.status)) {
      const detail = await response.json().catch(() => ({}));
      setError(detail?.detail ?? "ثبت ارائه‌دهنده ناموفق بود.");
      return;
    }
    setMessage("ارائه‌دهنده ثبت شد. کلید API فقط رمزنگاری‌شده ذخیره می‌شود.");
    setFormName("");
    setFormBaseUrl("");
    setFormApiKey("");
    setFormCaps(["chat"]);
    await load();
  }

  function beginProviderEdit(provider: AdminProvider) {
    setEditingProviderId(provider.id);
    setEditName(provider.name);
    setEditType(provider.provider_type);
    setEditBaseUrl(provider.base_url ?? "");
    setEditApiKey("");
    setEditCaps([...provider.capabilities]);
    setClearEditApiKey(false);
    setError("");
    setMessage("");
  }

  function cancelProviderEdit() {
    setEditingProviderId(null);
    setEditApiKey("");
    setClearEditApiKey(false);
  }

  async function resetCircuitBreaker(provider: AdminProvider) {
    setBusyId(provider.id);
    setError("");
    setMessage("");
    try {
      const headers: Record<string, string> = { ...authHeaders };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;
      const response = await fetch(
        `/api/v1/admin/providers/${provider.id}/circuit-breaker/reset`,
        {
          method: "POST",
          credentials: "same-origin",
          headers,
        },
      );
      if (!handle(response.status)) {
        const detail = await response.json().catch(() => ({}));
        setError(detail?.detail ?? "بازنشانی مدار ارائه‌دهنده ناموفق بود.");
        return;
      }
      const msg = `مدار محافظ (Circuit Breaker) ارائه‌دهندهٔ «${provider.name}» بازنشانی و بسته شد.`;
      setMessage(msg);
      toast.success(msg);
      await load();
    } finally {
      setBusyId(null);
    }
  }

  async function saveProviderEdit(event: React.FormEvent) {
    event.preventDefault();
    if (editingProviderId === null) return;
    if (!editName.trim()) {
      setError("نام نمایشی ارائه‌دهنده را وارد کنید.");
      return;
    }
    if (clearEditApiKey && editApiKey.trim()) {
      setError("برای حذف کلید، فیلد کلید جدید را خالی بگذارید.");
      return;
    }
    setBusyId(editingProviderId);
    setError("");
    setMessage("");
    try {
      const response = await fetch(`/api/v1/admin/providers/${editingProviderId}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({
          name: editName.trim(),
          provider_type: editType,
          base_url: editBaseUrl.trim() || null,
          capabilities: editCaps,
          api_key: editApiKey.trim() || null,
          clear_api_key: clearEditApiKey,
        }),
      });
      if (!handle(response.status)) {
        const detail = await response.json().catch(() => ({}));
        setError(detail?.detail ?? "ویرایش ارائه‌دهنده ناموفق بود.");
        return;
      }
      setMessage("تنظیمات ارائه‌دهنده به‌روزرسانی شد.");
      cancelProviderEdit();
      await load();
    } catch {
      setError("ذخیرهٔ تغییرات ارائه‌دهنده ناموفق بود.");
    } finally {
      setBusyId(null);
    }
  }

  async function testProvider(id: number) {
    setBusyId(id);
    setError("");
    setMessage("");
    try {
      const response = await fetch(`/api/v1/admin/providers/${id}/test`, {
        method: "POST",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (!handle(response.status)) {
        toast.error("تست اتصال ناموفق بود.");
        return;
      }
      const payload = await response.json();
      if (payload.ok) {
        toast.success(
          `اتصال موفق (${payload.latency_ms} میلی‌ثانیه${payload.models_count ? ` · ${payload.models_count} مدل` : ""}).`,
        );
      } else {
        toast.error(`اتصال برقرار نشد: ${payload.error ?? "خطای نامشخص"}`);
      }
      await load();
    } finally {
      setBusyId(null);
    }
  }

  async function loadProviderModels(id: number) {
    setModelsBusyId(id);
    setError("");
    try {
      const response = await fetch(`/api/v1/admin/providers/${id}/models`, {
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (!handle(response.status)) { setError("بارگذاری فهرست مدل‌ها ناموفق بود."); return; }
      const payload = await response.json();
      const models = Array.isArray(payload) ? payload : payload?.models;
      if (!Array.isArray(models)) { setError("پاسخ فهرست مدل‌ها معتبر نیست."); return; }
      setProviderModels((previous) => ({
        ...previous,
        [id]: models.map((model: unknown) => typeof model === "string" ? model :
          model && typeof model === "object" && "id" in model ? String(model.id) : "")
          .filter((model: string) => model.length > 0),
      }));
    } catch {
      setError("بارگذاری فهرست مدل‌ها ناموفق بود.");
    } finally { setModelsBusyId(null); }
  }

  async function runPhysics3Staging(mode: "search" | "ask") {
    if (!stageQuery.trim()) {
      setStageError("پرسش را وارد کنید.");
      return;
    }
    setStageBusyMode(mode);
    setStageError("");
    setStageResult(null);
    try {
      const response = await fetch(`/api/v1/admin/staging/physics3/${mode}`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ query: stageQuery.trim(), top_k: 3 }),
      });
      if (!handle(response.status)) {
        const detail = await response.json().catch(() => ({}));
        setStageError(
          response.status === 403 || response.status === 401
            ? "این آزمون فقط برای نشست RBAC با نقش super_admin فعال است."
            : detail?.detail ?? "آزمون staging ناموفق بود.",
        );
        return;
      }
      setStageResult((await response.json()) as Physics3StagePayload);
    } catch {
      setStageError("ارتباط با مسیر آزمون staging برقرار نشد.");
    } finally {
      setStageBusyMode(null);
    }
  }

  async function toggleProvider(provider: AdminProvider) {
    setBusyId(provider.id);
    try {
      const response = await fetch(`/api/v1/admin/providers/${provider.id}`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ is_active: !provider.is_active }),
      });
      if (handle(response.status)) await load();
    } finally {
      setBusyId(null);
    }
  }

  async function deleteProvider(provider: AdminProvider) {
    setBusyId(provider.id);
    setError("");
    try {
      const response = await fetch(`/api/v1/admin/providers/${provider.id}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: authHeaders,
      });
      if (!handle(response.status)) {
        const detail = await response.json().catch(() => ({}));
        setError(detail?.detail ?? "حذف ناموفق بود.");
        return;
      }
      await load();
    } finally {
      setBusyId(null);
    }
  }

  async function saveRoute(
    featureKey: string,
    providerId: number,
    modelName: string,
    temperature: number,
    fallbackChain: { provider_id: number; model_name: string | null }[],
  ) {
    setError("");
    setMessage("");
    const response = await fetch("/api/v1/admin/routes", {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...authHeaders },
      body: JSON.stringify({
        feature_key: featureKey,
        provider_id: providerId,
        model_name: modelName,
        temperature,
        fallback_chain: fallbackChain,
        is_active: true,
      }),
    });
    if (!handle(response.status)) {
      const detail = await response.json().catch(() => ({}));
      setError(detail?.detail ?? "ذخیرهٔ مسیر مدل ناموفق بود.");
      return;
    }
    setMessage("مسیر اصلی و زنجیرهٔ جایگزین ذخیره شد.");
    await load();
  }

  if (loading) {
    return (
      <div className={cardClass("admin", "admin-empty")}>
        <div>
          <LoaderCircle size={22} className="spin" />
        </div>
        <b>بارگذاری ارائه‌دهنده‌ها و مسیر مدل‌ها…</b>
      </div>
    );
  }

  return (
    <div className="admin-billing-stack">
      {message && (
        <div className="success-note admin-banner">
          <CheckCircle2 size={15} />
          {message}
        </div>
      )}
      {error && <div className="inline-error admin-banner">{error}</div>}

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>آمادگی تولید تصویر و ویدئو</h2>
            <p>
              این وضعیت دربارهٔ اتصال واقعی Darsyar است، نه فهرست قابلیت‌های اعلام‌شدهٔ یک provider.
              این وضعیت‌سنجی تست خارجی یا فراخوانی provider انجام نمی‌دهد.
            </p>
          </div>
          <span className="step-badge"><AlertTriangle size={14} /></span>
        </div>
        {mediaReadiness?.actions?.map((action) => (
          <div className="admin-billing-stack" key={action.key}>
            <div className={`admin-status ${action.enabled ? "ok" : "bad"}`}>
              {action.enabled ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
              {action.label_fa} · {action.enabled ? "آماده" : "در دسترس نیست"}
            </div>
            <p className="admin-muted">{action.reason_fa}</p>
          </div>
        ))}
        {(!mediaReadiness || !mediaReadiness.actions?.length) && (
          <p className="admin-muted">
            وضعیت قابلیت دریافت نشد؛ تولید تصویر و ویدئو به‌صورت fail-closed غیرفعال می‌ماند.
          </p>
        )}
        <p className="admin-muted">
          برای پیاده‌سازی واقعی باید provider دقیق و قرارداد API/model انتخاب شود؛ برای ویدئو،
          مسیر ساخت کار، پیگیری وضعیت و دریافت فایل نیز لازم است. تست عمومی اتصال یا فهرست مدل‌ها
          پشتیبانی تولید را ثابت نمی‌کند.
        </p>
      </section>

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>آمادگی BGE‑M3 محلی</h2>
            <p>
              فقط مسیر اجرای محلی، وجود sentence-transformers و فایل‌های مدل کش‌شده بررسی می‌شود؛
              مدل بارگذاری یا دانلود نمی‌شود و هیچ providerای فراخوانی نمی‌شود.
            </p>
          </div>
          <button type="button" className="admin-theme-chip" onClick={() => void load()}>
            <RefreshCw size={14} /> بازخوانی وضعیت
          </button>
        </div>
        {!localBgeReadiness ? (
          <p className="admin-muted">وضعیت محلی دریافت نشد؛ هیچ دانلود یا fallback خودکاری انجام نمی‌شود.</p>
        ) : (
          <div className="admin-billing-stack" aria-live="polite">
            <span className={`admin-status ${localBgeReadiness.ready ? "ok" : "bad"}`}>
              {localBgeReadiness.ready ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
              {localBgeReadiness.ready
                ? "BGE‑M3 محلی آماده است"
                : localBgeReadiness.backend_enabled
                  ? "BGE‑M3 محلی آماده نیست"
                  : "BGE‑M3 محلی انتخاب نشده است"}
              {` · ${localBgeReadiness.model_id} · ${localBgeReadiness.dimension} بُعد`}
            </span>
            <div className="admin-chip-row">
              {([
                ["python_executable", "Python"],
                ["sentence_transformers", "sentence-transformers"],
                ["cached_model", "مدل کش‌شده"],
                ["expected_profile", "پروفایل ۱۰۲۴ بُعدی"],
              ] as const).map(([key, label]) => (
                <span key={key} className={`admin-status ${localBgeReadiness.checks[key] ? "ok" : "bad"}`}>
                  {localBgeReadiness.checks[key] ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
                  {label}
                </span>
              ))}
            </div>
            {localBgeReadiness.issues.map((issue) => (
              <p className="admin-muted" key={issue}>{issue}</p>
            ))}
            <p className="admin-muted">
              این بررسی فقط پیش‌نیازها را می‌سنجد؛ آماده‌بودن آن تضمین اجرای موفق inference نیست.
            </p>
          </div>
        )}
      </section>

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>افزودن ارائه‌دهندهٔ هوش مصنوعی</h2>
            <p>
              کلید API با Fernet رمزنگاری و فقط رمزنگاری‌شده ذخیره می‌شود؛ در هیچ پاسخ API
              به‌صورت متن ساده برنمی‌گردد. دانش‌آموزان به این بخش دسترسی ندارند.
            </p>
          </div>
          <span className="step-badge">
            <KeyRound size={14} />
          </span>
        </div>

        <form className="admin-form" onSubmit={createProvider}>
          <div className="form-row">
            <label className="form-field">
              <span>نام نمایشی</span>
              <input
                value={formName}
                onChange={(event) => setFormName(event.target.value)}
                placeholder="مثلاً OpenAI اصلی"
                maxLength={120}
              />
            </label>
            <label className="form-field">
              <span>نوع ارائه‌دهنده</span>
              <select value={formType} onChange={(event) => setFormType(event.target.value)}>
                {(providerTypes.length ? providerTypes : Object.keys(PROVIDER_TYPE_LABELS)).map(
                  (type) => (
                    <option key={type} value={type}>
                      {PROVIDER_TYPE_LABELS[type] ?? type}
                    </option>
                  ),
                )}
              </select>
            </label>
          </div>
          <label className="form-field">
            <span>نشانی پایه (Base URL)</span>
            <input
              dir="ltr"
              value={formBaseUrl}
              onChange={(event) => setFormBaseUrl(event.target.value)}
              placeholder="https://api.openai.com/v1"
            />
          </label>
          <label className="form-field">
            <span>کلید API</span>
            <input
              dir="ltr"
              type="password"
              value={formApiKey}
              onChange={(event) => setFormApiKey(event.target.value)}
              placeholder="sk-..."
              autoComplete="off"
            />
          </label>
          <div className="form-field">
            <span>قابلیت‌ها</span>
            <div className="admin-chip-row">
              {(capabilities.length ? capabilities : Object.keys(CAPABILITY_LABELS)).map((cap) => {
                const active = formCaps.includes(cap);
                return (
                  <button
                    key={cap}
                    type="button"
                    className={`admin-theme-chip ${active ? "active" : ""}`}
                    onClick={() =>
                      setFormCaps((prev) =>
                        prev.includes(cap) ? prev.filter((item) => item !== cap) : [...prev, cap],
                      )
                    }
                  >
                    {CAPABILITY_LABELS[cap] ?? cap}
                  </button>
                );
              })}
            </div>
          </div>
          <button className={cx(buttonClass("primary"), "admin-submit")} type="submit">
            <Plus size={17} /> ثبت ارائه‌دهنده
          </button>
        </form>
      </section>

      {editingProviderId !== null && (
        <section className={cardClass("admin")} aria-label="ویرایش ارائه‌دهنده">
          <div className="card-heading">
            <div>
              <h2>ویرایش ارائه‌دهنده</h2>
              <p>
                کلید قبلی نمایش داده نمی‌شود. خالی‌گذاشتن فیلد کلید، مقدار فعلی را نگه می‌دارد؛
                حذف کلید فقط با انتخاب گزینهٔ جداگانه انجام می‌شود.
              </p>
            </div>
          </div>
          <form className="admin-form" onSubmit={saveProviderEdit}>
            <div className="form-row">
              <label className="form-field">
                <span>نام نمایشی ارائه‌دهنده</span>
                <input aria-label="نام نمایشی ارائه‌دهنده" value={editName} onChange={(event) => setEditName(event.target.value)} maxLength={120} />
              </label>
              <label className="form-field">
                <span>نوع ارائه‌دهنده</span>
                <select aria-label="نوع ارائه‌دهنده برای ویرایش" value={editType} onChange={(event) => setEditType(event.target.value)}>
                  {(providerTypes.length ? providerTypes : Object.keys(PROVIDER_TYPE_LABELS)).map((type) => (
                    <option key={type} value={type}>{PROVIDER_TYPE_LABELS[type] ?? type}</option>
                  ))}
                </select>
              </label>
            </div>
            <label className="form-field">
              <span>نشانی پایه (خالی برای پاک‌کردن)</span>
              <input aria-label="نشانی پایه برای ویرایش" dir="ltr" value={editBaseUrl} onChange={(event) => setEditBaseUrl(event.target.value)} maxLength={512} />
            </label>
            <label className="form-field">
              <span>کلید API جدید</span>
              <input
                aria-label="کلید API جدید"
                dir="ltr"
                type="password"
                autoComplete="new-password"
                placeholder="برای حفظ کلید قبلی خالی بماند"
                value={editApiKey}
                disabled={clearEditApiKey}
                onChange={(event) => setEditApiKey(event.target.value)}
              />
            </label>
            <label className="admin-chip-row">
              <input
                type="checkbox"
                checked={clearEditApiKey}
                onChange={(event) => {
                  setClearEditApiKey(event.target.checked);
                  if (event.target.checked) setEditApiKey("");
                }}
              />
              حذف کلید ذخیره‌شده هنگام ذخیرهٔ این فرم
            </label>
            <div className="form-field">
              <span>قابلیت‌ها</span>
              <div className="admin-chip-row">
                {(capabilities.length ? capabilities : Object.keys(CAPABILITY_LABELS)).map((cap) => {
                  const active = editCaps.includes(cap);
                  return (
                    <button
                      key={cap}
                      type="button"
                      className={`admin-theme-chip ${active ? "active" : ""}`}
                      onClick={() => setEditCaps((previous) => previous.includes(cap) ? previous.filter((item) => item !== cap) : [...previous, cap])}
                    >
                      {CAPABILITY_LABELS[cap] ?? cap}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="admin-chip-row">
              <button className={cx(buttonClass("primary"), "admin-submit")} type="submit" disabled={busyId === editingProviderId}>
                <Save size={16} /> ذخیرهٔ تغییرات
              </button>
              <button type="button" className="admin-theme-chip" onClick={cancelProviderEdit}>
                <X size={15} /> انصراف
              </button>
            </div>
          </form>
        </section>
      )}

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>ارائه‌دهنده‌های ثبت‌شده</h2>
            <p>
              تست اتصال و دریافت فهرست مدل‌ها فقط با کلیک صریح، درخواست خروجی به نشانی پایهٔ provider می‌فرستند؛
              بارگذاری و ذخیره‌سازی به‌تنهایی هیچ درخواست providerای انجام نمی‌دهد.
            </p>
          </div>
          <button type="button" className="admin-theme-chip" onClick={() => void load()}>
            <RefreshCw size={14} /> بازخوانی
          </button>
        </div>

        {circuitBreakers && (
          <div
            className="admin-chip-row"
            style={{
              marginBottom: 12,
              padding: "8px 12px",
              borderRadius: 10,
              border: "1px solid var(--border, #e2e8f0)",
              fontSize: "0.82rem",
              justifyContent: "space-between",
            }}
            aria-label="وضعیت کلی مدار محافظ AI Gateway"
          >
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <ShieldAlert size={14} />
              <b>مدار محافظ (Circuit Breaker):</b>{" "}
              {circuitBreakers.enabled ? "فعال" : "غیرفعال"} ·{" "}
              ذخیره‌سازی: {circuitBreakers.backend === "redis" ? "Redis مشترک" : "حافظهٔ فرآیند"} ·{" "}
              آستانه خطا: {circuitBreakers.failure_threshold} ·{" "}
              زمان انتظار: {Math.round(circuitBreakers.cooldown_seconds)}ث
            </span>
            <span>
              مدار باز: <b>{circuitBreakers.open_count}</b>
              {circuitBreakers.half_open_count > 0
                ? ` · نیمه‌باز: ${circuitBreakers.half_open_count}`
                : ""}
            </span>
          </div>
        )}

        {providers.length === 0 ? (
          <div className="admin-empty">
            <div>
              <Cpu size={22} />
            </div>
            <b>هنوز ارائه‌دهنده‌ای ثبت نشده است</b>
            <span>با فرم بالا اولین ارائه‌دهنده را اضافه کنید.</span>
          </div>
        ) : (
          <div className={tableClass("admin-wrap")}>
            <table className={tableClass("admin")}>
              <thead>
                <tr>
                  <th>نام</th>
                  <th>نوع</th>
                  <th>کلید</th>
                  <th>قابلیت‌ها</th>
                  <th>مدار محافظ</th>
                  <th>آخرین تست</th>
                  <th>وضعیت</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {providers.map((provider) => {
                  const cb = circuitBreakers?.by_provider_id?.[String(provider.id)];
                  const cbState = cb?.state ?? "closed";
                  const showResetCb = Boolean(
                    cb && (cbState !== "closed" || cb.consecutive_failures > 0),
                  );
                  return (
                  <tr key={provider.id}>
                    <td>
                      <b>{provider.name}</b>
                      {provider.base_url && (
                        <div className="admin-muted" dir="ltr">
                          {provider.base_url}
                        </div>
                      )}
                    </td>
                    <td>{PROVIDER_TYPE_LABELS[provider.provider_type] ?? provider.provider_type}</td>
                    <td dir="ltr">
                      {provider.has_api_key ? provider.api_key_masked : "—"}
                    </td>
                    <td>
                      {provider.capabilities.length
                        ? provider.capabilities
                            .map((cap) => CAPABILITY_LABELS[cap] ?? cap)
                            .join(" · ")
                        : "—"}
                    </td>
                    <td>
                      {cb ? (
                        <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
                          <span
                            className={`admin-status ${cbState === "closed" ? "ok" : "bad"}`}
                            title={cb.last_error ?? undefined}
                          >
                            {cbState === "open"
                              ? `باز (${Math.ceil(cb.retry_after_seconds)}ث)`
                              : cbState === "half_open"
                                ? "نیمه‌باز (آزمایشی)"
                                : "بسته (سالم)"}
                            {cb.consecutive_failures > 0
                              ? ` · ${cb.consecutive_failures}/${cb.failure_threshold}`
                              : ""}
                          </span>
                          {showResetCb && (
                            <button
                              type="button"
                              className="admin-theme-chip"
                              disabled={busyId === provider.id}
                              onClick={() => void resetCircuitBreaker(provider)}
                              style={{ fontSize: "0.75rem", padding: "2px 8px" }}
                            >
                              <RotateCcw size={12} /> بازنشانی مدار
                            </button>
                          )}
                        </div>
                      ) : (
                        <span className="admin-muted">—</span>
                      )}
                    </td>
                    <td>
                      {provider.last_test_status ? (
                        <span
                          className={`admin-status ${provider.last_test_status === "ok" ? "ok" : "bad"}`}
                        >
                          {provider.last_test_status === "ok" ? (
                            <CheckCircle2 size={13} />
                          ) : (
                            <AlertTriangle size={13} />
                          )}
                          {provider.last_test_status === "ok" ? "موفق" : "ناموفق"}
                          {provider.last_test_latency_ms != null
                            ? ` · ${provider.last_test_latency_ms}ms`
                            : ""}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="admin-theme-chip"
                        onClick={() => void toggleProvider(provider)}
                        disabled={busyId === provider.id}
                      >
                        {provider.is_active ? "فعال" : "غیرفعال"}
                      </button>
                    </td>
                    <td>
                      <div className="admin-chip-row">
                        <button
                          type="button"
                          className="admin-theme-chip"
                          onClick={() => beginProviderEdit(provider)}
                          aria-label={`ویرایش ${provider.name}`}
                        >
                          <Pencil size={14} /> ویرایش
                        </button>
                        <button
                          type="button"
                          className="admin-theme-chip"
                          onClick={() => void testProvider(provider.id)}
                          disabled={busyId === provider.id}
                        >
                          {busyId === provider.id ? (
                            <LoaderCircle size={14} className="spin" />
                          ) : (
                            <Zap size={14} />
                          )}
                          تست
                        </button>
                        <button
                          type="button"
                          className="admin-theme-chip"
                          onClick={() => void loadProviderModels(provider.id)}
                          disabled={modelsBusyId === provider.id}
                          title="فهرست مدل‌ها فقط در حافظهٔ این صفحه نگه‌داری می‌شود."
                        >
                          {modelsBusyId === provider.id ? <LoaderCircle size={14} className="spin" /> : <RefreshCw size={14} />}
                          مدل‌ها
                        </button>
                        <button
                          type="button"
                          className="admin-logout-btn"
                          onClick={() => void deleteProvider(provider)}
                          disabled={busyId === provider.id}
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>مسیر مدل هر قابلیت</h2>
            <p>
              برای هر قابلیت (گفت‌وگو، حل تمرین، آزمون، تصویر، گفتار، بردارسازی) مشخص کنید کدام
              ارائه‌دهنده و مدل استفاده شود. بدون مسیر، مقدار پیش‌فرض سرور به کار می‌رود.
            </p>
          </div>
          <span className="step-badge">
            <Route size={14} />
          </span>
        </div>

        <RouteMatrix
          payload={routePayload}
          providers={activeProviders}
          providerModels={providerModels}
          onSave={saveRoute}
        />
      </section>

      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2>آزمون خصوصی فیزیک ۳ (staging)</h2>
            <p>
              فقط برای super_admin. داده‌ها محلی و فقط‌خواندنی‌اند و همچنان needs_review می‌مانند؛
              برای دانش‌آموزان فعال یا به پایگاه‌داده وارد نمی‌شوند.
            </p>
          </div>
          <span className="step-badge"><Cpu size={14} /></span>
        </div>
        <label className="form-field">
          <span>پرسش آزمایشی</span>
          <textarea
            value={stageQuery}
            onChange={(event) => setStageQuery(event.target.value)}
            rows={3}
            maxLength={1000}
            placeholder="یک پرسش مرتبط با گزیده‌های کتاب بنویسید"
          />
        </label>
        <div className="admin-chip-row">
          <button
            type="button"
            className="admin-theme-chip"
            disabled={stageBusyMode !== null}
            onClick={() => void runPhysics3Staging("search")}
          >
            {stageBusyMode === "search" ? <LoaderCircle size={14} className="spin" /> : <Search size={14} />}
            جست‌وجوی محلی (بدون provider)
          </button>
          <button
            type="button"
            className={buttonClass("primary")}
            disabled={stageBusyMode !== null}
            onClick={() => void runPhysics3Staging("ask")}
            title="پرسش و گزیده‌های بازیابی‌شده برای مدل مسیر chat فرستاده می‌شود."
          >
            {stageBusyMode === "ask" ? <LoaderCircle size={14} className="spin" /> : <Zap size={14} />}
            پاسخ با مدل تنظیم‌شده
          </button>
        </div>
        <p className="admin-muted">
          جست‌وجو فقط BGE‑M3 محلی را اجرا می‌کند. دکمهٔ پاسخ، پرسش و گزیده‌های کوتاه بازیابی‌شده را
          به provider انتخاب‌شده برای chat می‌فرستد؛ هیچ فراخوانی خودکاری انجام نمی‌شود.
        </p>
        {stageError && <div className="inline-error admin-banner">{stageError}</div>}
        {stageResult && (
          <div className="admin-billing-stack" aria-live="polite">
            <div className="admin-status ok">
              {stageResult.provider_called ? "provider فراخوانی شد" : "بدون فراخوانی provider"}
              {" · وضعیت کتاب: "}{stageResult.review_status}
            </div>
            {stageResult.answer && <div className={cardClass("admin")} dir="auto">{stageResult.answer}</div>}
            {(stageResult.sources ?? stageResult.results ?? []).map((source, index) => (
              <details key={`${source.pdf_page_index}-${index}`} className={cardClass("admin")}>
                <summary>
                  صفحهٔ PDF {source.pdf_page_index}
                  {source.printed_page_number != null ? ` · چاپی ${source.printed_page_number}` : ""}
                  {source.chapter_title ? ` · ${source.chapter_title}` : ""}
                  {` · امتیاز ${source.score.toFixed(3)} · ${source.review_status}`}
                </summary>
                <p dir="auto">{source.excerpt}</p>
              </details>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function RouteMatrix({
  payload,
  providers,
  providerModels,
  onSave,
}: {
  payload: RouteListPayload | null;
  providers: AdminProvider[];
  providerModels: Record<number, string[]>;
  onSave: (
    featureKey: string,
    providerId: number,
    modelName: string,
    temperature: number,
    fallbackChain: { provider_id: number; model_name: string | null }[],
  ) => Promise<void>;
}) {
  type FallbackDraft = { providerId: string; modelName: string };
  type RouteDraft = {
    providerId: string;
    modelName: string;
    temperature: string;
    fallbackChain: FallbackDraft[];
  };
  const [drafts, setDrafts] = useState<Record<string, RouteDraft>>({});

  useEffect(() => {
    if (!payload) return;
    const next: Record<string, RouteDraft> = {};
    for (const feature of payload.feature_keys) {
      const existing = payload.routes.find((route) => route.feature_key === feature.key);
      const fallbackChain = existing?.fallback_chain?.length
        ? existing.fallback_chain.map((item) => ({
            providerId: String(item.provider_id),
            modelName: item.model_name ?? "",
          }))
        : existing?.fallback_provider_id
          ? [{
              providerId: String(existing.fallback_provider_id),
              modelName: existing.fallback_model_name ?? "",
            }]
          : [];
      next[feature.key] = {
        providerId: existing ? String(existing.provider_id) : "",
        modelName: existing?.model_name ?? "",
        temperature: existing ? String(existing.temperature) : "0.2",
        fallbackChain,
      };
    }
    const timer = window.setTimeout(() => setDrafts(next), 0);
    return () => window.clearTimeout(timer);
  }, [payload]);

  if (!payload) return <div className="admin-empty">داده‌ای برای مسیر مدل‌ها موجود نیست.</div>;
  if (providers.length === 0) {
    return <div className="admin-empty">ابتدا یک ارائه‌دهندهٔ فعال ثبت کنید.</div>;
  }

  return (
    <div className={tableClass("admin-wrap")}>
      <table className={tableClass("admin")}>
        <thead>
          <tr>
            <th>قابلیت</th>
            <th>ارائه‌دهندهٔ اصلی</th>
            <th>مدل اصلی</th>
            <th>زنجیرهٔ جایگزین (به‌ترتیب)</th>
            <th>دما</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {payload.feature_keys.map((feature) => {
            const draft = drafts[feature.key] ?? {
              providerId: "",
              modelName: "",
              temperature: "0.2",
              fallbackChain: [],
            };
            const fallbackOptions = providers.filter(
              (provider) =>
                String(provider.id) !== draft.providerId &&
                !draft.fallbackChain.some((item) => item.providerId === String(provider.id)),
            );
            return (
              <tr key={feature.key}>
                <td>
                  <b>{feature.label_fa}</b>
                  <div className="admin-muted" dir="ltr">{feature.key}</div>
                </td>
                <td>
                  <select
                    value={draft.providerId}
                    onChange={(event) =>
                      setDrafts((prev) => ({
                        ...prev,
                        [feature.key]: {
                          ...draft,
                          providerId: event.target.value,
                          modelName: "",
                          fallbackChain: draft.fallbackChain.filter(
                            (item) => item.providerId !== event.target.value,
                          ),
                        },
                      }))
                    }
                  >
                    <option value="">— انتخاب کنید —</option>
                    {providers.map((provider) => (
                      <option key={provider.id} value={provider.id}>{provider.name}</option>
                    ))}
                  </select>
                </td>
                <td>
                  <ModelInput providerId={draft.providerId} value={draft.modelName}
                    models={providerModels} ariaLabel={`مدل اصلی برای ${feature.key}`}
                    placeholder="gpt-4o"
                    onChange={(value) => setDrafts((prev) => ({
                      ...prev, [feature.key]: { ...draft, modelName: value },
                    }))} />
                </td>
                <td>
                  <div className="admin-billing-stack">
                    {draft.fallbackChain.map((item, index) => (
                      <div key={index} className="admin-chip-row">
                        <span className="admin-muted">{index + 1}.</span>
                        <select
                          value={item.providerId}
                          onChange={(event) =>
                            setDrafts((prev) => ({
                              ...prev,
                              [feature.key]: {
                                ...draft,
                                fallbackChain: draft.fallbackChain.map((entry, itemIndex) =>
                                  itemIndex === index ? { ...entry, providerId: event.target.value, modelName: "" } : entry,
                                ),
                              },
                            }))
                          }
                        >
                          {providers
                            .filter((provider) =>
                              String(provider.id) === item.providerId ||
                              (String(provider.id) !== draft.providerId &&
                                !draft.fallbackChain.some((entry, itemIndex) =>
                                  itemIndex !== index && entry.providerId === String(provider.id),
                                )),
                            )
                            .map((provider) => (
                              <option key={provider.id} value={provider.id}>{provider.name}</option>
                            ))}
                        </select>
                        <ModelInput providerId={item.providerId} value={item.modelName}
                          models={providerModels}
                          ariaLabel={`مدل جایگزین ${index + 1} برای ${feature.key}`}
                          placeholder="مدل جایگزین"
                          onChange={(value) => setDrafts((prev) => ({
                            ...prev,
                            [feature.key]: {
                              ...draft,
                              fallbackChain: draft.fallbackChain.map((entry, itemIndex) =>
                                itemIndex === index ? { ...entry, modelName: value } : entry,
                              ),
                            },
                          }))} />
                        <button
                          type="button"
                          className="admin-logout-btn"
                          aria-label="حذف ارائه‌دهندهٔ جایگزین"
                          onClick={() =>
                            setDrafts((prev) => ({
                              ...prev,
                              [feature.key]: {
                                ...draft,
                                fallbackChain: draft.fallbackChain.filter((_, itemIndex) => itemIndex !== index),
                              },
                            }))
                          }
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    ))}
                    {fallbackOptions.length > 0 && draft.fallbackChain.length < 8 && (
                      <button
                        type="button"
                        className="admin-theme-chip"
                        onClick={() =>
                          setDrafts((prev) => ({
                            ...prev,
                            [feature.key]: {
                              ...draft,
                              fallbackChain: [
                                ...draft.fallbackChain,
                                { providerId: String(fallbackOptions[0].id), modelName: "" },
                              ],
                            },
                          }))
                        }
                      >
                        <Plus size={14} /> افزودن جایگزین
                      </button>
                    )}
                  </div>
                </td>
                <td>
                  <input
                    dir="ltr"
                    type="number"
                    step="0.1"
                    min="0"
                    max="2"
                    value={draft.temperature}
                    onChange={(event) =>
                      setDrafts((prev) => ({
                        ...prev,
                        [feature.key]: { ...draft, temperature: event.target.value },
                      }))
                    }
                  />
                </td>
                <td>
                  <button
                    type="button"
                    className="admin-theme-chip"
                    disabled={!draft.providerId || !draft.modelName.trim()}
                    onClick={() =>
                      void onSave(
                        feature.key,
                        Number(draft.providerId),
                        draft.modelName.trim(),
                        Number(draft.temperature) || 0.2,
                        draft.fallbackChain
                          .filter((item) => item.providerId)
                          .map((item) => ({
                            provider_id: Number(item.providerId),
                            model_name: item.modelName.trim() || null,
                          })),
                      )
                    }
                  >
                    <Save size={14} /> ذخیره
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}


function ModelInput({ providerId, value, models, onChange, ariaLabel, placeholder }: {
  providerId: string; value: string; models: Record<number, string[]>;
  onChange: (value: string) => void; ariaLabel: string; placeholder: string;
}) {
  const listId = `provider-models-${providerId || "none"}`;
  return <>
    <input dir="ltr" value={value} list={listId} onChange={(event) => onChange(event.target.value)}
      placeholder={placeholder} aria-label={ariaLabel} />
    <datalist id={listId}>
      {(models[Number(providerId)] ?? []).map((model) => <option key={model} value={model} />)}
    </datalist>
  </>;
}
