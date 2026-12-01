import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminFeedbackPanel from "@/components/AdminFeedbackPanel";
import { ADMIN_NAV_CATEGORIES, ADMIN_TAB_KEYS, parseAdminTabParam } from "@/components/AdminSideNav";
import { ADMIN_TAB_METADATA } from "@/components/adminTabMetadata";

type Handler = (init: RequestInit, url: string) => unknown;

function installFetch(handlers: Record<string, Handler>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      calls.push(`${method} ${url}`);
      const handler = handlers[`${method} ${url.split("?")[0]}`];
      if (!handler) {
        return new Response(JSON.stringify({ detail: `unhandled ${url}` }), { status: 404 });
      }
      const result = handler(init, url);
      if (result instanceof Response) return result;
      return new Response(JSON.stringify(result), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    })
  );
  return calls;
}

function setUrl(path: string) {
  window.history.replaceState(null, "", path);
}

const EMPTY_SUMMARY = {
  days: 7,
  totals: { up: 0, down: 0, open: 0, closed: 0, satisfaction: null },
  by_reason: {},
};

const ONE_ITEM = {
  total: 1,
  limit: 10,
  offset: 0,
  items: [
    {
      id: "fb-1",
      user_id: "u-1",
      audit_id: "audit-1",
      chat_session_id: null,
      feature_key: "chat",
      mode: "tutor",
      verdict: "down" as const,
      reason: "wrong_answer",
      note: "اشتباه بود",
      answer_preview: "پاسخ نمونه",
      review_status: "open" as const,
      reviewed_by: null,
      reviewed_at: null,
      admin_note: null,
      created_at: "2026-12-01T10:00:00+00:00",
      model_name: "gpt-test",
      rag_hit_count: 2,
      audit_status: "success",
      audit_flag_reason: null,
    },
  ],
};

beforeEach(() => {
  setUrl("/admin?tab=feedback");
});

afterEach(() => {
  vi.unstubAllGlobals();
  setUrl("/admin");
});

describe("feedback tab registration", () => {
  it("is a first-class admin tab with a reachable nav entry and heading copy", () => {
    expect(ADMIN_TAB_KEYS).toContain("feedback");
    expect(parseAdminTabParam("feedback")).toBe("feedback");
    const items = ADMIN_NAV_CATEGORIES.flatMap((category) => category.items);
    const entry = items.find((item) => item.key === "feedback");
    expect(entry?.label).toBe("بازخورد پاسخ‌ها");
    expect(ADMIN_TAB_METADATA.feedback.title).toContain("بازخورد");
  });
});

