import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LivingBookWorkspace from "@/components/LivingBookWorkspace";

/**
 * «کتاب زندهٔ فصل» — the picker → chapter → three tabs flow.
 *
 * These tests pin the behaviour the redesign promises: the picker is ordered and
 * gated, the chapter list comes from the real endpoint, the reader exposes exactly
 * three tabs, and tab-local progress survives tab switches without refetching.
 */

const CHAPTER = {
  book_id: 7,
  book_title: "فیزیک ۳ — کتاب آزمایشی",
  chapter_number: 1,
  chapter_title: "عددهای صحیح",
  printed_pages: [8, 9],
  cache_hit: true,
  rejected_count: 0,
  blocks: [
    {
      type: "text_markdown",
      content: "**اعداد مثبت و منفی**\n\nهر عدد می‌تواند مثبت یا منفی باشد.",
      metadata: { citation: "فیزیک ۳ · فصل ۱ · صفحهٔ ۸" },
    },
    {
      type: "callout_tip",
      content: "قرینهٔ هر عدد، همان عدد با علامت مخالف است.",
      metadata: { tone: "tip", citation: "صفحهٔ ۹" },
    },
    { type: "flashcard_item", content: "قرینهٔ ۲ چیه؟", metadata: { back: "منفی ۲", citation: "صفحهٔ ۹" } },
    { type: "flashcard_item", content: "قرینهٔ منفی ۵ چیه؟", metadata: { back: "۵", citation: "صفحهٔ ۹" } },
    {
      type: "quiz_item",
      content: "قرینهٔ ۳ کدام است؟",
      metadata: {
        choices: { A: "۳", B: "منفی ۳", C: "۰", D: "۶" },
        correct_option: "B",
        explanation: "قرینهٔ هر عدد، همان عدد با علامت مخالف است.",
        citation: "صفحهٔ ۹",
      },
    },
    {
      type: "quiz_item",
      content: "حاصل منفی ۴ به‌علاوهٔ ۴ چند است؟",
      metadata: { choices: { A: "۰", B: "۸", C: "منفی ۸", D: "۴" }, correct_option: "A", explanation: "جمع عدد و قرینه‌اش صفر است." },
    },
  ],
};

const CHAPTERS = [{ chapter_number: 1, chapter_title: "عددهای صحیح" }];

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function makeFetch(options: { chapters?: unknown; chapterError?: boolean; books?: unknown[] } = {}) {
  return vi.fn(async (url: string) => {
    if (url.includes("/curriculum/branches")) return json([]);
    if (url.includes("/curriculum/fields")) return json([]);
    if (url.includes("/curriculum/books/") && url.includes("/chapters")) {
      if (options.chapterError) return json({ detail: "boom" }, 500);
      return json(options.chapters ?? CHAPTERS);
    }
    if (url.includes("/curriculum/books")) {
      return json(options.books ?? [{ id: 7, title: "فیزیک ۳ — کتاب آزمایشی", status: "ready" }]);
    }
    if (url.includes("/living-book/")) return json(CHAPTER);
    return json({}, 404);
  });
}

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({ authFetch: (url: string, init?: RequestInit) => fetch(url, init) }),
}));
vi.mock("@/components/AudioButton", () => ({ default: () => null }));
// Keep the real renderer's shapes readable in assertions but avoid pulling its
// markdown pipeline into every test.
vi.mock("@/components/LearningBlockRenderer", () => ({
  default: ({ blocks }: { blocks: { content?: string }[] }) => <p>{blocks[0]?.content}</p>,
}));

