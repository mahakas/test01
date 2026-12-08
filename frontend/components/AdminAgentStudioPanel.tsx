"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  LoaderCircle,
  Play,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";
import { toast } from "@/lib/toast";
import { buttonClass, cx, cardClass, tableClass } from "@/components/ui";

export type AgentToolCatalogItem = {
  tool_key: string;
  title_fa: string;
  description_fa: string;
  is_read_only: boolean;
  requires_confirmation: boolean;
  default_max_calls: number;
};

export type AgentToolBinding = {
  id: number;
  agent_key: string;
  tool_key: string;
  title_fa: string;
  description_fa?: string;
  is_enabled: boolean;
  is_read_only: boolean;
  requires_confirmation: boolean;
  max_calls_per_turn: number;
};

export type AgentStats = {
  total_runs: number;
  non_success_runs: number;
  avg_latency_ms: number;
  total_tokens: number;
};

export type AdminAgentItem = {
  key: string;
  title_fa: string;
  title_en: string;
  role_summary_fa: string;
  category: string;
  system_prompt: string;
  linked_skill_slug: string | null;
  routed_feature_key: string;
  model_override: string | null;
  fallback_model: string | null;
  temperature: number;
  max_steps: number;
  max_tokens_budget: number;
  allowed_roles: string[];
  handoff_targets: string[];
  is_system: boolean;
  is_enabled: boolean;
  sort_order: number;
  version: number;
  updated_by: string | null;
  updated_at: string | null;
  tools: AgentToolBinding[];
  enabled_tools_count: number;
  stats?: AgentStats;
};

export type AgentTraceStep = {
  step: number;
  kind: string;
  status: string;
  detail?: string;
  tool?: string;
  target_agent?: string;
  provider?: string | null;
  model?: string | null;
};

export type AgentExecutionTrace = {
  id: string;
  agent_key: string;
  agent_version: number;
  execution_mode: string;
  trigger_source: string;
  actor: string | null;
  routed_to_agent_key: string | null;
  input_preview: string;
  output_preview: string | null;
  steps: AgentTraceStep[];
  tools_used: string[];
  step_count: number;
  max_steps_limit: number;
  tokens_in: number;
  tokens_out: number;
  token_budget_limit: number;
  provider_name: string | null;
  model_name: string | null;
  status: string;
  error_message: string | null;
  latency_ms: number;
  created_at: string | null;
};

type AgentListPayload = {
  agents: AdminAgentItem[];
  tool_catalog: AgentToolCatalogItem[];
  feature_keys: string[];
  known_roles: string[];
  categories: string[];
  skills: { slug: string; title_fa: string; is_active: boolean; version: number }[];
};

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized: () => void;
};

type StudioTab = "config" | "tools" | "sandbox";

const CATEGORY_LABELS: Record<string, string> = {
  routing: "مسیریابی",
  instruction: "آموزش و حل مسئله",
  verification: "راستی‌آزمایی",
  assessment: "آزمون‌سازی",
  coaching: "کوچینگ و برنامه‌ریزی",
  family: "والدین",
  custom: "سفارشی",
};

const ROLE_LABELS: Record<string, string> = {
  super_admin: "مدیر ارشد",
  admin: "مدیر",
  moderator: "ناظر",
  teacher: "معلم",
  student: "دانش‌آموز",
  guardian: "والد",
};

const TRACE_STATUS_LABELS: Record<string, string> = {
  success: "موفق",
  error: "خطا",
  blocked: "مسدودشده (گارد)",
  step_limit: "سقف گام/ابزار",
  budget_exceeded: "عبور از بودجه توکن",
};

