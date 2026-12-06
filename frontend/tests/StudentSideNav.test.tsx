import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import StudentSideNav from "@/components/StudentSideNav";
const mocks = vi.hoisted(() => ({ pathname: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
}));
const ALL_ENABLED = {
  chat: true,
  quiz: true,
  flashcards: true,
  mistake_bank: true,
  mastery_path: true,
  deep_solve: true,
  learning_notebook: true,
  living_book: true,
  audio_podcast: true,
};
type RenderOpts = {
  pathname?: string;
  lang?: "fa" | "en";
  enabled?: Partial<typeof ALL_ENABLED>;
  examHistoryCount?: number;
};
function linkFor(href: string): HTMLAnchorElement {
  const el = document.querySelector<HTMLAnchorElement>(`a[href="${href}"]`);
  expect(el, `expected a nav link to ${href}`).not.toBeNull();
  return el as HTMLAnchorElement;
}
function renderNav(opts: RenderOpts = {}) {
  mocks.pathname = opts.pathname ?? "/";
  const onAfterNavigate = vi.fn();
  const onOpenExams = vi.fn();
  render(
    <StudentSideNav
      lang={opts.lang ?? "fa"}
      enabled={{ ...ALL_ENABLED, ...(opts.enabled ?? {}) }}
      examHistoryCount={opts.examHistoryCount ?? 0}
      onAfterNavigate={onAfterNavigate}
      onOpenExams={onOpenExams}
    />
  );
  return { onAfterNavigate, onOpenExams };
}
beforeEach(() => {
  mocks.pathname = "/app";
});
describe("StudentSideNav", () => {
  it("keeps the classroom visible and groups the remaining tools into compact sections", () => {
    renderNav();
    expect(linkFor("/app")).toHaveTextContent("کلاس درس");
    for (const area of ["یادگیری", "تمرین", "پیشرفت"]) {
      expect(screen.getByRole("button", { name: area })).toHaveAttribute("aria-expanded", "false");
    }
    for (const href of [
      "/app/living-book",
      "/app/notebook",
      "/app/podcast",
      "/app/flashcards",
      "/app/mistakes",
      "/app/deep-solve",
      "/app/mastery",
      "/app/analytics",
      "/app/progress",
      "/app#today-class",
    ]) {
      expect(linkFor(href)).toBeInTheDocument();
    }
  });
  it("derives the active item from the URL and opens its section", () => {
    renderNav({ pathname: "/app/flashcards" });
    const flashcards = linkFor("/app/flashcards");
    expect(flashcards).toHaveClass("active");
    expect(flashcards).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "تمرین" })).toHaveAttribute("aria-expanded", "true");
    expect(linkFor("/app")).not.toHaveClass("active");
  });
  it("marks the classroom active on /app", () => {
    renderNav({ pathname: "/app" });
    expect(linkFor("/app")).toHaveClass("active");
    expect(linkFor("/app/flashcards")).not.toHaveClass("active");
  });
  it("hides capability-gated items and drops empty sections", () => {
    renderNav({
      enabled: {
        mistake_bank: false,
        living_book: false,
        learning_notebook: false,
        audio_podcast: false,
      },
    });
    expect(document.querySelector('a[href="/app/mistakes"]')).toBeNull();
    expect(document.querySelector('a[href="/app/living-book"]')).toBeNull();
    // Textbooks are a non-gated item in Learning, so the section remains.
    expect(screen.getByRole("button", { name: "یادگیری" })).toBeInTheDocument();
    expect(linkFor("/app#today-class")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "تمرین" })).toBeInTheDocument();
  });
  it("drops chat management from the rail entirely", () => {
    // Search lives in the header and the Recycle Bin is a page under Settings,
    // so neither the group nor its actions may stay in the sidebar.
    renderNav();
    expect(screen.queryByText("جستجوی گفت‌وگوها")).not.toBeInTheDocument();
    expect(screen.queryByText("سطل بازیافت")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "معلم من" })).not.toBeInTheDocument();
    expect(screen.queryByText("معلم خصوصی")).not.toBeInTheDocument();
  });
  it("shows the exam history badge with a Persian-formatted count", async () => {
    const user = userEvent.setup();
    renderNav({ examHistoryCount: 12 });
    await user.click(screen.getByRole("button", { name: "تمرین" }));
    expect(screen.getByText("۱۲")).toBeInTheDocument();
  });
  it("routes clicks through callbacks and closes the drawer on navigation", async () => {
    const user = userEvent.setup();
    const handlers = renderNav();
    await user.click(screen.getByRole("button", { name: "تمرین" }));
    await user.click(screen.getByText("آزمون‌های من"));
    expect(handlers.onOpenExams).toHaveBeenCalledTimes(1);
    // In-app actions do not need onAfterNavigate; route links do.
    expect(handlers.onAfterNavigate).toHaveBeenCalledTimes(0);
    await user.click(screen.getByRole("button", { name: "تمرین" }));
    await user.click(linkFor("/app/flashcards"));
    expect(handlers.onAfterNavigate).toHaveBeenCalledTimes(1);
  });
  it("renders English labels when lang=en", () => {
    renderNav({ lang: "en" });
    for (const area of ["Learning", "Practice", "Progress"]) {
      expect(screen.getByRole("button", { name: area })).toBeInTheDocument();
    }
    expect(linkFor("/app")).toHaveTextContent("Classroom");
  });
});
