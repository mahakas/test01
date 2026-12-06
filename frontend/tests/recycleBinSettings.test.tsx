import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RecycleBinSettingsPage from "@/app/app/account/settings/recycle-bin/page";

const state = vi.hoisted(() => ({
  lang: "fa" as "fa" | "en",
  authFetch: vi.fn(),
}));

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({
    authFetch: state.authFetch,
    preferences: { general: { language: state.lang, timezone: "Asia/Tehran" } },
  }),
}));

// The settings chrome (topbar, account menu, global search) is not under test.
vi.mock("@/components/SettingsShell", () => ({
  default: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

function json(ok: boolean, body: unknown) {
  return { ok, json: () => Promise.resolve(body) } as Response;
}

const BIN = {
  retention_days: 30,
  purged_now: 0,
  items: [
    {
      id: "chat-new",
      title: "حرکت بر خط راست",
      book_title: "فیزیک ۳",
      book_id: 1,
      message_count: 8,
      deleted_at: new Date(Date.now() - 3_600_000).toISOString(),
      purge_at: new Date(Date.now() + 29 * 86_400_000).toISOString(),
      days_until_purge: 29,
    },
    {
      id: "chat-week",
      title: "قانون دوم نیوتون",
      book_title: "فیزیک ۳",
      book_id: 1,
      message_count: 4,
      deleted_at: new Date(Date.now() - 3 * 86_400_000).toISOString(),
      purge_at: new Date(Date.now() + 27 * 86_400_000).toISOString(),
      days_until_purge: 27,
    },
    {
      id: "chat-old",
      title: "کار و انرژی",
      book_title: null,
      book_id: 2,
      message_count: 2,
      deleted_at: new Date(Date.now() - 20 * 86_400_000).toISOString(),
      purge_at: new Date(Date.now() + 3 * 86_400_000).toISOString(),
      days_until_purge: 3,
    },
  ],
};

beforeEach(() => {
  state.lang = "fa";
  state.authFetch = vi.fn((url: string) => {
    if (url.startsWith("/api/v1/tutor/sessions/trash/search")) {
      return Promise.resolve(
        json(true, { query: "انرژی", count: 1, results: [BIN.items[1]] })
      );
    }
    if (url.startsWith("/api/v1/tutor/sessions/trash/restore")) {
      return Promise.resolve(json(true, { restored: ["chat-new"], count: 1 }));
    }
    if (url.startsWith("/api/v1/tutor/sessions/trash/purge")) {
      return Promise.resolve(json(true, { purged: ["chat-old"], count: 1 }));
    }
    return Promise.resolve(json(true, BIN));
  });
});

afterEach(() => {
  cleanup();
});

describe("RecycleBinSettingsPage", () => {
  it("shows the retention policy, day runs, and days left per chat", async () => {
    render(<RecycleBinSettingsPage />);
    expect(await screen.findByText("حرکت بر خط راست")).toBeInTheDocument();
    expect(screen.getByText("حذف خودکار پس از ۳۰ روز")).toBeInTheDocument();
    expect(screen.getByText("امروز")).toBeInTheDocument();
    expect(screen.getByText("این هفته")).toBeInTheDocument();
    expect(screen.getByText("قدیمی‌تر")).toBeInTheDocument();
    expect(screen.getByText("۲۹ روز مانده")).toBeInTheDocument();
    // Three days left is inside the warning window.
    const urgent = screen.getByText("۳ روز مانده");
    expect(urgent.className).toContain("urgent");
  });

  it("restores a single chat from its row", async () => {
    const user = userEvent.setup();
    render(<RecycleBinSettingsPage />);
    await screen.findByText("حرکت بر خط راست");
    await user.click(
      screen.getByRole("button", { name: "بازیابی حرکت بر خط راست" })
    );
    const call = state.authFetch.mock.calls.find(([url]) =>
      String(url).includes("/trash/restore")
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String((call as unknown[])[1] && ((call as unknown[])[1] as RequestInit).body))).toEqual({
      ids: ["chat-new"],
    });
    expect(await screen.findByText(/گفت‌وگو بازیابی شد و به تاریخچه برگشت/)).toBeInTheDocument();
  });

  it("asks before deleting forever and purges only after confirmation", async () => {
    const user = userEvent.setup();
    render(<RecycleBinSettingsPage />);
    await screen.findByText("کار و انرژی");
    await user.click(screen.getByRole("button", { name: "حذف دائمی کار و انرژی" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("حذف دائمی؟")).toBeInTheDocument();
    expect(state.authFetch.mock.calls.some(([url]) => String(url).includes("purge"))).toBe(false);
    await user.click(within(dialog).getByRole("button", { name: "حذف دائمی" }));
    await waitFor(() =>
      expect(
        state.authFetch.mock.calls.some(([url]) => String(url).includes("/trash/purge"))
      ).toBe(true)
    );
  });

  it("selects every visible chat and restores the selection in one request", async () => {
    const user = userEvent.setup();
    render(<RecycleBinSettingsPage />);
    await screen.findByText("حرکت بر خط راست");
    await user.click(screen.getByRole("checkbox", { name: /انتخاب همه/ }));
    await user.click(screen.getByRole("button", { name: /بازیابی \(۳\)/ }));
    const call = state.authFetch.mock.calls.find(([url]) =>
      String(url).includes("/trash/restore")
    );
    expect(call).toBeTruthy();
    const body = JSON.parse(String(((call as unknown[])[1] as RequestInit).body));
    expect(body.ids.sort()).toEqual(["chat-new", "chat-old", "chat-week"]);
  });

  it("searches inside the bin through the API and shows the snippet", async () => {
    const user = userEvent.setup();
    render(<RecycleBinSettingsPage />);
    await screen.findByText("حرکت بر خط راست");
    state.authFetch.mockResolvedValueOnce(
      json(true, {
        query: "انرژی",
        count: 1,
        results: [{ ...BIN.items[1], match: { snippet: "…کار و انرژی…", role: "user" } }],
      })
    );
    await user.type(screen.getByRole("textbox", { name: "جستجو در سطل بازیافت" }), "انرژی");
    await waitFor(() => expect(screen.queryByText("حرکت بر خط راست")).not.toBeInTheDocument());
    expect(await screen.findByText("…کار و انرژی…")).toBeInTheDocument();
  });

  it("renders an empty state when the bin holds nothing", async () => {
    state.authFetch = vi.fn().mockResolvedValue(json(true, { retention_days: 30, purged_now: 0, items: [] }));
    render(<RecycleBinSettingsPage />);
    expect(await screen.findByText("سطل بازیافت خالی است.")).toBeInTheDocument();
  });
});
