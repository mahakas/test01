import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import AdminRolesQuotasPanel from "@/components/AdminRolesQuotasPanel";

const SUPER_ADMIN = { id: "owner-1", full_name: "مالک", role: "super_admin", is_active: true };
const STUDENT = { id: "student-1", full_name: "دانش‌آموز", role: "student", is_active: true };

describe("AdminRolesQuotasPanel role controls", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/admin/quotas")) {
        return new Response(JSON.stringify({
          policy: { daily_tokens: 1, monthly_tokens: 1, daily_requests: 1, requests_per_minute: 1 },
          defaults: { daily_tokens: 1, monthly_tokens: 1, daily_requests: 1, requests_per_minute: 1 },
          feature_overrides: {},
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ users: [SUPER_ADMIN, STUDENT] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }));
  });

  it("shows super_admin as مدیر ارشد and prevents changing the protected owner's role", async () => {
    render(<AdminRolesQuotasPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await screen.findByText("مالک");

    const ownerRow = screen.getByText("مالک").closest("tr");
    expect(ownerRow).not.toBeNull();
    const roleSelect = within(ownerRow as HTMLElement).getByRole("combobox");
    expect(within(roleSelect).getByRole("option", { name: "مدیر ارشد" })).toBeInTheDocument();
    expect(roleSelect).toHaveValue("super_admin");
    expect(roleSelect).toBeDisabled();

    const studentRow = screen.getByText("دانش‌آموز", { selector: "b" }).closest("tr");
    expect(studentRow).not.toBeNull();
    const studentRoleSelect = within(studentRow as HTMLElement).getByRole("combobox");
    expect(studentRoleSelect).toHaveValue("student");
    expect(studentRoleSelect).not.toBeDisabled();
    expect(within(studentRoleSelect).queryByRole("option", { name: "ولی" })).not.toBeInTheDocument();
    expect(within(studentRoleSelect).queryByRole("option", { name: "مدیر ارشد" })).not.toBeInTheDocument();

    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });
});
