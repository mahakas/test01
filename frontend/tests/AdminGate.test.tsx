import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import AdminGate from "@/components/AdminGate";

const navMocks = vi.hoisted(() => ({ pathname: "/admin/providers" }));
vi.mock("next/navigation", () => ({
  usePathname: () => navMocks.pathname,
}));

function mockAuthenticatedSession() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url === "/api/v1/admin/auth/session") {
        return new Response(
          JSON.stringify({ authenticated: true, legacy_login_enabled: true }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: `unhandled ${url}` }), { status: 404 });
    })
  );
}

beforeEach(() => {
  window.sessionStorage.clear();
  mockAuthenticatedSession();
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

describe("AdminGate topbar navigation", () => {
  it.each([
    { pathname: "/admin/providers", activeHref: "/admin/providers" },
    { pathname: "/admin/roles", activeHref: "/admin/roles" },
    { pathname: "/admin/observability", activeHref: "/admin/observability" },
    { pathname: "/admin/education", activeHref: "/admin/education" },
    { pathname: "/admin/education/grades", activeHref: "/admin/education" },
    { pathname: "/admin", activeHref: "/admin" },
  ])("marks only $activeHref active when pathname is $pathname", async ({ pathname, activeHref }) => {
    navMocks.pathname = pathname;
    render(
      <AdminGate title="عنوان تست" description="توضیح تست">
        {() => <div>محتوای محافظت‌شده</div>}
      </AdminGate>
    );

    await waitFor(() => expect(screen.getByText("محتوای محافظت‌شده")).toBeInTheDocument());

    const links = screen.getByRole("navigation", { name: "بخش‌های مدیریت" }).querySelectorAll("a");
    const hrefs = Array.from(links).map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual([
      "/admin",
      "/admin/education",
      "/admin/providers",
      "/admin/roles",
      "/admin/observability",
    ]);

    for (const link of links) {
      const href = link.getAttribute("href");
      if (href === activeHref) {
        expect(link).toHaveClass("active");
        expect(link).toHaveAttribute("aria-current", "page");
      } else {
        expect(link).not.toHaveClass("active");
        expect(link).not.toHaveAttribute("aria-current");
      }
    }
  });

  it("never highlights /admin/observability when visiting /admin/users/123", async () => {
    navMocks.pathname = "/admin/users/123";
    render(
      <AdminGate title="کاربر" description="جزئیات">
        {() => <div>بدنه</div>}
      </AdminGate>
    );
    await waitFor(() => expect(screen.getByText("بدنه")).toBeInTheDocument());
    const obs = screen.getByRole("link", { name: /شفافیت/ });
    expect(obs).not.toHaveClass("active");
    expect(obs).not.toHaveAttribute("aria-current");
  });
});
