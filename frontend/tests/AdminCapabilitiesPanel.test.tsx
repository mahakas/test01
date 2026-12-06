import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminCapabilitiesPanel from "@/components/AdminCapabilitiesPanel";

type Cap = {
  key: string;
  title_fa: string;
  description_fa: string;
  is_enabled: boolean;
  allowed_roles: string[];
  allowed_plans: string[];
  default_route_key: string | null;
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function installCapabilitiesServer(initial: Cap[]) {
  let rows = initial.map((row) => ({ ...row }));
  const requests: Array<{ method: string; url: string; body?: unknown }> = [];

  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      const body = init.body ? JSON.parse(String(init.body)) : undefined;
      requests.push({ method, url, body });

      if (method === "GET" && url === "/api/v1/admin/capabilities") {
        return new Response(JSON.stringify({ capabilities: rows }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (method === "POST" && url === "/api/v1/admin/capabilities") {
        const created: Cap = {
          key: body.key,
          title_fa: body.title_fa,
          description_fa: body.description_fa ?? "",
          is_enabled: body.is_enabled ?? true,
          allowed_roles: body.allowed_roles ?? [],
          allowed_plans: body.allowed_plans ?? [],
          default_route_key: body.default_route_key ?? null,
        };
        rows = [...rows, created];
        return new Response(JSON.stringify(created), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (method === "PUT" && url.startsWith("/api/v1/admin/capabilities/")) {
        const key = decodeURIComponent(url.split("/").pop()!);
        rows = rows.map((row) => (row.key === key ? { ...row, ...body } : row));
        const updated = rows.find((r) => r.key === key);
        return new Response(JSON.stringify(updated), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (method === "DELETE" && url.startsWith("/api/v1/admin/capabilities/")) {
        const key = decodeURIComponent(url.split("/").pop()!);
        rows = rows.filter((row) => row.key !== key);
        return new Response(JSON.stringify({ ok: true, deleted: key }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ detail: "unhandled" }), { status: 404 });
    })
  );

  return requests;
}

describe("AdminCapabilitiesPanel", () => {
  it("never renders stale Phase 3 copy even when flashcards is disabled", async () => {
    installCapabilitiesServer([
      {
        key: "flashcards",
        title_fa: "فلش‌کارت هوشمند",
        description_fa: "مرور هوشمند",
        is_enabled: false,
        allowed_roles: [],
        allowed_plans: [],
        default_route_key: "flashcards",
      },
    ]);
    render(<AdminCapabilitiesPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByText("فلش‌کارت هوشمند")).toBeInTheDocument());
    expect(screen.queryByText(/فاز ۳/)).not.toBeInTheDocument();
    // Core capability should not expose a delete button
    expect(screen.queryByRole("button", { name: "حذف" })).not.toBeInTheDocument();
  });

  it("edits allowed_roles and allowed_plans via PUT", async () => {
    const user = userEvent.setup();
    const requests = installCapabilitiesServer([
      {
        key: "chat",
        title_fa: "معلم خصوصی",
        description_fa: "توضیح",
        is_enabled: true,
        allowed_roles: [],
        allowed_plans: [],
        default_route_key: "chat",
      },
    ]);
    render(<AdminCapabilitiesPanel authHeaders={{ Authorization: "Bearer t" }} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByText("معلم خصوصی")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "ویرایش دسترسی" }));
    await user.click(screen.getByLabelText("مدیر ارشد"));
    await user.click(screen.getByLabelText("دانش‌آموز"));
    await user.click(screen.getByLabelText("حرفه‌ای (pro)"));
    await user.click(screen.getByRole("button", { name: "ذخیره تغییرات" }));

    await waitFor(() =>
      expect(requests.some((r) => r.method === "PUT" && r.url === "/api/v1/admin/capabilities/chat")).toBe(true)
    );
    const put = requests.find((r) => r.method === "PUT")!;
    expect(put.body).toMatchObject({
      allowed_roles: ["super_admin", "student"],
      allowed_plans: ["pro"],
    });
    expect(screen.getByText(/مدیر ارشد، دانش‌آموز/)).toBeInTheDocument();
  });

  it("creates and deletes a custom capability with two-step confirmation", async () => {
    const user = userEvent.setup();
    const requests = installCapabilitiesServer([]);
    render(<AdminCapabilitiesPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByText(/هیچ قابلیتی ثبت نشده/)).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "افزودن قابلیت جدید" }));
    const form = screen.getByRole("form", { name: "فرم افزودن قابلیت جدید" });
    await user.type(within(form).getByPlaceholderText(/study_planner/), "beta_lab");
    await user.type(within(form).getByPlaceholderText(/برنامه‌ریز مطالعه/), "آزمایشگاه بتا");
    await user.click(within(form).getByLabelText("ویژه (vip)"));
    await user.click(within(form).getByRole("button", { name: "ثبت قابلیت" }));

    await waitFor(() => expect(screen.getByText("آزمایشگاه بتا")).toBeInTheDocument());
    expect(requests.find((r) => r.method === "POST")?.body).toMatchObject({
      key: "beta_lab",
      title_fa: "آزمایشگاه بتا",
      allowed_plans: ["vip"],
    });

    await user.click(screen.getByRole("button", { name: "حذف" }));
    expect(requests.some((r) => r.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "تأیید حذف" }));

    await waitFor(() =>
      expect(requests.some((r) => r.method === "DELETE" && r.url === "/api/v1/admin/capabilities/beta_lab")).toBe(true)
    );
    await waitFor(() => expect(screen.queryByText("آزمایشگاه بتا")).not.toBeInTheDocument());
  });
});