function stub(fetcher: ReturnType<typeof makeFetch>) {
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

async function openFirstChapter(user: ReturnType<typeof userEvent.setup>) {
  const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
  await waitFor(() => expect(bookSelect).not.toBeDisabled());
  await user.selectOptions(bookSelect, "7");

  const chapterSelect = screen.getByLabelText(/^فصل/) as HTMLSelectElement;
  await waitFor(() => expect(chapterSelect).not.toBeDisabled());
  await user.selectOptions(chapterSelect, "1");
  await user.click(screen.getByRole("button", { name: /باز کردن فصل/ }));
  await screen.findByRole("tab", { name: /خلاصه/ });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LivingBookWorkspace — chapter picker", () => {
  it("renders the fields in reading order and keeps the CTA disabled until a chapter is chosen", async () => {
    stub(makeFetch());
    render(<LivingBookWorkspace />);

    const region = screen.getByRole("region", { name: "انتخاب فصل" });
    expect(within(region).getByText("فصل را انتخاب کن")).toBeInTheDocument();

    // RTL order: پایه → کتاب درسی → فصل (branch/field only appear for grades 10–12).
    const labels = Array.from(region.querySelectorAll(".lb-field-label")).map((el) => el.textContent?.trim());
    expect(labels[0]).toContain("پایه");
    expect(labels[1]).toContain("کتاب درسی");
    expect(labels[labels.length - 1]).toContain("فصل");

    const cta = screen.getByRole("button", { name: /باز کردن فصل/ });
    expect(cta).toBeDisabled();
  });

  it("distinguishes an empty book list from a failed one", async () => {
    // Empty list: the book select explains what to try instead of showing an error.
    stub(makeFetch({ books: [] }));
    const { unmount } = render(<LivingBookWorkspace />);
    expect(await screen.findByText(/برای این پایه کتابی پیدا نشد/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /تلاش دوباره/ })).not.toBeInTheDocument();
    unmount();

    // Failure: a retry affordance, and the field is labelled by it.
    const failing = vi.fn(async (url: string) => {
      if (url.includes("/curriculum/books")) return json({ detail: "boom" }, 500);
      return json([]);
    });
    stub(failing as ReturnType<typeof makeFetch>);
    render(<LivingBookWorkspace />);
    expect(await screen.findByText(/فهرست کتاب‌ها دریافت نشد/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /تلاش دوباره/ })).toBeInTheDocument();
  });

  it("loads the real chapter list for the chosen book", async () => {
    const fetcher = stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    expect(screen.getByLabelText(/^فصل/)).toBeDisabled();

    await user.selectOptions(bookSelect, "7");
    await waitFor(() =>
      expect(fetcher.mock.calls.some(([url]) => String(url).includes("/curriculum/books/7/chapters"))).toBe(true)
    );

    const chapterSelect = (await screen.findByLabelText(/^فصل/)) as HTMLSelectElement;
    await waitFor(() => expect(chapterSelect).not.toBeDisabled());
    expect(within(chapterSelect).getByRole("option", { name: /فصل ۱ · عددهای صحیح/ })).toBeInTheDocument();
  });

  it("offers a retry when the chapter list fails, without pretending it is empty", async () => {
    stub(makeFetch({ chapterError: true }));
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");

    expect(await screen.findByText(/فهرست فصل‌ها دریافت نشد/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /تلاش دوباره/ })).toBeInTheDocument();
  });

  it("invalidates the chapter when the book changes", async () => {
    stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");
    const chapterSelect = (await screen.findByLabelText(/^فصل/)) as HTMLSelectElement;
    await waitFor(() => expect(chapterSelect).not.toBeDisabled());
    await user.selectOptions(chapterSelect, "1");
    expect(chapterSelect.value).toBe("1");

    await user.selectOptions(bookSelect, "");
    await waitFor(() => expect((screen.getByLabelText(/^فصل/) as HTMLSelectElement).value).toBe(""));
  });
});

