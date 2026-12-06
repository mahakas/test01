import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminProvidersPanel from "@/components/AdminProvidersPanel";

const fetchMock = vi.hoisted(() => vi.fn());

const provider = {
  id: 41,
  name: "Provider Alpha",
  provider_type: "openai_compatible",
  base_url: "https://example.invalid/v1",
  capabilities: ["chat"],
  is_active: true,
  has_api_key: true,
  api_key_masked: "••••7890",
  last_test_status: null,
  last_test_latency_ms: null,
  last_test_at: null,
};

const providerList = {
  providers: [provider],
  provider_types: ["openai_compatible"],
  capabilities: ["chat", "vision"],
  media_generation: { provider_calls_made: false, actions: [] },
};

const localBge = {
  backend_enabled: true,
  ready: true,
  model_id: "BAAI/bge-m3",
  dimension: 1024,
  checks: {
    python_executable: true,
    sentence_transformers: true,
    cached_model: true,
    expected_profile: true,
  },
  issues: [],
  provider_calls_made: false,
  model_loaded: false,
  network_used: false,
};

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function updateBody() {
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit?][];
  const call = calls.find(
    (entry) => entry[0] === "/api/v1/admin/providers/41" && entry[1]?.method === "PUT",
  );
  expect(call).toBeTruthy();
  return JSON.parse(String(call?.[1]?.body));
}

function expectNoAutomaticProviderCalls() {
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit?][];
  const paths = calls.map((entry) => String(entry[0]));
  expect(paths.some((path) => /\/providers\/41\/(test|models)$/.test(path))).toBe(false);
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
    const path = String(url);
    if (path === "/api/v1/admin/providers/local-bge-readiness") return jsonResponse(localBge);
    if (path === "/api/v1/admin/providers" && (!init.method || init.method === "GET")) return jsonResponse(providerList);
    if (path === "/api/v1/admin/routes") {
      return jsonResponse({ routes: [], providers: [], feature_keys: [] });
    }
    if (path === "/api/v1/admin/providers/41" && init.method === "PUT") {
      return jsonResponse({ provider });
    }
    return jsonResponse({ detail: "unexpected request" }, 404);
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function openEditForm() {
  await screen.findByText(/BGE.*محلی آماده است/);
  await userEvent.click(screen.getByRole("button", { name: "ویرایش Provider Alpha" }));
  expect(screen.getByRole("heading", { name: "ویرایش ارائه‌دهنده" })).toBeInTheDocument();
}

describe("AdminProvidersPanel provider lifecycle", () => {
  it("rotates a key and edits provider metadata without probing on page load or save", async () => {
    const user = userEvent.setup();
    render(<AdminProvidersPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await openEditForm();

    await user.clear(screen.getByRole("textbox", { name: "نام نمایشی ارائه‌دهنده" }));
    await user.type(screen.getByRole("textbox", { name: "نام نمایشی ارائه‌دهنده" }), "Provider Beta");
    await user.type(screen.getByLabelText("کلید API جدید"), "sk-owner-entered-rotation");
    await user.click(screen.getByRole("button", { name: "ذخیرهٔ تغییرات" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/providers/41",
      expect.objectContaining({ method: "PUT" }),
    ));
    const body = updateBody();
    expect(body.name).toBe("Provider Beta");
    expect(body.api_key).toBe("sk-owner-entered-rotation");
    expect(body.clear_api_key).toBe(false);
    expect(body.base_url).toBe("https://example.invalid/v1");
    expectNoAutomaticProviderCalls();
  });

  it("keeps the stored key when the edit key field is blank", async () => {
    const user = userEvent.setup();
    render(<AdminProvidersPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await openEditForm();
    await user.click(screen.getByRole("button", { name: "ذخیرهٔ تغییرات" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/providers/41",
      expect.objectContaining({ method: "PUT" }),
    ));
    const body = updateBody();
    expect(body.api_key).toBeNull();
    expect(body.clear_api_key).toBe(false);
    expectNoAutomaticProviderCalls();
  });

  it("clears a stored key only after the explicit clear-key choice", async () => {
    const user = userEvent.setup();
    render(<AdminProvidersPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await openEditForm();

    const clearBox = screen.getByRole("checkbox", { name: /حذف کلید ذخیره‌شده/ });
    await user.click(clearBox);
    expect(screen.getByLabelText("کلید API جدید")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "ذخیرهٔ تغییرات" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/providers/41",
      expect.objectContaining({ method: "PUT" }),
    ));
    const body = updateBody();
    expect(body.api_key).toBeNull();
    expect(body.clear_api_key).toBe(true);
    expectNoAutomaticProviderCalls();
  });

  it("renders circuit breaker state, resets an open breaker, and exposes podcast routing keys", async () => {
    const user = userEvent.setup();
    let breakerState: "open" | "closed" = "open";
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      const path = String(url);
      if (path === "/api/v1/auth/csrf") return jsonResponse({ csrf_token: "tok-1" });
      if (path === "/api/v1/admin/providers/local-bge-readiness") return jsonResponse(localBge);
      if (path === "/api/v1/admin/providers" && (!init.method || init.method === "GET")) {
        return jsonResponse({
          ...providerList,
          circuit_breakers: {
            enabled: true,
            backend: "memory",
            failure_threshold: 3,
            cooldown_seconds: 60,
            half_open_max_calls: 1,
            open_count: breakerState === "open" ? 1 : 0,
            half_open_count: 0,
            by_provider_id: {
              "41": {
                provider_id: 41,
                provider_key: "provider:41",
                state: breakerState,
                consecutive_failures: breakerState === "open" ? 3 : 0,
                failure_threshold: 3,
                total_failures: 3,
                total_opened: 1,
                retry_after_seconds: breakerState === "open" ? 42 : 0,
                cooldown_seconds: 60,
                last_error: breakerState === "open" ? "ConnectTimeout" : null,
                half_open_in_flight: 0,
              },
            },
          },
        });
      }
      if (path === "/api/v1/admin/providers/41/circuit-breaker/reset" && init.method === "POST") {
        breakerState = "closed";
        return jsonResponse({ ok: true, circuit_breaker: { state: "closed" } });
      }
      if (path === "/api/v1/admin/routes") {
        return jsonResponse({
          routes: [],
          providers: [{ id: 41, name: "Provider Alpha", is_active: true, capabilities: ["chat", "tts"] }],
          feature_keys: [
            { key: "audio_podcast_script", label_fa: "اسکریپت پادکست آموزشی" },
            { key: "audio_podcast_tts", label_fa: "تولید صدای پادکست (TTS)" },
          ],
        });
      }
      return jsonResponse({ detail: "unexpected request" }, 404);
    });

    render(<AdminProvidersPanel authHeaders={{ Authorization: "Bearer x" }} onUnauthorized={vi.fn()} />);

    expect(await screen.findByText(/باز \(42ث\)/)).toBeInTheDocument();
    expect(screen.getByText("اسکریپت پادکست آموزشی")).toBeInTheDocument();
    expect(screen.getByText("تولید صدای پادکست (TTS)")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /بازنشانی مدار/ }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/providers/41/circuit-breaker/reset",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    expect(await screen.findByText(/بسته \(سالم\)/)).toBeInTheDocument();
    expectNoAutomaticProviderCalls();
  });
});
