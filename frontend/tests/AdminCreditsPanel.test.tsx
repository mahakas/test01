import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import AdminCreditsPanel from "@/components/AdminCreditsPanel";
import { ADMIN_NAV_CATEGORIES, ADMIN_TAB_KEYS } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";

vi.mock("@/lib/apiClient", () => ({
  ensureCsrfToken: vi.fn().mockResolvedValue("csrf-test"),
  detailToMessage: (detail: unknown, fallback: string) =>
    typeof detail === "string" ? detail : fallback,
}));

const MOCK_OVERVIEW = {
  window_days: 30,
  fx_usd_to_toman: 70000,
  conversion_rule: {
    id: 1,
    rule_code: "default",
    title: "قانون پایهٔ تبدیل AI Credit",
    credits_per_usd: 1000,
    margin_multiplier: 1.25,
    toman_per_credit: 90,
    legacy_tokens_per_credit: 10,
    min_charge_credits: 1,
    is_active: true,
    updated_by: "system",
  },
  pnl: {
    revenue_toman: 1250000,
    revenue_all_time_toman: 3500000,
    paid_transactions_count: 5,
    provider_cost_usd: 3.5,
    provider_cost_toman: 245000,
    gross_profit_toman: 1005000,
    gross_margin_pct: 80.4,
    ai_calls: 420,
    tokens_in: 1200000,
    tokens_out: 450000,
  },
  wallets: {
    total_users: 10,
    total_wallets: 8,
    migrated_users: 8,
    unmigrated_users: 2,
    total_balance_credits: 4500,
    total_reserved_credits: 0,
    lifetime_credited: 6000,
    lifetime_debited: 1500,
    ledger_entries: 95,
    reconciliation_ok: true,
    mismatch_count: 0,
  },
  by_model: [
    {
      model_name: "gpt-4o-mini",
      calls: 420,
      tokens_in: 1200000,
      tokens_out: 450000,
      cost_usd: 3.5,
      cost_toman: 245000,
    },
  ],
  by_feature: [
    {
      feature_key: "tutor_chat",
      calls: 420,
      tokens_in: 1200000,
      tokens_out: 450000,
      cost_usd: 3.5,
      cost_toman: 245000,
    },
  ],
};

function makeFetchMock() {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    if (url.startsWith("/api/v1/admin/credits/overview")) {
      return new Response(JSON.stringify(MOCK_OVERVIEW), { status: 200 });
    }
    if (url === "/api/v1/admin/credits/pricing" && method === "GET") {
      return new Response(
        JSON.stringify({
          pricing: [
            {
              id: 1,
              model_key: "default",
              provider_type: "*",
              display_name: "نرخ پیش‌فرض",
              input_usd_per_1m: 1.0,
              output_usd_per_1m: 4.0,
              audio_usd_per_min: 0.006,
              image_usd_per_unit: 0.04,
              usd_to_toman_rate: 70000,
              is_active: true,
              notes: null,
            },
            {
              id: 2,
              model_key: "gpt-4o-mini",
              provider_type: "openai",
              display_name: "GPT-4o mini",
              input_usd_per_1m: 0.15,
              output_usd_per_1m: 0.6,
              audio_usd_per_min: 0,
              image_usd_per_unit: 0,
              usd_to_toman_rate: 70000,
              is_active: true,
              notes: null,
            },
          ],
          rules: [MOCK_OVERVIEW.conversion_rule],
        }),
        { status: 200 }
      );
    }
    if (url.startsWith("/api/v1/admin/credits/wallets") && method === "GET") {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 1,
              user_id: "u-100",
              phone_number: "09121112233",
              full_name: "سارا احمدی",
              balance_credits: 300,
              reserved_credits: 0,
              lifetime_credited: 500,
              lifetime_debited: 200,
              ledger_sum: 300,
              reconciled: true,
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url.startsWith("/api/v1/admin/credits/ledger") && method === "GET") {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              id: "led-1",
              user_id: "u-100",
              entry_type: "opening_balance",
              delta_credits: 500,
              balance_after: 500,
              idempotency_key: "legacy_opening:u-100",
              feature_key: null,
              model_name: null,
              tokens_in: 0,
              tokens_out: 0,
              cost_usd: 0,
              cost_toman: 0,
              description: "مهاجرت موجودی اولیه",
              actor: "system",
              created_at: "2026-12-06T10:00:00Z",
            },
          ],
        }),
        { status: 200 }
      );
    }
    if (url === "/api/v1/admin/credits/migrate-legacy" && method === "POST") {
      return new Response(
        JSON.stringify({
          dry_run: true,
          legacy_tokens_per_credit: 10,
          total_users: 10,
          already_migrated: 8,
          migrated_with_balance: 2,
          zero_balance_marked: 0,
          total_tokens_converted: 1500,
          total_credits_granted: 150,
        }),
        { status: 200 }
      );
    }
    if (url === "/api/v1/admin/credits/pricing/gpt-4.1" && method === "PUT") {
      return new Response(JSON.stringify({ model_key: "gpt-4.1" }), { status: 200 });
    }
    if (url === "/api/v1/admin/credits/wallets/u-100/adjust" && method === "POST") {
      return new Response(
        JSON.stringify({ wallet: { user_id: "u-100", balance_credits: 450 } }),
        { status: 200 }
      );
    }
    return new Response("not found", { status: 404 });
  });
}

