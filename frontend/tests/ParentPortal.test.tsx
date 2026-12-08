import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import ParentPortalPage from "@/app/app/parent/page";
import { DEFAULT_PREFERENCES } from "@/lib/preferences";

const mockUseAppContext = vi.fn();

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => mockUseAppContext(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/app/parent",
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
    back: vi.fn(),
    prefetch: vi.fn(),
  }),
}));

afterEach(() => {
  vi.clearAllMocks();
});

describe("ParentPortalPage (/parent)", () => {
  it("prompts logged-out visitors to sign in", () => {
    mockUseAppContext.mockReturnValue({
      user: null,
      token: null,
      preferences: DEFAULT_PREFERENCES,
      authReady: true,
      authFetch: vi.fn(),
      openLoginModal: vi.fn(),
      requestLogout: vi.fn(),
    });
    render(<ParentPortalPage />);
    expect(screen.getByRole("button", { name: /ورود به پنل والدین/ })).toBeInTheDocument();
  });

  it("blocks student role with an honest notice and link home", () => {
    mockUseAppContext.mockReturnValue({
      user: { id: "s1", role: "student", full_name: "علی" },
      token: null,
      preferences: DEFAULT_PREFERENCES,
      authReady: true,
      authFetch: vi.fn(),
      openLoginModal: vi.fn(),
      requestLogout: vi.fn(),
    });
    render(<ParentPortalPage />);
    expect(screen.getByRole("alert")).toHaveTextContent(/والد \/ ولی/);
    expect(screen.getByRole("link", { name: /بازگشت به فضای مطالعه/ })).toHaveAttribute("href", "/app");
  });

  it("loads /api/v1/parent/me for a guardian account and shows honest linking status", async () => {
    const authFetch = vi.fn(async () =>
      new Response(
        JSON.stringify({
          user: {
            id: "g1",
            full_name: "مریم احمدی",
            first_name: "مریم",
            last_name: "احمدی",
            phone_number: "09121112201",
            email: null,
            role: "guardian",
            is_active: true,
            created_at: "2026-12-06T00:00:00Z",
          },
          permissions: ["account.self", "parent.portal"],
          linked_students: [],
          linking: {
            enabled: false,
            status: "pending_milestone",
            message_fa: "اتصال تأییدشدهٔ دانش‌آموز در مرحلهٔ اختصاصی فعال خواهد شد.",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    mockUseAppContext.mockReturnValue({
      user: { id: "g1", role: "guardian", full_name: "مریم احمدی" },
      token: null,
      preferences: DEFAULT_PREFERENCES,
      authReady: true,
      authFetch,
      openLoginModal: vi.fn(),
      requestLogout: vi.fn(),
    });

    render(<ParentPortalPage />);
    await waitFor(() => expect(screen.getByText("مریم احمدی")).toBeInTheDocument());
    expect(authFetch).toHaveBeenCalledWith("/api/v1/parent/me", { method: "GET" });
    expect(screen.getByText(/اتصال تأییدشدهٔ دانش‌آموز/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /ویرایش پروفایل و رمز عبور/ })).toHaveAttribute(
      "href",
      "/app/account/profile"
    );
  });
});
