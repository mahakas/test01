import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminEducationIndex from "@/components/AdminEducationIndex";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/education",
}));

beforeEach(() => {
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

describe("AdminEducationIndex", () => {
  it("does NOT fetch catalog/overview before admin authentication succeeds", async () => {
    const overviewSpy = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/admin/auth/session") {
          return new Response(
            JSON.stringify({ authenticated: false, legacy_login_enabled: true }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url === "/api/v1/admin/catalog/overview") {
          overviewSpy();
        }
        return new Response(JSON.stringify({ detail: "unhandled" }), { status: 404 });
      })
    );

    render(<AdminEducationIndex />);
    await waitFor(() => expect(screen.getByText("ورود به پنل مدیریت")).toBeInTheDocument());
    expect(overviewSpy).not.toHaveBeenCalled();
  });

  it("sends bearer/admin authHeaders + same-origin credentials and displays counts", async () => {
    window.sessionStorage.setItem("iran_tutor_admin_token", "tok-secret-1");
    let capturedInit: RequestInit | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/v1/admin/auth/session") {
          const auth = (init?.headers as Record<string, string> | undefined)?.Authorization;
          return new Response(
            JSON.stringify({
              authenticated: auth === "Bearer tok-secret-1",
              auth_method: auth === "Bearer tok-secret-1" ? "shared_password" : null,
              legacy_login_enabled: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url === "/api/v1/admin/catalog/overview") {
          capturedInit = init;
          return new Response(
            JSON.stringify({ counts: { cycles: 4, grades: 12 } }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(JSON.stringify({ detail: "unhandled" }), { status: 404 });
      })
    );

    render(<AdminEducationIndex />);
    await waitFor(() => expect(screen.getByText("12 رکورد")).toBeInTheDocument());
    expect(screen.getByText("4 رکورد")).toBeInTheDocument();
    expect(capturedInit?.credentials).toBe("same-origin");
    expect(capturedInit?.cache).toBe("no-store");
    expect(capturedInit?.headers).toMatchObject({
      Authorization: "Bearer tok-secret-1",
      "X-Admin-Token": "tok-secret-1",
    });
  });

  it("shows an error notice and allows manual retry when overview fails", async () => {
    const user = userEvent.setup();
    let overviewCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/admin/auth/session") {
          return new Response(JSON.stringify({ authenticated: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url === "/api/v1/admin/catalog/overview") {
          overviewCalls += 1;
          if (overviewCalls === 1) {
            return new Response(JSON.stringify({ detail: "boom" }), { status: 500 });
          }
          return new Response(JSON.stringify({ counts: { grades: 12 } }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(<AdminEducationIndex />);
    await waitFor(() =>
      expect(screen.getByText(/دریافت شمارندهٔ ماژول‌های کاتالوگ ناموفق بود/)).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: /بروزرسانی آمار/ }));
    await waitFor(() => expect(screen.getByText("12 رکورد")).toBeInTheDocument());
  });
});
