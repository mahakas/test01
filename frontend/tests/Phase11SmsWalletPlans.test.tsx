import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AdminSmsWalletPanel from "@/components/AdminSmsWalletPanel";
import { ADMIN_NAV_CATEGORIES, ADMIN_TAB_KEYS } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const MOCK_OVERVIEW = {
  otp_wallet: {
    id: 1,
    owner_type: "platform",
    owner_id: "system_otp",
    title_fa: "کیف‌پول حیاتی OTP و امنیت ورود",
    bucket: "otp_critical",
    balance_units: 4990,
    reserved_units: 0,
    balance_toman: 1248500,
    low_balance_threshold_units: 500,
    critical_reserve_units: 100,
    is_low_balance: false,
    is_critical_balance: false,
    low_balance_alert_sent_at: null,
    lifetime_credited_units: 5000,
    lifetime_debited_units: 10,
    lifetime_cost_toman: 1500,
    is_active: true,
    reconciled: true,
  },
  general_wallet: {
    id: 2,
    owner_type: "platform",
    owner_id: "system_general",
    title_fa: "کیف‌پول پیامک‌های گزارش، اعلان و تبلیغاتی",
    bucket: "general",
    balance_units: 120,
    reserved_units: 0,
    balance_toman: 30000,
    low_balance_threshold_units: 300,
    critical_reserve_units: 50,
    is_low_balance: true,
    is_critical_balance: false,
    low_balance_alert_sent_at: "2026-12-06T12:00:00+00:00",
    lifetime_credited_units: 2000,
    lifetime_debited_units: 1880,
    lifetime_cost_toman: 225600,
    is_active: true,
    reconciled: true,
  },
  all_platform_reconciled: true,
  otp_isolated: true,
  user_wallets_count: 14,
  user_wallets_total_units: 840,
  deliveries_24h: 22,
  deliveries_30d_by_status: { sent: { count: 120, segments: 135, cost_toman: 19200 } },
  deliveries_30d_by_category: { otp: { count: 90, cost_toman: 13500 } },
  total_spend_30d_toman: 19200,
  alerts: [
    {
      wallet_id: 2,
      owner_id: "system_general",
      bucket: "general",
      severity: "warning",
      message_fa: "موجودی «کیف‌پول پیامک‌های گزارش، اعلان و تبلیغاتی» به 120 واحد رسیده است.",
    },
  ],
  subscribers_by_plan: { gift: 5, basic: 8, professional: 12, premium: 4, pro: 3 },
};

const MOCK_PLANS_SUMMARY = {
  official_plans: [
    {
      code: "gift",
      canonical_code: "gift",
      name: "هدیه (Gift)",
      price_toman: 0,
      duration_days: 14,
      token_quota: 20000,
      monthly_ai_credits: 2000,
      monthly_sms_quota: 5,
      is_legacy: false,
      legacy_alias_of: null,
      badge_fa: "رایگان / هدیه",
      is_active: true,
      subscriber_count: 5,
    },
    {
      code: "basic",
      canonical_code: "basic",
      name: "پایه (Basic)",
      price_toman: 490000,
      duration_days: 30,
      token_quota: 500000,
      monthly_ai_credits: 50000,
      monthly_sms_quota: 25,
      is_legacy: false,
      legacy_alias_of: null,
      badge_fa: "اقتصادی",
      is_active: true,
      subscriber_count: 8,
    },
    {
      code: "professional",
      canonical_code: "professional",
      name: "حرفه‌ای (Professional)",
      price_toman: 890000,
      duration_days: 30,
      token_quota: 1200000,
      monthly_ai_credits: 120000,
      monthly_sms_quota: 60,
      is_legacy: false,
      legacy_alias_of: null,
      badge_fa: "پیشنهاد محبوب",
      is_active: true,
      subscriber_count: 12,
    },
    {
      code: "premium",
      canonical_code: "premium",
      name: "ویژه (Premium)",
      price_toman: 1590000,
      duration_days: 30,
      token_quota: 2500000,
      monthly_ai_credits: 250000,
      monthly_sms_quota: 150,
      is_legacy: false,
      legacy_alias_of: null,
      badge_fa: "ویژه نهایی و کنکور",
      is_active: true,
      subscriber_count: 4,
    },
  ],
  legacy_plans: [],
  legacy_mapping: { trial: "gift", normal: "basic", pro: "professional", vip: "premium" },
  legacy_users_total: 3,
  trial_users_total: 2,
};