describe("LivingBookWorkspace — chapter reader", () => {
  it("opens on «خلاصه» with the chapter title and exactly the real citations", async () => {
    stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);
    await openFirstChapter(user);

    expect(screen.getByRole("heading", { name: /فصل ۱ · عددهای صحیح/ })).toBeInTheDocument();

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      expect.stringContaining("خلاصه"),
      expect.stringContaining("فلش‌کارت"),
      expect.stringContaining("آزمون"),
    ]);
    expect(screen.getByRole("tab", { name: /خلاصه/ })).toHaveAttribute("aria-selected", "true");

    // Only the active panel is exposed (the others stay mounted but hidden, so their
    // progress survives a tab switch).
    expect(screen.getByText(/هر عدد می‌تواند مثبت یا منفی باشد/)).toBeInTheDocument();
    expect(screen.getByText("فیزیک ۳ · فصل ۱ · صفحهٔ ۸")).toBeInTheDocument();
    // Inactive panels stay mounted (so tab progress survives) but are hidden from
    // the accessibility tree, which is why the role-based query above finds nothing.
    const flashcardPanel = document.getElementById("lb-panel-flashcards");
    expect(flashcardPanel).toHaveAttribute("hidden");
    expect(flashcardPanel?.textContent).toContain("قرینهٔ ۲ چیه؟");

    // Back to the form keeps the previous selection.
    await user.click(screen.getByRole("button", { name: /انتخاب فصل/ }));
    expect((screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement).value).toBe("7");
    expect((screen.getByLabelText(/^فصل/) as HTMLSelectElement).value).toBe("1");
  });

  it("walks the flashcards, always starting a fresh card with the answer hidden", async () => {
    stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);
    await openFirstChapter(user);

    await user.click(screen.getByRole("tab", { name: /فلش‌کارت/ }));
    expect(screen.getByText("کارت ۱ از ۲")).toBeInTheDocument();
    expect(screen.getByText("قرینهٔ ۲ چیه؟")).toBeInTheDocument();
    expect(screen.queryByText("منفی ۲")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "نمایش پاسخ" }));
    expect(screen.getByText("منفی ۲")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "بازگشت به سؤال" }));
    expect(screen.queryByText("منفی ۲")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /بعدی/ }));
    expect(screen.getByText("کارت ۲ از ۲")).toBeInTheDocument();
    expect(screen.getByText("قرینهٔ منفی ۵ چیه؟")).toBeInTheDocument();
    expect(screen.queryByText("۵")).not.toBeInTheDocument();
  });

  it("runs the quiz to the end, with results not conveyed by colour alone", async () => {
    const fetcher = stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);
    await openFirstChapter(user);

    const beforeSwitch = fetcher.mock.calls.filter(([url]) => String(url).includes("/living-book/")).length;
    await user.click(screen.getByRole("tab", { name: /آزمون/ }));
    expect(screen.getByText("سؤال ۱ از ۲")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ثبت پاسخ" })).toBeDisabled();

    await user.click(screen.getByText("منفی ۳").closest("label")!);
    await user.click(screen.getByRole("button", { name: "ثبت پاسخ" }));
    const quizPanel = document.getElementById("lb-panel-quiz") as HTMLElement;
    expect(within(quizPanel).getByText("درست بود")).toBeInTheDocument();
    expect(within(quizPanel).getByText(/قرینهٔ هر عدد/)).toBeInTheDocument();

    // Switching tabs mid-quiz keeps progress…
    await user.click(screen.getByRole("tab", { name: /خلاصه/ }));
    await user.click(screen.getByRole("tab", { name: /آزمون/ }));
    expect(screen.getByText("سؤال ۱ از ۲")).toBeInTheDocument();
    expect(within(quizPanel).getByText("درست بود")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /سؤال بعد/ }));
    expect(screen.getByText("سؤال ۲ از ۲")).toBeInTheDocument();
    expect(screen.queryByText("درست بود")).not.toBeInTheDocument();

    await user.click(screen.getByText("۸").closest("label")!);
    await user.click(screen.getByRole("button", { name: "ثبت پاسخ" }));
    expect(screen.getByText("درست نبود")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "پایان آزمون" }));
    expect(screen.getByText("۱ از ۲")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /شروع دوباره/ })).toBeInTheDocument();

    // …and re-running the quiz resets it.
    await user.click(screen.getByRole("button", { name: /شروع دوباره/ }));
    expect(screen.getByText("سؤال ۱ از ۲")).toBeInTheDocument();

    // No tab switch ever re-requested the chapter.
    const afterSwitch = fetcher.mock.calls.filter(([url]) => String(url).includes("/living-book/")).length;
    expect(afterSwitch).toBe(beforeSwitch);
  });

  it("keeps the reader keyboard-operable and announces the active tab", async () => {
    stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);
    await openFirstChapter(user);

    const summary = screen.getByRole("tab", { name: /خلاصه/ });
    summary.focus();
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: /فلش‌کارت/ })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: /خلاصه/ })).toHaveAttribute("aria-selected", "true");
  });

  it("keeps tab progress across switches but only ever paints the active panel", async () => {
    stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);
    await openFirstChapter(user);

    // Answer the first question, then leave the tab.
    await user.click(screen.getByRole("tab", { name: /آزمون/ }));
    await user.click(screen.getByText("منفی ۳").closest("label")!);
    await user.click(screen.getByRole("button", { name: "ثبت پاسخ" }));
    const quizPanel = document.getElementById("lb-panel-quiz") as HTMLElement;
    expect(within(quizPanel).getByText("درست بود")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /خلاصه/ }));
    expect(screen.getByRole("tabpanel")).toBeInTheDocument();

    // Exactly one panel is exposed, and the hidden ones are really hidden,
    // not just marked — an author `display` rule must not outrank [hidden].
    const panels = Array.from(document.querySelectorAll<HTMLElement>(".lb-tabpanel"));
    expect(panels).toHaveLength(3);
    expect(panels.filter((panel) => !panel.hidden)).toHaveLength(1);

    // Coming back keeps the answer: progress lives in client state, no refetch.
    await user.click(screen.getByRole("tab", { name: /آزمون/ }));
    expect(within(quizPanel).getByText("درست بود")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /سؤال بعد/ })).toBeInTheDocument();
  });

  it("shows the backend message and stays on the form when the chapter fails", async () => {
    const fetcher = vi.fn(async (url: string) => {
      if (url.includes("/curriculum/books/") && url.includes("/chapters")) return json(CHAPTERS);
      if (url.includes("/curriculum/books")) return json([{ id: 7, title: "کتاب", status: "ready" }]);
      if (url.includes("/living-book/")) return json({ detail: "این فصل صفحهٔ آماده‌ای ندارد." }, 404);
      return json([]);
    });
    stub(fetcher as ReturnType<typeof makeFetch>);
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");
    const chapterSelect = (await screen.findByLabelText(/^فصل/)) as HTMLSelectElement;
    await waitFor(() => expect(chapterSelect).not.toBeDisabled());
    await user.selectOptions(chapterSelect, "1");
    await user.click(screen.getByRole("button", { name: /باز کردن فصل/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("این فصل صفحهٔ آماده‌ای ندارد.");
    expect(screen.getByRole("region", { name: "انتخاب فصل" })).toBeInTheDocument();
  });

  it("ignores a double click instead of firing two generations", async () => {
    const fetcher = stub(makeFetch());
    const user = userEvent.setup();
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");
    const chapterSelect = (await screen.findByLabelText(/^فصل/)) as HTMLSelectElement;
    await waitFor(() => expect(chapterSelect).not.toBeDisabled());
    await user.selectOptions(chapterSelect, "1");

    const cta = screen.getByRole("button", { name: /باز کردن فصل/ });
    await user.dblClick(cta);
    await screen.findByRole("tab", { name: /خلاصه/ });

    const livingCalls = fetcher.mock.calls.filter(([url]) => String(url).includes("/living-book/"));
    expect(livingCalls).toHaveLength(1);
  });
});