describe("AdminFeedbackPanel", () => {
  it("loads the queue and renders a vote with its reason and review actions", async () => {
    const calls = installFetch({
      "GET /api/v1/admin/feedback": () => ONE_ITEM,
      "GET /api/v1/admin/feedback/summary": () => ({
        ...EMPTY_SUMMARY,
        totals: { up: 3, down: 1, open: 1, closed: 0, satisfaction: 0.75 },
        by_reason: { wrong_answer: 1 },
      }),
    });

    render(<AdminFeedbackPanel authHeaders={{}} onUnauthorized={vi.fn()} days={7} />);

    await waitFor(() => expect(calls.some((c) => c.startsWith("GET /api/v1/admin/feedback?"))).toBe(true));
    expect(await screen.findByText("پاسخ نادرست")).toBeInTheDocument();
    expect(screen.getByText("«اشتباه بود»")).toBeInTheDocument();
    expect(screen.getByText("باز", { selector: "span.admin-status" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /بستن/ })).toBeInTheDocument();
    // satisfaction card renders the derived percentage
    expect(screen.getByText("۷۵٪")).toBeInTheDocument();
    // the summary call keeps the shared range
    expect(calls.some((c) => c.includes("/feedback/summary?days=7"))).toBe(true);
  });

  it("filters by verdict and mirrors the choice into the URL", async () => {
    const user = userEvent.setup();
    const calls = installFetch({
      "GET /api/v1/admin/feedback": () => ({ total: 0, limit: 10, offset: 0, items: [] }),
      "GET /api/v1/admin/feedback/summary": () => EMPTY_SUMMARY,
    });

    render(<AdminFeedbackPanel authHeaders={{}} onUnauthorized={vi.fn()} days={7} />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));

    await user.selectOptions(screen.getByLabelText("نوع رأی"), "down");
    await waitFor(() => expect(calls.some((c) => c.includes("verdict=down"))).toBe(true));
    await waitFor(() => expect(window.location.search).toContain("feedback=down"));

    expect(await screen.findByText("بازخوردی با این فیلترها ثبت نشده است")).toBeInTheDocument();
  });

  it("closes a reviewed vote through the PATCH endpoint and reloads the queue", async () => {
    const user = userEvent.setup();
    let status = "open";
    const calls = installFetch({
      "GET /api/v1/admin/feedback": () => ({
        ...ONE_ITEM,
        items: [{ ...ONE_ITEM.items[0], review_status: status }],
      }),
      "GET /api/v1/admin/feedback/summary": () => EMPTY_SUMMARY,
      "PATCH /api/v1/admin/feedback/fb-1": () => {
        status = "closed";
        return { item: { ...ONE_ITEM.items[0], review_status: "closed" } };
      },
    });

    render(<AdminFeedbackPanel authHeaders={{}} onUnauthorized={vi.fn()} days={7} />);
    await user.click(await screen.findByRole("button", { name: /بستن/ }));

    await waitFor(() => expect(calls.some((c) => c.startsWith("PATCH /api/v1/admin/feedback/fb-1"))).toBe(true));
    expect(await screen.findByText("بازخورد بررسی‌شده بسته شد.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /بازگشایی/ })).toBeInTheDocument());
  });

  it("opens the Glass-Box record of the voted answer", async () => {
    const user = userEvent.setup();
    const calls = installFetch({
      "GET /api/v1/admin/feedback": () => ONE_ITEM,
      "GET /api/v1/admin/feedback/summary": () => EMPTY_SUMMARY,
      "GET /api/v1/admin/audit-logs/audit-1": () => ({
        item: {
          id: "audit-1",
          user_id: "u-1",
          session_id: null,
          feature_key: "chat",
          provider_id: 1,
          model_name: "gpt-test",
          tokens_in: 10,
          tokens_out: 20,
          estimated_cost_usd: 0.0012,
          latency_ms: 900,
          status: "success",
          rag_hit_count: 2,
          flag_reason: null,
          created_at: "2026-12-01T10:00:00+00:00",
          preview: "پاسخ نمونه",
          request_messages_json: [{ role: "user", content: "سؤال" }],
          response_text: "متن پاسخ کامل",
          rag_citations_json: [],
          error_message: null,
          skill_id: null,
          flagged_by: null,
        },
      }),
    });

    render(<AdminFeedbackPanel authHeaders={{}} onUnauthorized={vi.fn()} days={7} />);
    await user.click(await screen.findByRole("button", { name: /رکورد AI/ }));

    await waitFor(() => expect(calls).toContain("GET /api/v1/admin/audit-logs/audit-1"));
    expect(await screen.findByText("متن پاسخ کامل")).toBeInTheDocument();
  });

  it("asks the page to lock the panel when the session is no longer an admin", async () => {
    const onUnauthorized = vi.fn();
    installFetch({
      "GET /api/v1/admin/feedback": () => new Response(JSON.stringify({ detail: "nope" }), { status: 401 }),
      "GET /api/v1/admin/feedback/summary": () => EMPTY_SUMMARY,
    });

    render(<AdminFeedbackPanel authHeaders={{}} onUnauthorized={onUnauthorized} days={7} />);
    await waitFor(() => expect(onUnauthorized).toHaveBeenCalled());
  });
});
