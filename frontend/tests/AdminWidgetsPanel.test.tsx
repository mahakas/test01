import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminWidgetsPanel from "@/components/AdminWidgetsPanel";
import type { AdminWidgetsPayload } from "@/lib/dashboardWidgets";

vi.mock("@/lib/apiClient", async (orig) => {
  const actual = (await orig()) as Record<string, unknown>;
  return {
    ...actual,
    ensureCsrfToken: async () => "adm-csrf",
  };
});

function samplePayload(): AdminWidgetsPayload {
  return {
    known_roles: ["student", "teacher", "guardian", "admin"],
    known_plans: [
      { code: "trial", name: "آزمایشی (trial)" },
      { code: "pro", name: "طلایی" },
    ],
    capabilities: [
      { key: "flashcards", title_fa: "فلش‌کارت هوشمند", is_enabled: true },
      { key: "audio_podcast", title_fa: "پادکست آموزشی", is_enabled: false },
    ],
    preview: null,
    widgets: [
      {
        key: "my_books",
        title_fa: "کتاب‌های درسی من",
        title_en: "My books",
        description_fa: "فهرست کتاب‌های آمادهٔ مطالعه.",
        icon: "BookOpen",
        category: "curriculum",
        required_capability: null,
        required_capability_enabled: null,
        is_enabled: true,
        is_pinned: false,
        default_column: 1,
        default_span: 1,
        default_order: 40,
        allowed_roles: [],
        allowed_plans: [],
        role_overrides: [],
        updated_at: "2026-12-06T12:00:00Z",
      },
      {
        key: "due_flashcards",
        title_fa: "فلش‌کارت‌های موعددار",
        title_en: "Due flashcards",
        description_fa: "مرور SM-2.",
        icon: "Layers",
        category: "practice",
        required_capability: "flashcards",
        required_capability_enabled: true,
        is_enabled: true,
        is_pinned: false,
        default_column: 3,
        default_span: 1,
        default_order: 60,
        allowed_roles: ["student"],
        allowed_plans: [],
        role_overrides: [],
        updated_at: "2026-12-06T12:00:00Z",
      },
    ],
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AdminWidgetsPanel (T3.4)", () => {
  it("loads widgets, toggles status/order/pin, saves via PUT and renders role preview", async () => {
    const user = userEvent.setup();
    const putBodies: Array<Record<string, unknown>> = [];
    const data = samplePayload();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        if (method === "GET" && url === "/api/v1/admin/widgets") {
          return new Response(JSON.stringify(data), { status: 200 });
        }
        if (method === "GET" && url.startsWith("/api/v1/admin/widgets?preview_role=")) {
          return new Response(
            JSON.stringify({
              ...data,
              preview: [
                {
                  key: "my_books",
                  title_fa: "کتاب‌های درسی من",
                  visible: false,
                  hidden_reason: "disabled_globally",
                  is_pinned: true,
                  column: 2,
                  span: 1,
                  order: 15,
                },
              ],
            }),
            { status: 200 }
          );
        }
        if (method === "PUT" && url === "/api/v1/admin/widgets/my_books") {
          const parsed = JSON.parse(String(init?.body)) as Record<string, unknown>;
          putBodies.push(parsed);
          return new Response(
            JSON.stringify({
              widget: { ...data.widgets[0], ...parsed },
            }),
            { status: 200 }
          );
        }
        return new Response("{}", { status: 404 });
      })
    );

    render(<AdminWidgetsPanel authHeaders={{ Authorization: "Bearer adm" }} onUnauthorized={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("کتاب‌های درسی من")).toBeInTheDocument());

    // Disable & pin my_books, change column to 2 and order to 15
    await user.click(screen.getByLabelText("فعال‌بودن کتاب‌های درسی من"));
    await user.click(screen.getByLabelText("قفل‌بودن کتاب‌های درسی من"));
    await user.selectOptions(screen.getByLabelText("ستون پیش‌فرض کتاب‌های درسی من"), "2");
    const orderInput = screen.getByLabelText("ترتیب کتاب‌های درسی من");
    await user.clear(orderInput);
    await user.type(orderInput, "15");

    await user.click(screen.getByRole("button", { name: "ذخیرهٔ کتاب‌های درسی من" }));

    await waitFor(() => {
      expect(screen.getByText(/تغییرات ذخیره و در گزارش ممیزی ثبت شد/)).toBeInTheDocument();
    });
    expect(putBodies).toHaveLength(1);
    expect(putBodies[0]).toMatchObject({
      is_enabled: false,
      is_pinned: true,
      default_column: 2,
      default_order: 15,
    });

    // Role preview
    await user.click(screen.getByRole("button", { name: /پیش‌نمایش نقش/ }));
    await waitFor(() => {
      expect(screen.getByText(/مخفی \(غیرفعال سراسری\)/)).toBeInTheDocument();
    });
  });

  it("calls onUnauthorized on 401 and displays inline server errors on failed PUT", async () => {
    const user = userEvent.setup();
    const onUnauthorized = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if ((init?.method ?? "GET") === "GET") {
          return new Response(JSON.stringify(samplePayload()), { status: 200 });
        }
        if (url === "/api/v1/admin/widgets/my_books") {
          return new Response(JSON.stringify({ detail: "خطای اعتبارسنجی سرور" }), { status: 422 });
        }
        return new Response("{}", { status: 401 });
      })
    );

    render(<AdminWidgetsPanel authHeaders={{}} onUnauthorized={onUnauthorized} />);
    await waitFor(() => expect(screen.getByText("کتاب‌های درسی من")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "ذخیرهٔ کتاب‌های درسی من" }));
    await waitFor(() => expect(screen.getByText("خطای اعتبارسنجی سرور")).toBeInTheDocument());
    expect(onUnauthorized).not.toHaveBeenCalled();

    cleanup();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 401 })));
    render(<AdminWidgetsPanel authHeaders={{}} onUnauthorized={onUnauthorized} />);
    await waitFor(() => expect(onUnauthorized).toHaveBeenCalledTimes(1));
  });
});
