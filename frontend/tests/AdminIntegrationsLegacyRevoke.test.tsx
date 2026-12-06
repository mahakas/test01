import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminIntegrationsPanel from "@/components/AdminIntegrationsPanel";

afterEach(() => {
  vi.unstubAllGlobals();
});

const SAMPLE_SETTINGS = {
  config: {
    demo_mode: false,
    llm_base_url: "https://api.example.com/v1",
    llm_timeout: 120,
    max_concurrency: 3,
    vision_model_a: "m-a",
    vision_model_b: "m-b",
    vision_model_primary: "m-a",
    vision_model_escalation: null,
    tutor_model: "m-t",
    speech_to_text_model: null,
    audio_base_url: null,
    escalate_figures: false,
    vector_backend: "qdrant",
    qdrant_url: "http://127.0.0.1:6333",
    qdrant_collection: "iran_textbooks_bge_m3",
    embedding_base_url: null,
    embedding_model: "BAAI/bge-m3",
    embedding_dimension: 1024,
    sms_provider: "demo",
    sms_sender: null,
    sms_template: null,
    sms_webhook_url: null,
    otp_ttl_seconds: 180,
    otp_resend_seconds: 60,
    otp_max_attempts: 5,
    user_session_ttl_seconds: 2592000,
    admin_session_ttl_seconds: 43200,
    payment_provider: "demo",
    zarinpal_sandbox: false,
    public_app_url: null,
  },
  secrets: {
    llm_api_key: { configured: true, source: "env", masked: "****" },
    audio_api_key: { configured: false, source: "unset", masked: "" },
    embedding_api_key: { configured: false, source: "unset", masked: "" },
    sms_api_key: { configured: false, source: "unset", masked: "" },
    zarinpal_merchant_id: { configured: false, source: "unset", masked: "" },
  },
  env_defaults: {
    demo_mode: false,
    llm_base_url: "https://api.example.com/v1",
    llm_timeout: 120,
    max_concurrency: 3,
    vision_model_a: "m-a",
    vision_model_b: "m-b",
    vision_model_primary: "m-a",
    vision_model_escalation: null,
    tutor_model: "m-t",
    speech_to_text_model: null,
    audio_base_url: null,
    escalate_figures: false,
    vector_backend: "qdrant",
    qdrant_url: "http://127.0.0.1:6333",
    qdrant_collection: "iran_textbooks_bge_m3",
    embedding_base_url: null,
    embedding_model: "BAAI/bge-m3",
    embedding_dimension: 1024,
    sms_provider: "demo",
    sms_sender: null,
    sms_template: null,
    sms_webhook_url: null,
    otp_ttl_seconds: 180,
    otp_resend_seconds: 60,
    otp_max_attempts: 5,
    user_session_ttl_seconds: 2592000,
    admin_session_ttl_seconds: 43200,
    payment_provider: "demo",
    zarinpal_sandbox: false,
    public_app_url: null,
  },
  overridden_keys: [],
  auth_info: {
    admin_username: "admin",
    has_custom_auth_secret: true,
  },
  provider_presets: [],
};

describe("AdminIntegrationsPanel — revoke legacy admin sessions", () => {
  it("requires two-step confirmation, POSTs revoke-legacy-sessions, and displays revoked_count", async () => {
    const user = userEvent.setup();
    const calls: Array<{ method: string; url: string; headers?: HeadersInit; credentials?: RequestCredentials }> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit = {}) => {
        const method = init.method ?? "GET";
        calls.push({ method, url, headers: init.headers, credentials: init.credentials });
        if (method === "GET" && url === "/api/v1/admin/settings") {
          return new Response(JSON.stringify(SAMPLE_SETTINGS), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (method === "POST" && url === "/api/v1/admin/auth/revoke-legacy-sessions") {
          return new Response(JSON.stringify({ revoked_count: 3 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ detail: `unhandled ${url}` }), { status: 404 });
      })
    );

    render(
      <AdminIntegrationsPanel
        authHeaders={{ Authorization: "Bearer adm-1" }}
        onUnauthorized={vi.fn()}
      />
    );

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /لغو نشست‌های رمز مشترک/ })).toBeInTheDocument()
    );

    await user.click(screen.getByRole("button", { name: /لغو نشست‌های رمز مشترک/ }));
    expect(calls.some((c) => c.url.includes("revoke-legacy-sessions"))).toBe(false);

    await user.click(screen.getByRole("button", { name: /تأیید لغو همه نشست‌ها/ }));
    await waitFor(() =>
      expect(screen.getByText(/3 نشست فعال رمز مشترک محلی لغو شد/)).toBeInTheDocument()
    );

    const post = calls.find((c) => c.url === "/api/v1/admin/auth/revoke-legacy-sessions")!;
    expect(post.method).toBe("POST");
    expect(post.credentials).toBe("same-origin");
    expect(post.headers).toMatchObject({ Authorization: "Bearer adm-1" });
  });
});
