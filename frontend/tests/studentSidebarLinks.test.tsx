import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// StudentApp is one large client component; this suite only guards the sidebar
// contract that the owner keeps tightening: the rail carries destinations, not
// account/billing shortcuts. Everything the page needs is stubbed.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
}));

vi.mock("@/components/AppProvider", () => {
  const state = {
    user: null,
    token: null,
    authReady: true,
    preferences: {
      general: { language: "fa", timezone: "Asia/Tehran", tutor_mode: "tutor" },
      appearance: { color_mode: "system" },
      privacy: { show_phone_masked: true },
    },
    updatePreferences: vi.fn(),
    getActiveToken: () => null,
    setUser: vi.fn(),
    locale: "fa",
    refreshAccount: vi.fn(),
    openLoginModal: vi.fn(),
    requestLogout: vi.fn(),
    authFetch: vi.fn(),
  };
  return { useAppContext: () => state, buildUserAuthHeaders: () => ({}) };
});

vi.mock("@/components/StudentHomeDashboard", () => ({ default: () => null }));
vi.mock("@/components/AcademicProfileGate", () => ({ default: () => null }));
vi.mock("@/components/GlobalSearch", () => ({ default: () => null }));
vi.mock("@/components/ExamRunner", () => ({ default: () => null }));
vi.mock("@/components/RecordingWaveform", () => ({ default: () => null }));
vi.mock("@/components/MessageActions", () => ({ default: () => null }));
vi.mock("@/components/FeedbackSheet", () => ({ default: () => null }));
vi.mock("@/components/AccountMenu", () => ({ default: () => null }));
vi.mock("@/components/ThemedSelect", () => ({ default: () => null }));
vi.mock("@/components/LearningBlockRenderer", () => ({ default: () => null }));
vi.mock("@/components/MathContent", () => ({ default: () => null }));
vi.mock("@/lib/useNavDrawer", () => ({ useNavDrawer: () => {} }));

import StudentApp from "@/components/StudentApp";

describe("StudentApp sidebar", () => {
  it("no longer carries the plans & tokens shortcut", () => {
    render(<StudentApp />);
    const sidebar = document.querySelector(".sidebar");
    expect(sidebar).not.toBeNull();
    expect(sidebar?.querySelector('a[href="/app/account/upgrade"]')).toBeNull();
    expect(sidebar?.querySelector('a[href="/account/upgrade"]')).toBeNull();
    expect(screen.queryByText("پلن‌ها و اعتبار توکن")).not.toBeInTheDocument();
  });

  it("still keeps recent chats and the account slot at the foot of the rail", () => {
    render(<StudentApp />);
    const sidebar = document.querySelector(".sidebar");
    expect(sidebar?.textContent).toContain("گفت‌وگوهای اخیر");
    // The account menu is stubbed here, but its flex spacer must survive so the
    // rail layout still pins the account block to the bottom.
    expect(sidebar?.querySelector(".sidebar-spacer")).not.toBeNull();
  });
});
