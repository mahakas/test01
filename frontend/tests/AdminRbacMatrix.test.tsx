import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminRbacMatrixSection from "@/components/AdminRbacMatrixSection";

afterEach(() => {
  vi.unstubAllGlobals();
});

const MATRIX_BASE = {
  roles: [
    { code: "moderator", title_fa: "ناظر", description_fa: "", rank: 40, is_system: true, is_locked: false },
    { code: "super_admin", title_fa: "مدیر ارشد", description_fa: "", rank: 60, is_system: true, is_locked: true },
  ],
  permissions: [
    { key: "admin.users.read", category: "users", title_fa: "مشاهده کاربران", description_fa: "", sort_order: 1 },
    { key: "admin.audit.read", category: "security", title_fa: "مشاهده لاگ ممیزی", description_fa: "", sort_order: 2 },
    { key: "admin.rbac.manage", category: "security", title_fa: "ویرایش RBAC", description_fa: "", sort_order: 3 },
  ],
  matrix: {
    moderator: ["admin.users.read"],
    super_admin: ["admin.users.read", "admin.audit.read", "admin.rbac.manage"],
  },
};

describe("AdminRbacMatrixSection", () => {
  it("renders read-only mode with clear notice for non-super_admin", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            ...MATRIX_BASE,
            actor: { role: "admin", rank: 50, legacy: false, can_edit: false },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    render(<AdminRbacMatrixSection authHeaders={{}} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByText(/حالت خواندنی/)).toBeInTheDocument());
    expect(screen.getByLabelText("مشاهده لاگ ممیزی — ناظر")).toBeDisabled();
    expect(screen.queryByRole("button", { name: /ذخیره ناظر/ })).not.toBeInTheDocument();
  });

  it("allows super_admin to toggle a permission and save with X-Reauth-Password", async () => {
    const user = userEvent.setup();
    let capturedPut: { url: string; headers?: HeadersInit; body?: unknown } | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit = {}) => {
        if ((init.method ?? "GET") === "GET") {
          return new Response(
            JSON.stringify({
              ...MATRIX_BASE,
              actor: { role: "super_admin", rank: 60, legacy: false, can_edit: true },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        capturedPut = {
          url,
          headers: init.headers,
          body: init.body ? JSON.parse(String(init.body)) : undefined,
        };
        return new Response(
          JSON.stringify({
            role: "moderator",
            permissions: ["admin.users.read", "admin.audit.read"],
            added: ["admin.audit.read"],
            removed: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      })
    );

    render(<AdminRbacMatrixSection authHeaders={{ Authorization: "Bearer sa" }} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByLabelText("مشاهده لاگ ممیزی — ناظر")).not.toBeDisabled());

    // Locked super_admin and exclusive admin.rbac.manage for moderator stay disabled
    expect(screen.getByLabelText("مشاهده کاربران — مدیر ارشد")).toBeDisabled();
    expect(screen.getByLabelText("ویرایش RBAC — ناظر")).toBeDisabled();

    await user.click(screen.getByLabelText("مشاهده لاگ ممیزی — ناظر"));
    await user.type(screen.getByPlaceholderText("X-Reauth-Password"), "SuperPass123!");
    await user.click(screen.getByRole("button", { name: /ذخیره ناظر/ }));

    await waitFor(() =>
      expect(screen.getByText(/مجوزهای نقش «ناظر» ذخیره و در لاگ ممیزی ثبت شد/)).toBeInTheDocument()
    );
    expect(capturedPut).toMatchObject({
      url: "/api/v1/admin/roles/moderator/permissions",
      headers: expect.objectContaining({
        Authorization: "Bearer sa",
        "X-Reauth-Password": "SuperPass123!",
      }),
      body: { permissions: ["admin.users.read", "admin.audit.read"] },
    });
  });
});