describe("Phase 7 — AdminCreditsPanel & tab registry", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("registers credits as the 21st admin tab synced 1:1 across nav and metadata", () => {
    const navKeys = ADMIN_NAV_CATEGORIES.flatMap((c) => c.items.map((i) => i.key));
    expect(ADMIN_TAB_KEYS).toContain("credits");
    expect(ADMIN_TAB_KEYS.length).toBeGreaterThanOrEqual(21);
    expect(new Set(navKeys)).toEqual(new Set(ADMIN_TAB_KEYS));
    expect(new Set(Object.keys(ADMIN_TAB_METADATA))).toEqual(new Set(ADMIN_TAB_KEYS));
  });

  it("loads P&L KPIs and runs dry-run legacy migration preview", async () => {
    const fetchMock = makeFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    render(<AdminCreditsPanel authHeaders={{ "X-Admin-Username": "admin" }} />);

    await waitFor(() => {
      expect(screen.getByText(/منطبق \(۰ مغایرت\)/)).toBeTruthy();
    });
    expect(screen.getByText("gpt-4o-mini")).toBeTruthy();
    expect(screen.getByText("tutor_chat")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /پیش‌نمایش مهاجرت/ }));
    await waitFor(() => {
      expect(screen.getByText(/پیش‌نمایش \(بدون تغییر\)/)).toBeTruthy();
    });
  });

  it("submits model pricing catalog upsert via PUT", async () => {
    const fetchMock = makeFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    render(<AdminCreditsPanel authHeaders={{ "X-Admin-Username": "admin" }} />);
    await waitFor(() => expect(screen.getByText(/قیمت‌گذاری مدل‌ها و نرخ تبدیل/)).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /قیمت‌گذاری مدل‌ها و نرخ تبدیل/ }));
    fireEvent.change(screen.getByPlaceholderText(/شناسه مدل/), { target: { value: "gpt-4.1" } });
    fireEvent.change(screen.getByPlaceholderText("نام نمایشی"), { target: { value: "GPT-4.1" } });
    fireEvent.click(screen.getByRole("button", { name: /ذخیره قیمت مدل/ }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/credits/pricing/gpt-4.1",
        expect.objectContaining({ method: "PUT" })
      );
    });
  });

  it("supports manual wallet adjustment and renders append-only ledger rows", async () => {
    const fetchMock = makeFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    render(<AdminCreditsPanel authHeaders={{ "X-Admin-Username": "admin" }} />);
    await waitFor(() => expect(screen.getByText(/کیف‌پول کاربران و تعدیل/)).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /کیف‌پول کاربران و تعدیل/ }));
    await waitFor(() => expect(screen.getByText("سارا احمدی")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "تعدیل" }));
    fireEvent.change(screen.getByPlaceholderText(/مقدار کردیت/), { target: { value: "150" } });
    fireEvent.change(screen.getByPlaceholderText(/دلیل/), { target: { value: "هدیه المپیاد" } });
    fireEvent.click(screen.getByRole("button", { name: /ثبت سند در دفترکل/ }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/admin/credits/wallets/u-100/adjust",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /دفترکل فقط‌افزودنی/ }));
    await waitFor(() => expect(screen.getByText("مهاجرت موجودی اولیه")).toBeTruthy());
  });
});
