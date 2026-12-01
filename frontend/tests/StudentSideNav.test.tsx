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
  isAuthenticated?: boolean;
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
  const onOpenTutor = vi.fn();
  const onOpenExams = vi.fn();
  const onOpenChatSearch = vi.fn();
  const onOpenChatBin = vi.fn();
  render(
    <StudentSideNav
      lang={opts.lang ?? "fa"}
      enabled={{ ...ALL_ENABLED, ...(opts.enabled ?? {}) }}
      isAuthenticated={opts.isAuthenticated ?? true}
      examHistoryCount={opts.examHistoryCount ?? 0}
      onAfterNavigate={onAfterNavigate}
      onOpenTutor={onOpenTutor}
      onOpenExams={onOpenExams}
      onOpenChatSearch={onOpenChatSearch}
      onOpenChatBin={onOpenChatBin}
    />
  );
  return { onAfterNavigate, onOpenTutor, onOpenExams, onOpenChatSearch, onOpenChatBin };
}
beforeEach(() => {
  mocks.pathname = "/";
});
describe("StudentSideNav", () => {
  it("keeps the classroom visible and groups the remaining tools into compact sections", () => {
    renderNav();
    expect(linkFor("/")).toHaveTextContent("کلاس درس");
    for (const area of ["معلم من", "یادگیری", "تمرین", "پیشرفت"]) {
      expect(screen.getByRole("button", { name: area })).toHaveAttribute("aria-expanded", "false");
    }
    for (const href of [
      "/living-book",
      "/notebook",
      "/podcast",
      "/flashcards",
      "/mistakes",
      "/deep-solve",
      "/mastery",
      "/analytics",
      "/progress",
      "/#today-class",
    ]) {
      expect(linkFor(href)).toBeInTheDocument();
    }
  });
  it("derives the active item from the URL and opens its section", () => {
    renderNav({ pathname: "/flashcards" });
    const flashcards = linkFor("/flashcards");
    expect(flashcards).toHaveClass("active");
    expect(flashcards).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "تمرین" })).toHaveAttribute("aria-expanded", "true");
    expect(linkFor("/")).not.toHaveClass("active");
  });
  it("marks the classroom active on /", () => {
    renderNav({ pathname: "/" });
    expect(linkFor("/")).toHaveClass("active");
    expect(linkFor("/flashcards")).not.toHaveClass("active");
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
    expect(document.querySelector('a[href="/mistakes"]')).toBeNull();
    expect(document.querySelector('a[href="/living-book"]')).toBeNull();
    // Textbooks are a non-gated item in Learning, so the section remains.
    expect(screen.getByRole("button", { name: "یادگیری" })).toBeInTheDocument();
    expect(linkFor("/#today-class")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "تمرین" })).toBeInTheDocument();
  });
  it("hides chat-management actions for anonymous visitors", () => {
    renderNav({ isAuthenticated: false });
    expect(screen.queryByText("جستجوی گفت‌وگوها")).not.toBeInTheDocument();
    expect(screen.queryByText("سطل بازیافت")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "معلم من" })).toBeInTheDocument();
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
    await user.click(screen.getByRole("button", { name: "معلم من" }));
    await user.click(screen.getByText("معلم خصوصی"));
    expect(handlers.onOpenTutor).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "تمرین" }));
    await user.click(screen.getByText("آزمون‌های من"));
    expect(handlers.onOpenExams).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "معلم من" }));
    await user.click(screen.getByText("جستجوی گفت‌وگوها"));
    expect(handlers.onOpenChatSearch).toHaveBeenCalledTimes(1);
    await user.click(screen.getByText("سطل بازیافت"));
    expect(handlers.onOpenChatBin).toHaveBeenCalledTimes(1);
    // In-app actions do not need onAfterNavigate; route links do.
    expect(handlers.onAfterNavigate).toHaveBeenCalledTimes(0);
    await user.click(screen.getByRole("button", { name: "تمرین" }));
    await user.click(linkFor("/flashcards"));
    expect(handlers.onAfterNavigate).toHaveBeenCalledTimes(1);
  });
  it("renders English labels when lang=en", () => {
    renderNav({ lang: "en" });
    for (const area of ["My Teacher", "Learning", "Practice", "Progress"]) {
      expect(screen.getByRole("button", { name: area })).toBeInTheDocument();
    }
    expect(linkFor("/")).toHaveTextContent("Classroom");
  });
});
