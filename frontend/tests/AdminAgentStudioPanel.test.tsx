import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAgentStudioPanel from "@/components/AdminAgentStudioPanel";

const fetchMock = vi.hoisted(() => vi.fn());

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const seedPayload = {
  agents: [
    {
      key: "supervisor_router",
      title_fa: "سرپرست و مسیریاب هوشمند",
      title_en: "Supervisor / Router",
      role_summary_fa: "مسیریابی امن به ۸ ایجنت",
      category: "routing",
      system_prompt: "تو سرپرست و مسیریاب مرکزی هستی.",
      linked_skill_slug: null,
      routed_feature_key: "intent_router",
      model_override: null,
      fallback_model: null,
      temperature: 0,
      max_steps: 3,
      max_tokens_budget: 1200,
      allowed_roles: ["student", "guardian", "admin"],
      handoff_targets: ["socratic_tutor", "exam_designer"],
      is_system: true,
      is_enabled: true,
      sort_order: 10,
      version: 1,
      updated_by: "seed",
      updated_at: "2026-12-06T12:00:00Z",
      tools: [
        {
          id: 1,
          agent_key: "supervisor_router",
          tool_key: "student_memory_read",
          title_fa: "خواندن حافظهٔ یادگیرنده",
          is_enabled: true,
          is_read_only: true,
          requires_confirmation: false,
          max_calls_per_turn: 2,
        },
      ],
      enabled_tools_count: 1,
      stats: { total_runs: 0, non_success_runs: 0, avg_latency_ms: 0, total_tokens: 0 },
    },
    {
      key: "socratic_tutor",
      title_fa: "معلم سقراطی",
      title_en: "Socratic Tutor",
      role_summary_fa: "آموزش مرحله‌به‌مرحله",
      category: "instruction",
      system_prompt: "تو معلم خصوصی سقراطی هستی.",
      linked_skill_slug: "tutor_core",
      routed_feature_key: "chat",
      model_override: null,
      fallback_model: null,
      temperature: 0.25,
      max_steps: 5,
      max_tokens_budget: 4096,
      allowed_roles: ["student", "admin"],
      handoff_targets: ["verifier"],
      is_system: true,
      is_enabled: true,
      sort_order: 20,
      version: 1,
      updated_by: "seed",
      updated_at: "2026-12-06T12:00:00Z",
      tools: [],
      enabled_tools_count: 0,
      stats: { total_runs: 2, non_success_runs: 0, avg_latency_ms: 12, total_tokens: 180 },
    },
  ],
  tool_catalog: [
    {
      tool_key: "student_memory_read",
      title_fa: "خواندن حافظهٔ یادگیرنده",
      description_fa: "مطالعهٔ نقاط ضعف دانش‌آموز",
      is_read_only: true,
      requires_confirmation: false,
      default_max_calls: 2,
    },
    {
      tool_key: "textbook_rag_search",
      title_fa: "جستجوی ترکیبی کتاب درسی (RAG)",
      description_fa: "بازیابی صفحات تأییدشدهٔ QA",
      is_read_only: true,
      requires_confirmation: false,
      default_max_calls: 4,
    },
  ],
  feature_keys: ["chat", "intent_router", "audio_podcast_script", "audio_podcast_tts"],
  known_roles: ["super_admin", "admin", "moderator", "teacher", "student", "guardian"],
  categories: ["routing", "instruction", "verification", "assessment", "coaching", "family", "custom"],
  skills: [{ slug: "tutor_core", title_fa: "مهارت معلم", is_active: true, version: 1 }],
};

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AdminAgentStudioPanel (Phase 4 — T4.4)", () => {
  it("loads agents, edits prompt & tool bindings via PUT, and runs sandbox dry-run trace", async () => {
    const user = userEvent.setup();
    const traces: unknown[] = [];

    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      const path = String(url);
      if (path === "/api/v1/auth/csrf") return jsonResponse({ csrf_token: "csrf-ok" });
      if (path === "/api/v1/admin/agents" && (!init.method || init.method === "GET")) {
        return jsonResponse(seedPayload);
      }
      if (path.startsWith("/api/v1/admin/agents/traces")) {
        return jsonResponse({ traces, count: traces.length });
      }
      if (path === "/api/v1/admin/agents/socratic_tutor" && init.method === "PUT") {
        const body = JSON.parse(String(init.body));
        expect(body.tools).toEqual([
          expect.objectContaining({ tool_key: "textbook_rag_search", is_enabled: true }),
        ]);
        return jsonResponse({ agent: { ...seedPayload.agents[1], version: 2 } });
      }
      if (path === "/api/v1/admin/agents/socratic_tutor/sandbox" && init.method === "POST") {
        const trace = {
          id: "tr-1",
          agent_key: "socratic_tutor",
          agent_version: 2,
          execution_mode: "sandbox_dry_run",
          trigger_source: "admin_sandbox",
          actor: "admin",
          routed_to_agent_key: null,
          input_preview: "قانون دوم نیوتن را توضیح بده",
          output_preview: "شبیه‌سازی موفق برای «معلم سقراطی» (v2).",
          steps: [
            { step: 1, kind: "policy_gate", status: "ok", detail: "نقش student مجاز است" },
            { step: 2, kind: "dry_run_summary", status: "ok", detail: "بدون تماس خروجی" },
          ],
          tools_used: ["textbook_rag_search"],
          step_count: 2,
          max_steps_limit: 5,
          tokens_in: 64,
          tokens_out: 0,
          token_budget_limit: 4096,
          provider_name: "dry-run",
          model_name: "gpt-4o-mini",
          status: "success",
          error_message: null,
          latency_ms: 4,
          created_at: "2026-12-06T12:05:00Z",
        };
        traces.unshift(trace);
        return jsonResponse({ trace, provider_called: false });
      }
      return jsonResponse({ detail: `unhandled ${path}` }, 404);
    });

    render(<AdminAgentStudioPanel authHeaders={{ Authorization: "Bearer t" }} onUnauthorized={vi.fn()} />);

    // Select second agent card (exact match excludes handoff chip)
    const tutorCard = await screen.findByRole("button", { name: /socratic_tutor/ });
    await user.click(tutorCard);

    // Enable textbook_rag_search in Tools tab and save
    await user.click(screen.getByRole("button", { name: /ابزارهای مجاز/ }));
    await user.click(screen.getByLabelText("فعال‌سازی ابزار جستجوی ترکیبی کتاب درسی (RAG)"));
    await user.click(screen.getByRole("button", { name: /ذخیرهٔ اتصال ابزارها/ }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/agents/socratic_tutor",
        expect.objectContaining({ method: "PUT" }),
      ),
    );

    // Switch to Sandbox tab & execute dry-run
    await user.click(screen.getByRole("button", { name: /تست Sandbox و Trace/ }));
    await user.type(screen.getByPlaceholderText(/قانون دوم نیوتن/), "قانون دوم نیوتن را توضیح بده");
    await user.click(screen.getByRole("button", { name: /اجرای تست Sandbox/ }));

    expect(await screen.findByText(/شبیه‌سازی موفق برای «معلم سقراطی»/)).toBeInTheDocument();
    expect(screen.getByText(/\[policy_gate\]/)).toBeInTheDocument();
  });

  it("creates a custom agent via POST /api/v1/admin/agents", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      const path = String(url);
      if (path === "/api/v1/auth/csrf") return jsonResponse({ csrf_token: "csrf-ok" });
      if (path === "/api/v1/admin/agents" && (!init.method || init.method === "GET")) {
        return jsonResponse(seedPayload);
      }
      if (path.startsWith("/api/v1/admin/agents/traces")) {
        return jsonResponse({ traces: [], count: 0 });
      }
      if (path === "/api/v1/admin/agents" && init.method === "POST") {
        const body = JSON.parse(String(init.body));
        expect(body.key).toBe("chem_lab");
        return jsonResponse({ agent: { ...seedPayload.agents[1], key: "chem_lab", is_system: false } }, 201);
      }
      return jsonResponse({ detail: `unhandled ${path}` }, 404);
    });

    render(<AdminAgentStudioPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    const openCreateBtn = await screen.findByRole("button", { name: /ایجنت سفارشی جدید/ });

    await user.click(openCreateBtn);
    await user.type(screen.getByPlaceholderText("olympiad_coach"), "chem_lab");
    await user.type(screen.getByPlaceholderText("مربی المپیاد ریاضی"), "مربی آزمایشگاه شیمی");
    await user.type(
      screen.getByPlaceholderText(/دستورالعمل دقیق/),
      "تو مربی امن آزمایشگاه شیمی دورهٔ متوسطه هستی.",
    );
    await user.click(screen.getByRole("button", { name: /ثبت ایجنت/ }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/agents",
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });
});