export default function AdminAgentStudioPanel({ authHeaders, onUnauthorized }: Props) {
  const [payload, setPayload] = useState<AgentListPayload | null>(null);
  const [selectedKey, setSelectedKey] = useState<string>("");
  const [studioTab, setStudioTab] = useState<StudioTab>("config");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  // Selected agent edit draft
  const [titleFa, setTitleFa] = useState("");
  const [titleEn, setTitleEn] = useState("");
  const [roleSummary, setRoleSummary] = useState("");
  const [category, setCategory] = useState("instruction");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [linkedSkill, setLinkedSkill] = useState("");
  const [featureKey, setFeatureKey] = useState("chat");
  const [modelOverride, setModelOverride] = useState("");
  const [fallbackModel, setFallbackModel] = useState("");
  const [temperature, setTemperature] = useState("0.2");
  const [maxSteps, setMaxSteps] = useState("4");
  const [maxTokensBudget, setMaxTokensBudget] = useState("4096");
  const [allowedRoles, setAllowedRoles] = useState<string[]>([]);
  const [handoffTargets, setHandoffTargets] = useState<string[]>([]);
  const [isEnabled, setIsEnabled] = useState(true);
  const [toolDrafts, setToolDrafts] = useState<
    Record<string, { enabled: boolean; maxCalls: number; requiresConfirmation: boolean }>
  >({});
  const [confirmDelete, setConfirmDelete] = useState(false);

  // Create custom agent form
  const [creatingOpen, setCreatingOpen] = useState(false);
  const [newKey, setNewKey] = useState("");
  const [newTitleFa, setNewTitleFa] = useState("");
  const [newPrompt, setNewPrompt] = useState("");
  const [newFeatureKey, setNewFeatureKey] = useState("chat");

  // Sandbox & traces
  const [sandboxPrompt, setSandboxPrompt] = useState("");
  const [sandboxMode, setSandboxMode] = useState<"dry_run" | "live">("dry_run");
  const [sandboxRole, setSandboxRole] = useState("student");
  const [sandboxTools, setSandboxTools] = useState<string[]>([]);
  const [sandboxBusy, setSandboxBusy] = useState(false);
  const [latestTrace, setLatestTrace] = useState<AgentExecutionTrace | null>(null);
  const [traces, setTraces] = useState<AgentExecutionTrace[]>([]);
  const [tracesLoading, setTracesLoading] = useState(false);
  const [traceStatusFilter, setTraceStatusFilter] = useState("");

  const syncDraft = useCallback(
    (agent: AdminAgentItem, catalog: AgentToolCatalogItem[]) => {
      setTitleFa(agent.title_fa);
      setTitleEn(agent.title_en);
      setRoleSummary(agent.role_summary_fa);
      setCategory(agent.category);
      setSystemPrompt(agent.system_prompt);
      setLinkedSkill(agent.linked_skill_slug ?? "");
      setFeatureKey(agent.routed_feature_key);
      setModelOverride(agent.model_override ?? "");
      setFallbackModel(agent.fallback_model ?? "");
      setTemperature(String(agent.temperature));
      setMaxSteps(String(agent.max_steps));
      setMaxTokensBudget(String(agent.max_tokens_budget));
      setAllowedRoles([...agent.allowed_roles]);
      setHandoffTargets([...agent.handoff_targets]);
      setIsEnabled(agent.is_enabled);
      setConfirmDelete(false);

      const boundMap = new Map(agent.tools.map((b) => [b.tool_key, b]));
      const nextTools: Record<
        string,
        { enabled: boolean; maxCalls: number; requiresConfirmation: boolean }
      > = {};
      for (const meta of catalog) {
        const bound = boundMap.get(meta.tool_key);
        nextTools[meta.tool_key] = {
          enabled: Boolean(bound?.is_enabled),
          maxCalls: bound?.max_calls_per_turn ?? meta.default_max_calls,
          requiresConfirmation: bound?.requires_confirmation ?? meta.requires_confirmation,
        };
      }
      setToolDrafts(nextTools);
      setSandboxRole(agent.allowed_roles.includes("student") ? "student" : (agent.allowed_roles[0] ?? "admin"));
      setSandboxTools([]);
    },
    [],
  );

  const loadAgents = useCallback(
    async (preferKey?: string) => {
      setLoading(true);
      setError("");
      try {
        const res = await fetch("/api/v1/admin/agents", {
          cache: "no-store",
          credentials: "same-origin",
          headers: authHeaders,
        });
        if (res.status === 401) {
          onUnauthorized();
          return;
        }
        const data = await res.json().catch(() => null);
        if (!res.ok || !data) {
          setError(detailToMessage(data, "بارگذاری فهرست ایجنت‌ها ناموفق بود."));
          return;
        }
        const typed = data as AgentListPayload;
        setPayload(typed);
        const targetKey = preferKey || selectedKey || typed.agents[0]?.key || "";
        const found = typed.agents.find((a) => a.key === targetKey) ?? typed.agents[0];
        if (found) {
          setSelectedKey(found.key);
          syncDraft(found, typed.tool_catalog);
        }
      } catch {
        setError("ارتباط با سرور برای دریافت ایجنت‌ها برقرار نشد.");
      } finally {
        setLoading(false);
      }
    },
    [authHeaders, onUnauthorized, selectedKey, syncDraft],
  );

  const loadTraces = useCallback(
    async (agentKey: string, statusFilter = traceStatusFilter) => {
      if (!agentKey) return;
      setTracesLoading(true);
      try {
        const params = new URLSearchParams({ agent_key: agentKey, limit: "25" });
        if (statusFilter) params.set("status", statusFilter);
        const res = await fetch(`/api/v1/admin/agents/traces?${params.toString()}`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: authHeaders,
        });
        if (res.status === 401) {
          onUnauthorized();
          return;
        }
        if (!res.ok) return;
        const data = (await res.json()) as { traces?: AgentExecutionTrace[] };
        setTraces(Array.isArray(data.traces) ? data.traces : []);
      } catch {
        setTraces([]);
      } finally {
        setTracesLoading(false);
      }
    },
    [authHeaders, onUnauthorized, traceStatusFilter],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadAgents();
    }, 0);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authHeaders]);

  useEffect(() => {
    if (!selectedKey) return;
    const timer = window.setTimeout(() => {
      void loadTraces(selectedKey, traceStatusFilter);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [selectedKey, traceStatusFilter, loadTraces]);

  const selectedAgent = useMemo(
    () => payload?.agents.find((a) => a.key === selectedKey) ?? null,
    [payload, selectedKey],
  );

  function selectAgent(agent: AdminAgentItem) {
    setSelectedKey(agent.key);
    setMessage("");
    setError("");
    setLatestTrace(null);
    if (payload) syncDraft(agent, payload.tool_catalog);
  }

  async function saveAgent() {
    if (!selectedAgent || !payload) return;
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...authHeaders,
      };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;

      const toolsBody = payload.tool_catalog
        .filter((meta) => toolDrafts[meta.tool_key]?.enabled)
        .map((meta) => ({
          tool_key: meta.tool_key,
          is_enabled: true,
          requires_confirmation: toolDrafts[meta.tool_key]?.requiresConfirmation ?? meta.requires_confirmation,
          max_calls_per_turn: Math.max(1, Math.min(20, toolDrafts[meta.tool_key]?.maxCalls ?? meta.default_max_calls)),
        }));

      const res = await fetch(`/api/v1/admin/agents/${encodeURIComponent(selectedAgent.key)}`, {
        method: "PUT",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          title_fa: titleFa.trim(),
          title_en: titleEn.trim(),
          role_summary_fa: roleSummary.trim(),
          category,
          system_prompt: systemPrompt.trim(),
          linked_skill_slug: linkedSkill || null,
          clear_linked_skill: !linkedSkill,
          routed_feature_key: featureKey,
          model_override: modelOverride.trim(),
          fallback_model: fallbackModel.trim(),
          temperature: Number(temperature) || 0,
          max_steps: Math.max(1, Math.min(12, Number(maxSteps) || 4)),
          max_tokens_budget: Math.max(256, Math.min(64000, Number(maxTokensBudget) || 4096)),
          allowed_roles: allowedRoles,
          handoff_targets: handoffTargets,
          is_enabled: isEnabled,
          tools: toolsBody,
        }),
      });
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(detailToMessage(data, "ذخیرهٔ تنظیمات ایجنت ناموفق بود."));
        return;
      }
      const nextVer = data?.agent?.version ?? selectedAgent.version;
      const msg = `تغییرات ایجنت «${titleFa.trim()}» ذخیره شد (نسخهٔ v${nextVer}).`;
      setMessage(msg);
      toast.success(msg);
      await loadAgents(selectedAgent.key);
    } finally {
      setSaving(false);
    }
  }

  async function createCustomAgent(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...authHeaders,
      };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;
      const res = await fetch("/api/v1/admin/agents", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          key: newKey.trim().toLowerCase(),
          title_fa: newTitleFa.trim(),
          system_prompt: newPrompt.trim(),
          routed_feature_key: newFeatureKey,
          category: "custom",
          allowed_roles: ["super_admin", "admin", "teacher", "student"],
        }),
      });
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(detailToMessage(data, "ایجاد ایجنت سفارشی ناموفق بود."));
        return;
      }
      const createdKey = String(data?.agent?.key ?? newKey.trim().toLowerCase());
      setCreatingOpen(false);
      setNewKey("");
      setNewTitleFa("");
      setNewPrompt("");
      const msg = `ایجنت سفارشی «${createdKey}» ایجاد شد.`;
      setMessage(msg);
      toast.success(msg);
      await loadAgents(createdKey);
    } finally {
      setSaving(false);
    }
  }

  async function deleteCustomAgent() {
    if (!selectedAgent || selectedAgent.is_system) return;
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const headers: Record<string, string> = { ...authHeaders };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;
      const res = await fetch(`/api/v1/admin/agents/${encodeURIComponent(selectedAgent.key)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers,
      });
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(detailToMessage(data, "حذف ایجنت ناموفق بود."));
        return;
      }
      setConfirmDelete(false);
      setMessage(`ایجنت «${selectedAgent.key}» حذف شد.`);
      await loadAgents(payload?.agents.find((a) => a.key !== selectedAgent.key)?.key);
    } finally {
      setSaving(false);
    }
  }

  async function runSandbox(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedAgent || !sandboxPrompt.trim()) return;
    setSandboxBusy(true);
    setError("");
    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...authHeaders,
      };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;
      const res = await fetch(
        `/api/v1/admin/agents/${encodeURIComponent(selectedAgent.key)}/sandbox`,
        {
          method: "POST",
          credentials: "same-origin",
          headers,
          body: JSON.stringify({
            prompt: sandboxPrompt.trim(),
            mode: sandboxMode,
            simulate_role: sandboxRole,
            simulate_tools: sandboxTools,
          }),
        },
      );
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(detailToMessage(data, "اجرای تست Sandbox ناموفق بود."));
        return;
      }
      setLatestTrace(data.trace as AgentExecutionTrace);
      await loadTraces(selectedAgent.key, traceStatusFilter);
    } finally {
      setSandboxBusy(false);
    }
  }

  if (loading && !payload) {
    return (
      <section className={cardClass("admin")}>
        <div className="review-loading">
          <LoaderCircle className="spin" size={18} />
          <span>در حال بارگذاری استودیوی ایجنت‌ها…</span>
        </div>
      </section>
    );
  }

  const agents = payload?.agents ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className={cardClass("admin")}>
        <div className="card-heading">
          <div>
            <h2 style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
              <Bot size={18} />
              استودیوی ایجنت‌ها (۸ ایجنت هسته + سفارشی)
            </h2>
            <p>
              تنظیم پرامپت سیستمی، اتصال به مهارت‌ها و مسیرهای مدل AI Gateway (مجهز به Circuit Breaker)،
              فهرست ابزارهای مجاز، سقف گام و بودجهٔ سخت توکن، تست Sandbox و ثبت ردپای اجرا (`agent_execution_traces`).
            </p>
          </div>
          <div className="admin-chip-row">
            <button
              type="button"
              className={buttonClass("primary")}
              onClick={() => setCreatingOpen((v) => !v)}
            >
              {creatingOpen ? <X size={14} /> : <Plus size={14} />}
              <span>{creatingOpen ? "بستن فرم" : "ایجنت سفارشی جدید"}</span>
            </button>
            <button
              type="button"
              className="admin-theme-chip"
              disabled={loading}
              onClick={() => void loadAgents(selectedKey)}
            >
              <RefreshCw size={14} className={loading ? "spin" : ""} /> بازخوانی
            </button>
          </div>
        </div>

        {error && (
          <div className="inline-error" role="alert" style={{ marginBottom: 10 }}>
            {error}
          </div>
        )}
        {message && (
          <div className="admin-status ok" style={{ marginBottom: 10 }}>
            <CheckCircle2 size={14} /> {message}
          </div>
        )}

        {creatingOpen && (
          <form
            onSubmit={createCustomAgent}
            style={{
              padding: 12,
              marginBottom: 14,
              borderRadius: 10,
              border: "1px solid var(--border, #cbd5e1)",
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            <strong>ساخت ایجنت سفارشی</strong>
            <div className="admin-grid">
              <label className="form-field">
                <span>کلید انگلیسی (یکتا)</span>
                <input
                  dir="ltr"
                  value={newKey}
                  onChange={(e) => setNewKey(e.target.value)}
                  placeholder="olympiad_coach"
                  required
                />
              </label>
              <label className="form-field">
                <span>عنوان فارسی</span>
                <input
                  value={newTitleFa}
                  onChange={(e) => setNewTitleFa(e.target.value)}
                  placeholder="مربی المپیاد ریاضی"
                  required
                />
              </label>
              <label className="form-field">
                <span>مسیر مدل (Feature Route)</span>
                <select value={newFeatureKey} onChange={(e) => setNewFeatureKey(e.target.value)}>
                  {(payload?.feature_keys ?? ["chat"]).map((fk) => (
                    <option key={fk} value={fk}>
                      {fk}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="form-field">
              <span>پرامپت سیستمی اولیه</span>
              <textarea
                rows={3}
                value={newPrompt}
                onChange={(e) => setNewPrompt(e.target.value)}
                placeholder="دستورالعمل دقیق، لحن و قواعد استناد به کتاب درسی…"
                required
              />
            </label>
            <div>
              <button type="submit" className={buttonClass("primary")} disabled={saving}>
                {saving ? <LoaderCircle className="spin" size={14} /> : <Plus size={14} />}
                <span>ثبت ایجنت</span>
              </button>
            </div>
          </form>
        )}

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
            gap: 10,
          }}
        >
          {agents.map((agent) => {
            const active = agent.key === selectedKey;
            return (
              <button
                key={agent.key}
                type="button"
                onClick={() => selectAgent(agent)}
                aria-pressed={active}
                style={{
                  textAlign: "right",
                  padding: "10px 12px",
                  borderRadius: 10,
                  cursor: "pointer",
                  background: "transparent",
                  color: "inherit",
                  border: active
                    ? "2px solid var(--accent, #2563eb)"
                    : "1px solid var(--border, #e2e8f0)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: "0.9rem" }}>{agent.title_fa}</strong>
                  <span className={`admin-status ${agent.is_enabled ? "ok" : "bad"}`} style={{ fontSize: "0.72rem" }}>
                    {agent.is_enabled ? "فعال" : "خاموش"}
                  </span>
                </div>
                <div className="admin-muted" dir="ltr" style={{ fontSize: "0.75rem" }}>
                  {agent.key} · v{agent.version}
                </div>
                <div style={{ fontSize: "0.76rem", opacity: 0.85 }}>
                  {CATEGORY_LABELS[agent.category] ?? agent.category} · {agent.enabled_tools_count} ابزار ·{" "}
                  {agent.stats?.total_runs ?? 0} اجرا
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {selectedAgent && payload && (
        <section className={cardClass("admin")} aria-label={`ویرایش ایجنت ${selectedAgent.title_fa}`}>
          <div className="card-heading">
            <div>
              <h2>
                {selectedAgent.title_fa}{" "}
                <span className="admin-muted" dir="ltr" style={{ fontSize: "0.85rem" }}>
                  ({selectedAgent.key} · v{selectedAgent.version})
                </span>
              </h2>
              <p>{selectedAgent.role_summary_fa || "ایجنت سفارشی قابل پیکربندی."}</p>
            </div>
            <div className="admin-chip-row">
              <button
                type="button"
                className={studioTab === "config" ? buttonClass("primary") : "admin-theme-chip"}
                onClick={() => setStudioTab("config")}
              >
                <ShieldCheck size={14} /> پیکربندی و پرامپت
              </button>
              <button
                type="button"
                className={studioTab === "tools" ? buttonClass("primary") : "admin-theme-chip"}
                onClick={() => setStudioTab("tools")}
              >
                <Wrench size={14} /> ابزارهای مجاز ({Object.values(toolDrafts).filter((t) => t.enabled).length})
              </button>
              <button
                type="button"
                className={studioTab === "sandbox" ? buttonClass("primary") : "admin-theme-chip"}
                onClick={() => setStudioTab("sandbox")}
              >
                <Play size={14} /> تست Sandbox و Trace ({traces.length})
              </button>
            </div>
          </div>

          {studioTab === "config" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="admin-grid">
                <label className="form-field">
                  <span>عنوان فارسی</span>
                  <input value={titleFa} onChange={(e) => setTitleFa(e.target.value)} />
                </label>
                <label className="form-field">
                  <span>عنوان انگلیسی</span>
                  <input dir="ltr" value={titleEn} onChange={(e) => setTitleEn(e.target.value)} />
                </label>
                <label className="form-field">
                  <span>دسته</span>
                  <select value={category} onChange={(e) => setCategory(e.target.value)}>
                    {payload.categories.map((cat) => (
                      <option key={cat} value={cat}>
                        {CATEGORY_LABELS[cat] ?? cat}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="form-field">
                  <span>مسیر مدل (AI Gateway Route)</span>
                  <select value={featureKey} onChange={(e) => setFeatureKey(e.target.value)}>
                    {payload.feature_keys.map((fk) => (
                      <option key={fk} value={fk}>
                        {fk}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="form-field">
                  <span>مهارت متصل (Skill)</span>
                  <select value={linkedSkill} onChange={(e) => setLinkedSkill(e.target.value)}>
                    <option value="">بدون مهارت متصل</option>
                    {payload.skills.map((s) => (
                      <option key={s.slug} value={s.slug}>
                        {s.title_fa} ({s.slug} · v{s.version})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="form-field">
                  <span>مدل اختصاصی (اختیاری)</span>
                  <input
                    dir="ltr"
                    value={modelOverride}
                    onChange={(e) => setModelOverride(e.target.value)}
                    placeholder="خالی = پیروی از Feature Route"
                  />
                </label>
                <label className="form-field">
                  <span>مدل پشتیبان (Fallback اختیاری)</span>
                  <input
                    dir="ltr"
                    value={fallbackModel}
                    onChange={(e) => setFallbackModel(e.target.value)}
                    placeholder="مثال: gpt-4o-mini"
                  />
                </label>
                <label className="form-field">
                  <span>دما (Temperature: 0–2)</span>
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="2"
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                  />
                </label>
                <label className="form-field">
                  <span>سقف گام در هر نوبت (گارد حلقه)</span>
                  <input
                    type="number"
                    min="1"
                    max="12"
                    value={maxSteps}
                    onChange={(e) => setMaxSteps(e.target.value)}
                  />
                </label>
                <label className="form-field">
                  <span>بودجهٔ سخت توکن (هر نوبت)</span>
                  <input
                    type="number"
                    min="256"
                    max="64000"
                    step="128"
                    value={maxTokensBudget}
                    onChange={(e) => setMaxTokensBudget(e.target.value)}
                  />
                </label>
              </div>

              <label className="form-field">
                <span>خلاصهٔ نقش (نمایش به مدیر و کاتالوگ کاربر)</span>
                <input value={roleSummary} onChange={(e) => setRoleSummary(e.target.value)} />
              </label>

              <label className="form-field">
                <span>پرامپت سیستمی (تغییر پرامپت نسخه را خودکار افزایش می‌دهد)</span>
                <textarea
                  rows={6}
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                />
              </label>

              <div className="form-field">
                <span>نقش‌های مجاز</span>
                <div className="admin-chip-row">
                  {payload.known_roles.map((role) => {
                    const checked = allowedRoles.includes(role);
                    return (
                      <button
                        key={role}
                        type="button"
                        className={`admin-theme-chip ${checked ? "active" : ""}`}
                        onClick={() =>
                          setAllowedRoles((prev) =>
                            prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role],
                          )
                        }
                      >
                        {ROLE_LABELS[role] ?? role}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="form-field">
                <span>ایجنت‌های مقصد مجاز برای Handoff (بدون حلقه به خود)</span>
                <div className="admin-chip-row">
                  {agents
                    .filter((a) => a.key !== selectedAgent.key)
                    .map((other) => {
                      const checked = handoffTargets.includes(other.key);
                      return (
                        <button
                          key={other.key}
                          type="button"
                          className={`admin-theme-chip ${checked ? "active" : ""}`}
                          onClick={() =>
                            setHandoffTargets((prev) =>
                              prev.includes(other.key)
                                ? prev.filter((k) => k !== other.key)
                                : [...prev, other.key],
                            )
                          }
                        >
                          {other.title_fa}
                        </button>
                      );
                    })}
                </div>
              </div>

              <label className="admin-chip-row" style={{ cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={isEnabled}
                  onChange={(e) => setIsEnabled(e.target.checked)}
                />
                <span>ایجنت فعال باشد</span>
              </label>

              <div className="admin-chip-row" style={{ justifyContent: "space-between" }}>
                <button
                  type="button"
                  className={buttonClass("primary")}
                  disabled={saving}
                  onClick={() => void saveAgent()}
                >
                  {saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}
                  <span>ذخیرهٔ تنظیمات ایجنت</span>
                </button>

                {!selectedAgent.is_system && (
                  <div className="admin-chip-row">
                    {!confirmDelete ? (
                      <button
                        type="button"
                        className={cx(buttonClass("outline"), "danger")}
                        onClick={() => setConfirmDelete(true)}
                      >
                        <Trash2 size={14} /> حذف ایجنت سفارشی
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          className={cx(buttonClass("outline"), "danger")}
                          disabled={saving}
                          onClick={() => void deleteCustomAgent()}
                        >
                          تأیید نهایی حذف
                        </button>
                        <button
                          type="button"
                          className="admin-theme-chip"
                          onClick={() => setConfirmDelete(false)}
                        >
                          انصراف
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {studioTab === "tools" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className={tableClass("admin-wrap")}>
                <table className={tableClass("admin")}>
                  <thead>
                    <tr>
                      <th>مجاز</th>
                      <th>ابزار</th>
                      <th>نوع</th>
                      <th>سقف فراخوانی در هر نوبت</th>
                      <th>نیازمند تأیید</th>
                    </tr>
                  </thead>
                  <tbody>
                    {payload.tool_catalog.map((meta) => {
                      const draft = toolDrafts[meta.tool_key] ?? {
                        enabled: false,
                        maxCalls: meta.default_max_calls,
                        requiresConfirmation: meta.requires_confirmation,
                      };
                      return (
                        <tr key={meta.tool_key}>
                          <td>
                            <input
                              type="checkbox"
                              aria-label={`فعال‌سازی ابزار ${meta.title_fa}`}
                              checked={draft.enabled}
                              onChange={(e) =>
                                setToolDrafts((prev) => ({
                                  ...prev,
                                  [meta.tool_key]: { ...draft, enabled: e.target.checked },
                                }))
                              }
                            />
                          </td>
                          <td>
                            <b>{meta.title_fa}</b>
                            <div className="admin-muted" dir="ltr" style={{ fontSize: "0.75rem" }}>
                              {meta.tool_key}
                            </div>
                            <div className="admin-muted" style={{ fontSize: "0.78rem" }}>
                              {meta.description_fa}
                            </div>
                          </td>
                          <td>{meta.is_read_only ? "فقط‌خواندنی" : "نوشتنی"}</td>
                          <td>
                            <input
                              type="number"
                              min="1"
                              max="20"
                              style={{ width: 68 }}
                              disabled={!draft.enabled}
                              value={draft.maxCalls}
                              onChange={(e) =>
                                setToolDrafts((prev) => ({
                                  ...prev,
                                  [meta.tool_key]: {
                                    ...draft,
                                    maxCalls: Math.max(1, Math.min(20, Number(e.target.value) || 1)),
                                  },
                                }))
                              }
                            />
                          </td>
                          <td>
                            <input
                              type="checkbox"
                              disabled={!draft.enabled}
                              checked={draft.requiresConfirmation}
                              onChange={(e) =>
                                setToolDrafts((prev) => ({
                                  ...prev,
                                  [meta.tool_key]: {
                                    ...draft,
                                    requiresConfirmation: e.target.checked,
                                  },
                                }))
                              }
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div>
                <button
                  type="button"
                  className={buttonClass("primary")}
                  disabled={saving}
                  onClick={() => void saveAgent()}
                >
                  {saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}
                  <span>ذخیرهٔ اتصال ابزارها</span>
                </button>
              </div>
            </div>
          )}

          {studioTab === "sandbox" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <form
                onSubmit={runSandbox}
                style={{ display: "flex", flexDirection: "column", gap: 10 }}
              >
                <div className="admin-grid">
                  <label className="form-field">
                    <span>حالت اجرا</span>
                    <select
                      value={sandboxMode}
                      onChange={(e) => setSandboxMode(e.target.value as "dry_run" | "live")}
                    >
                      <option value="dry_run">شبیه‌سازی امن (Dry-Run — بدون هزینه و تماس خروجی)</option>
                      <option value="live">اجرای زنده (از طریق AI Gateway و Circuit Breaker)</option>
                    </select>
                  </label>
                  <label className="form-field">
                    <span>نقش شبیه‌سازی‌شده</span>
                    <select value={sandboxRole} onChange={(e) => setSandboxRole(e.target.value)}>
                      {payload.known_roles.map((role) => (
                        <option key={role} value={role}>
                          {ROLE_LABELS[role] ?? role} ({role})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="form-field">
                  <span>آزمون گارد ابزارها (ابزارهایی که در این نوبت درخواست شوند — اختیاری)</span>
                  <div className="admin-chip-row">
                    {payload.tool_catalog.map((meta) => {
                      const active = sandboxTools.includes(meta.tool_key);
                      return (
                        <button
                          key={meta.tool_key}
                          type="button"
                          className={`admin-theme-chip ${active ? "active" : ""}`}
                          onClick={() =>
                            setSandboxTools((prev) =>
                              prev.includes(meta.tool_key)
                                ? prev.filter((k) => k !== meta.tool_key)
                                : [...prev, meta.tool_key],
                            )
                          }
                        >
                          {meta.title_fa}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <label className="form-field">
                  <span>پیام آزمایشی</span>
                  <textarea
                    rows={3}
                    value={sandboxPrompt}
                    onChange={(e) => setSandboxPrompt(e.target.value)}
                    placeholder="مثال: یک آزمون ۳ سؤالی از قانون دوم نیوتن طرح کن"
                    required
                  />
                </label>

                <div>
                  <button
                    type="submit"
                    className={buttonClass("primary")}
                    disabled={sandboxBusy || !sandboxPrompt.trim()}
                  >
                    {sandboxBusy ? <LoaderCircle className="spin" size={14} /> : <Play size={14} />}
                    <span>اجرای تست Sandbox</span>
                  </button>
                </div>
              </form>

              {latestTrace && (
                <div
                  style={{
                    padding: 12,
                    borderRadius: 10,
                    border: "1px solid var(--border, #cbd5e1)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                  }}
                  aria-live="polite"
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                    <span className={`admin-status ${latestTrace.status === "success" ? "ok" : "bad"}`}>
                      {latestTrace.status === "success" ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
                      {TRACE_STATUS_LABELS[latestTrace.status] ?? latestTrace.status}
                    </span>
                    <span className="admin-muted" style={{ fontSize: "0.8rem" }}>
                      {latestTrace.step_count}/{latestTrace.max_steps_limit} گام ·{" "}
                      توکن: {latestTrace.tokens_in + latestTrace.tokens_out}/{latestTrace.token_budget_limit} ·{" "}
                      {latestTrace.latency_ms}ms
                      {latestTrace.routed_to_agent_key ? ` · ارجاع ← ${latestTrace.routed_to_agent_key}` : ""}
                    </span>
                  </div>
                  {latestTrace.error_message && (
                    <div className="inline-error">{latestTrace.error_message}</div>
                  )}
                  {latestTrace.output_preview && (
                    <div dir="auto" style={{ fontSize: "0.86rem", whiteSpace: "pre-wrap" }}>
                      {latestTrace.output_preview}
                    </div>
                  )}
                  <ol style={{ margin: 0, paddingInlineStart: 20, fontSize: "0.8rem" }}>
                    {latestTrace.steps.map((st) => (
                      <li key={st.step}>
                        <b>[{st.kind}]</b> ({st.status}){st.tool ? ` · ${st.tool}` : ""}
                        {st.detail ? ` — ${st.detail}` : ""}
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 8 }}>
                  <strong style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.9rem" }}>
                    <Activity size={15} /> تاریخچهٔ ردپای اجرا (Execution Traces)
                  </strong>
                  <div className="admin-chip-row">
                    <select
                      aria-label="فیلتر وضعیت trace"
                      value={traceStatusFilter}
                      onChange={(e) => setTraceStatusFilter(e.target.value)}
                    >
                      <option value="">همه وضعیت‌ها</option>
                      <option value="success">موفق</option>
                      <option value="blocked">مسدودشده</option>
                      <option value="step_limit">سقف گام</option>
                      <option value="budget_exceeded">بودجه توکن</option>
                      <option value="error">خطا</option>
                    </select>
                    <button
                      type="button"
                      className="admin-theme-chip"
                      disabled={tracesLoading}
                      onClick={() => void loadTraces(selectedAgent.key, traceStatusFilter)}
                    >
                      <RefreshCw size={13} className={tracesLoading ? "spin" : ""} /> بازخوانی
                    </button>
                  </div>
                </div>

                {traces.length === 0 ? (
                  <div className="admin-muted" style={{ fontSize: "0.84rem" }}>
                    هنوز ردپای اجرایی برای این ایجنت ثبت نشده است.
                  </div>
                ) : (
                  <div className={tableClass("admin-wrap")}>
                    <table className={tableClass("admin")}>
                      <thead>
                        <tr>
                          <th>وضعیت</th>
                          <th>حالت</th>
                          <th>نسخه</th>
                          <th>ورودی</th>
                          <th>گام / توکن</th>
                          <th>زمان</th>
                        </tr>
                      </thead>
                      <tbody>
                        {traces.map((tr) => (
                          <tr key={tr.id}>
                            <td>
                              <span className={`admin-status ${tr.status === "success" ? "ok" : "bad"}`}>
                                {TRACE_STATUS_LABELS[tr.status] ?? tr.status}
                              </span>
                            </td>
                            <td dir="ltr" style={{ fontSize: "0.76rem" }}>
                              {tr.execution_mode}
                            </td>
                            <td dir="ltr">v{tr.agent_version}</td>
                            <td style={{ maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                              {tr.input_preview}
                              {tr.routed_to_agent_key ? ` → ${tr.routed_to_agent_key}` : ""}
                            </td>
                            <td dir="ltr" style={{ fontSize: "0.78rem" }}>
                              {tr.step_count}/{tr.max_steps_limit} · {tr.tokens_in + tr.tokens_out}t
                            </td>
                            <td dir="ltr" style={{ fontSize: "0.78rem" }}>
                              {tr.latency_ms}ms
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
