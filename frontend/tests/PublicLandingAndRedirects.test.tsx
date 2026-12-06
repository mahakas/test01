import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PublicLandingPage from "@/components/PublicLandingPage";
import nextConfig from "@/next.config";
import { LEGACY_USER_ROUTE_REDIRECTS } from "@/lib/appRoutes";
import { DEFAULT_PREFERENCES } from "@/lib/preferences";
import type { StudentUser } from "@/lib/types";

const routerReplace = vi.fn();
const openLoginModal = vi.fn();

let mockUser: StudentUser | null = null;

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: routerReplace,
    refresh: vi.fn(),
  }),
  usePathname: () => "/",
}));

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({
    user: mockUser,
    authReady: true,
    preferences: DEFAULT_PREFERENCES,
    openLoginModal,
  }),
}));

describe("PublicLandingPage & /app/* route separation (T2.1)", () => {
  beforeEach(() => {
    mockUser = null;
    routerReplace.mockReset();
    openLoginModal.mockReset();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/plans") {
          return new Response(
            JSON.stringify({
              plans: [
                {
                  id: 1,
                  code: "normal",
                  name: "پلن اقتصادی",
                  description: "مناسب مطالعهٔ روزانه",
                  price_toman: 99000,
                  token_quota: 250000,
                  storage_quota_bytes: 104857600,
                  duration_days: 30,
                  effective_toman_per_1k: 396,
                  is_active: true,
                },
                {
                  id: 2,
                  code: "pro",
                  name: "پلن حرفه‌ای",
                  description: "مناسب آزمون و کنکور",
                  price_toman: 199000,
                  token_quota: 700000,
                  storage_quota_bytes: 524288000,
                  duration_days: 30,
                  effective_toman_per_1k: 284,
                  is_active: true,
                },
              ],
              starter_tokens: 15000,
              starter_duration_days: 7,
              token_price_per_1k_toman: 1000,
              payment_mode: "demo",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("{}", { status: 404 });
      })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("loads live plans from GET /api/v1/plans and wires CTAs to /app and login modal", async () => {
    const user = userEvent.setup();
    render(<PublicLandingPage />);

    await waitFor(() => {
      expect(screen.getByText("پلن اقتصادی")).toBeInTheDocument();
      expect(screen.getByText("پلن حرفه‌ای")).toBeInTheDocument();
    });

    const startLink = screen.getByRole("link", { name: /شروع مطالعه در درسیار/ });
    expect(startLink.getAttribute("href")).toBe("/app");

    const planLinks = screen.getAllByRole("link", { name: /انتخاب این پلن/ });
    expect(planLinks[0].getAttribute("href")).toBe("/app/account/upgrade?plan=normal");
    expect(planLinks[1].getAttribute("href")).toBe("/app/account/upgrade?plan=pro");

    await user.click(screen.getByRole("button", { name: /ورود \/ ثبت‌نام/ }));
    expect(openLoginModal).toHaveBeenCalledTimes(1);
  });

  it("points authenticated guardians to /app/parent", async () => {
    mockUser = {
      id: "g-1",
      phone_number: "09120000001",
      role: "guardian",
      full_name: "ولی نمونه",
      plan_code: "trial",
      plan_title: "هدیه ثبت‌نام",
      tokens_total: 1000,
      tokens_remaining: 1000,
      tokens_used_total: 0,
      storage_quota_bytes: 1024,
      storage_used_bytes: 0,
      is_active: true,
    } as unknown as StudentUser;

    render(<PublicLandingPage />);

    await waitFor(() => {
      expect(screen.getByText("پلن اقتصادی")).toBeInTheDocument();
    });

    const cta = screen.getByRole("link", { name: /ورود به پنل ولی/ });
    expect(cta.getAttribute("href")).toBe("/app/parent");
  });

  it("exposes Next.js redirects for every legacy root user-panel route to /app/*", async () => {
    expect(typeof nextConfig.redirects).toBe("function");
    const rules = await nextConfig.redirects!();
    expect(rules).toEqual(LEGACY_USER_ROUTE_REDIRECTS);

    const bySource = new Map(rules.map((r) => [r.source, r.destination]));
    for (const [src, dst] of [
      ["/flashcards", "/app/flashcards"],
      ["/study/:bookId", "/app/study/:bookId"],
      ["/mastery", "/app/mastery"],
      ["/podcast", "/app/podcast"],
      ["/notebook", "/app/notebook"],
      ["/living-book", "/app/living-book"],
      ["/deep-solve", "/app/deep-solve"],
      ["/mistakes", "/app/mistakes"],
      ["/progress", "/app/progress"],
      ["/analytics", "/app/analytics"],
      ["/parent", "/app/parent"],
      ["/parent/:path*", "/app/parent/:path*"],
      ["/account", "/app/account"],
      ["/account/:path*", "/app/account/:path*"],
    ]) {
      expect(bySource.get(src)).toBe(dst);
    }
  });
});
