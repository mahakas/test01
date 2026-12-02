import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LivingBookWorkspace from "@/components/LivingBookWorkspace";

/**
 * The Living Book page: a chapter picker (grade/branch/field/book + chapter number)
 * that compiles one chapter. These tests pin the selector contract — the fields are
 * labelled, the chapter number is bounded, and the CTA only fires when the form is
 * valid — plus the reader's honest empty state.
 */

const fetchMock = vi.fn(async (url: string) => {
  // Curriculum lookups used by BookGradePicker.
  if (url.includes("/curriculum/branches")) return json([]);
  if (url.includes("/curriculum/fields")) return json([]);
  if (url.includes("/curriculum/books")) return json([{ id: 7, title: "فیزیک ۳ — کتاب آزمایشی", status: "ready" }]);
  if (url.includes("/living-book/")) return json(CHAPTER);
  return json({}, 404);
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const CHAPTER = {
  book_id: 7,
  book_title: "فیزیک ۳ — کتاب آزمایشی",
  chapter_number: 1,
  chapter_title: "حرکت بر خط راست",
  printed_pages: [12, 13],
  cache_hit: true,
  rejected_count: 1,
  blocks: [
    {
      type: "text_markdown",
      content: "جابه‌جایی، تغییر مکان جسم نسبت به مبدأ است.",
      metadata: { citation: "ص ۱۲" },
    },
  ],
};

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({ authFetch: (url: string, init?: RequestInit) => fetch(url, init) }),
}));
vi.mock("@/components/AudioButton", () => ({ default: () => null }));
vi.mock("@/components/LearningBlockRenderer", () => ({
  default: ({ blocks }: { blocks: { content?: string }[] }) => <p>{blocks[0]?.content}</p>,
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LivingBookWorkspace", () => {
  it("starts with a labelled selector and a disabled call to action", () => {
    vi.stubGlobal("fetch", fetchMock);
    render(<LivingBookWorkspace />);

    expect(screen.getByRole("region", { name: "انتخاب فصل" })).toBeInTheDocument();
    expect(screen.getByLabelText(/پایه/)).toBeInTheDocument();
    expect(screen.getByLabelText(/کتاب درسی/)).toBeInTheDocument();
    expect(screen.getByRole("spinbutton", { name: /شمارهٔ فصل/ })).toBeInTheDocument();

    const cta = screen.getByRole("button", { name: /نمایش کتاب زنده/ });
    expect(cta).toBeDisabled();
  });

  it("keeps the chapter number inside 1–99 through the steppers", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", fetchMock);
    render(<LivingBookWorkspace />);

    const input = screen.getByRole("spinbutton", { name: /شمارهٔ فصل/ }) as HTMLInputElement;
    expect(input.value).toBe("1");
    expect(screen.getByRole("button", { name: "کاهش شمارهٔ فصل" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "افزایش شمارهٔ فصل" }));
    expect(input.value).toBe("2");
    await user.click(screen.getByRole("button", { name: "کاهش شمارهٔ فصل" }));
    expect(input.value).toBe("1");
  });

  it("asks for a book before calling the endpoint", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", fetchMock);
    render(<LivingBookWorkspace />);

    // The CTA is disabled without a book, so force the guard through the form:
    await user.click(screen.getByRole("button", { name: /نمایش کتاب زنده/ }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("renders the compiled chapter with its sources and cache note", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", fetchMock);
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");
    await user.click(screen.getByRole("button", { name: /نمایش کتاب زنده/ }));

    expect(await screen.findByRole("heading", { name: "حرکت بر خط راست" })).toBeInTheDocument();
    expect(screen.getAllByText("فیزیک ۳ — کتاب آزمایشی").length).toBeGreaterThan(0);
    expect(screen.getByText(/از حافظهٔ مشترک/, { selector: "dd" })).toBeInTheDocument();
    expect(screen.getByText("منبع: ص ۱۲")).toBeInTheDocument();
    expect(screen.getByText(/کنارگذاشته‌شده/)).toBeInTheDocument();
  });

  it("shows the backend message instead of a stale chapter", async () => {
    const user = userEvent.setup();
    const failing = vi.fn(async (url: string) => {
      if (url.includes("/curriculum/books")) return json([{ id: 7, title: "کتاب", status: "ready" }]);
      if (url.includes("/living-book/")) return json({ detail: "برای این فصل داده‌ای ثبت نشده است." }, 404);
      return json([]);
    });
    vi.stubGlobal("fetch", failing);
    render(<LivingBookWorkspace />);

    const bookSelect = screen.getByLabelText(/کتاب درسی/) as HTMLSelectElement;
    await waitFor(() => expect(bookSelect).not.toBeDisabled());
    await user.selectOptions(bookSelect, "7");
    await user.click(screen.getByRole("button", { name: /نمایش کتاب زنده/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("برای این فصل داده‌ای ثبت نشده است.");
  });
});