function mockFetchForSmsPanel() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method || "GET").toUpperCase();
    if (url.includes("/api/v1/admin/sms/overview")) {
      return new Response(JSON.stringify(MOCK_OVERVIEW), { status: 200 });
    }
    if (url.includes("/api/v1/admin/sms/wallets/topup") && method === "POST") {
      return new Response(
        JSON.stringify({ created: true, wallet: MOCK_OVERVIEW.otp_wallet, entry: { id: "l1" } }),
        { status: 200 }
      );
    }
    if (url.includes("/api/v1/admin/sms/wallets")) {
      return new Response(
        JSON.stringify({
          total: 2,
          items: [MOCK_OVERVIEW.otp_wallet, MOCK_OVERVIEW.general_wallet],
        }),
        { status: 200 }
      );
    }
    if (url.includes("/api/v1/admin/sms/deliveries")) {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              id: "d1",
              wallet_id: 1,
              recipient_masked: "0912***6789",
              category: "otp",
              purpose: "login",
              provider: "demo",
              provider_message_id: "demo",
              segment_count: 1,
              unit_cost_toman: 150,
              total_cost_toman: 150,
              status: "refunded",
              error_detail: "timeout",
              created_at: "2026-12-06T12:00:00Z",
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url.includes("/api/v1/admin/sms/ledger")) {
      return new Response(JSON.stringify({ total: 0, items: [] }), { status: 200 });
    }
    if (url.includes("/api/v1/admin/sms/tariffs")) {
      return new Response(
        JSON.stringify({
          categories: ["otp", "notification"],
          items: [
            {
              id: 1,
              provider: "kavenegar",
              category: "otp",
              cost_per_segment_toman: 280,
              max_chars_fa_single: 70,
              max_chars_fa_multi: 67,
              max_chars_en_single: 160,
              max_chars_en_multi: 153,
              is_active: true,
              note: "پیش‌فرض",
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url.includes("/api/v1/admin/sms/plans/summary")) {
      return new Response(JSON.stringify(MOCK_PLANS_SUMMARY), { status: 200 });
    }
    if (url.includes("/api/v1/admin/sms/plans/migrate-legacy") && method === "POST") {
      return new Response(
        JSON.stringify({
          dry_run: true,
          total_affected: 3,
          breakdown: {
            pro: { target_code: "professional", target_name: "حرفه‌ای (Professional)", count: 3, migrated: 0 },
          },
        }),
        { status: 200 }
      );
    }
    return new Response("{}", { status: 200 });
  });
}

describe("Phase 11 — SMS Wallet & 4-tier Subscription Plans", () => {
  it("registers sms as the 25th admin tab synced 1:1 across nav and metadata", () => {
    const navKeys = ADMIN_NAV_CATEGORIES.flatMap((c) => c.items.map((i) => i.key));
    expect(ADMIN_TAB_KEYS).toContain("sms");
    expect(ADMIN_TAB_KEYS).toContain("parent_school");
    expect(ADMIN_TAB_KEYS).toHaveLength(26);
    expect(new Set(navKeys)).toEqual(new Set(ADMIN_TAB_KEYS));
    expect(new Set(Object.keys(ADMIN_TAB_METADATA))).toEqual(new Set(ADMIN_TAB_KEYS));
  });

  it("renders separated OTP and general SMS pool gauges with low-balance warning banner", async () => {
    mockFetchForSmsPanel();
    render(<AdminSmsWalletPanel authHeaders={{ "X-Admin-Token": "tok" }} onUnauthorized={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText(/استخر حیاتی OTP/)).toBeInTheDocument();
      expect(screen.getByText(/استخر عمومی و تبلیغاتی/)).toBeInTheDocument();
    });
    expect(screen.getByRole("alert")).toHaveTextContent(/120 واحد/);
  });

  it("submits wallet top-up and switches to deliveries log showing refunded entry", async () => {
    const spy = mockFetchForSmsPanel();
    render(<AdminSmsWalletPanel authHeaders={{ "X-Admin-Token": "tok" }} onUnauthorized={vi.fn()} />);

    await waitFor(() => expect(screen.getByText(/استخر حیاتی OTP/)).toBeInTheDocument());
    fireEvent.click(screen.getByText("ثبت در دفترکل"));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith(
        "/api/v1/admin/sms/wallets/topup",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByText(/گزارش تحویل/));
    await waitFor(() => {
      expect(screen.getByText("0912***6789")).toBeInTheDocument();
      expect(screen.getAllByText("بازگشت وجه").length).toBeGreaterThanOrEqual(1);
    });
  });

  it("displays the 4 official Blueprint tiers and runs legacy plan migration dry-run", async () => {
    mockFetchForSmsPanel();
    render(<AdminSmsWalletPanel authHeaders={{ "X-Admin-Token": "tok" }} onUnauthorized={vi.fn()} />);

    await waitFor(() => expect(screen.getByText(/بسته‌های ۴گانه و مهاجرت/)).toBeInTheDocument());
    fireEvent.click(screen.getByText(/بسته‌های ۴گانه و مهاجرت/));

    await waitFor(() => {
      expect(screen.getByText("هدیه (Gift)")).toBeInTheDocument();
      expect(screen.getByText("پایه (Basic)")).toBeInTheDocument();
      expect(screen.getByText("حرفه‌ای (Professional)")).toBeInTheDocument();
      expect(screen.getByText("ویژه (Premium)")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText(/پیش‌نمایش مهاجرت/));
    await waitFor(() => {
      expect(screen.getByText(/نتیجه پیش‌نمایش/)).toBeInTheDocument();
      expect(screen.getByText(/منتقل‌شده/)).toBeInTheDocument();
    });
  });
});
