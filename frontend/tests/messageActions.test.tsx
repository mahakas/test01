import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import MessageActions from "@/components/MessageActions";
import FeedbackSheet from "@/components/FeedbackSheet";
import { sourceChip, sourceDetail, summarizeSources } from "@/lib/sourceSummary";
import { speakableText } from "@/lib/ttsPlayer";
import type { Source } from "@/lib/types";

const SOURCE: Source = {
  book_id: 1,
  book_title: "فیزیک ۳ — کتاب آزمایشی",
  grade_number: 12,
  branch_titles: ["نظری"],
  field_titles: ["ریاضی‌فیزیک"],
  chapter_number: 1,
  chapter_title: "حرکت بر خط راست",
  pdf_page_index: 3,
  printed_page_number: 10,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("sourceSummary", () => {
  it("keeps the full citation for the tooltip but shows a short chip", () => {
    const chip = sourceChip(SOURCE, "fa");
    expect(chip.detail).toContain("ریاضی‌فیزیک");
    expect(chip.detail).toContain("ص 10");
    expect(chip.detail.length).toBeGreaterThan(chip.label.length);
    expect(chip.label).toBe("فیزیک ۳ · ص 10");
  });

  it("drops the demo suffix and the edition noise from the visible label", () => {
    const chip = sourceChip(
      { ...SOURCE, print_year: 1404, publisher: "وزارت آموزش و پرورش", edition_label: "چاپ سوم" },
      "fa"
    );
    expect(chip.label).not.toContain("کتاب آزمایشی");
    expect(chip.label).not.toContain("1404");
    expect(chip.label).not.toContain("وزارت");
    expect(chip.detail).toContain("چاپ 1404");
  });

  it("falls back to the PDF index when the printed page is unknown", () => {
    expect(sourceDetail({ ...SOURCE, printed_page_number: null }, "en")).toContain("Pdf p. 3");
    expect(sourceChip({ ...SOURCE, printed_page_number: null }, "en").label).toContain("Pdf p. 3");
  });

  it("caps the visible chips and returns the rest separately", () => {
    const many: Source[] = Array.from({ length: 6 }, (_, index) => ({
      ...SOURCE,
      pdf_page_index: index + 1,
      printed_page_number: index + 8,
    }));
    const { chips, hidden } = summarizeSources(many, "fa");
    expect(chips).toHaveLength(3);
    expect(hidden).toHaveLength(3);
    expect(summarizeSources(many, "fa", 2).chips).toHaveLength(2);
  });

  it("dedupes the same page cited twice", () => {
    const { chips } = summarizeSources([SOURCE, { ...SOURCE }], "fa");
    expect(chips).toHaveLength(1);
  });
});

describe("speakableText", () => {
  it("strips markdown so the voice does not read symbols", () => {
    const spoken = speakableText("## عنوان\n\n**مهم**: `inline` و [لینک](https://x.test) و ```code```");
    expect(spoken).not.toContain("**");
    expect(spoken).not.toContain("```");
    expect(spoken).not.toContain("https://");
    expect(spoken).toContain("عنوان");
    expect(spoken).toContain("لینک");
  });
});

describe("MessageActions", () => {
  it("shows the ChatGPT-style action set for an answer", () => {
    render(
      <MessageActions
        lang="fa"
        onCopy={vi.fn()}
        onSpeak={vi.fn()}
        sourcesCount={2}
        onShowSources={vi.fn()}
        feedback={{ verdict: null, submitting: false }}
        onFeedback={vi.fn()}
        canRetry
        onRetry={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: "کپی پاسخ" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "خواندن با صدای بلند" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "نمایش منبع" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "پاسخ خوب بود" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "ارائهٔ بازخورد" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "تلاش مجدد" })).toBeTruthy();
  });

  it("marks the copy button as done and reports vote state", async () => {
    const onCopy = vi.fn().mockResolvedValue(undefined);
    const onFeedback = vi.fn();
    const { rerender } = render(
      <MessageActions
        lang="fa"
        onCopy={onCopy}
        feedback={{ verdict: null, submitting: false }}
        onFeedback={onFeedback}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "کپی پاسخ" }));
    await waitFor(() => expect(screen.getByText("کپی شد")).toBeTruthy());
    expect(onCopy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "ارائهٔ بازخورد" }));
    expect(onFeedback).toHaveBeenCalledWith("down");

    rerender(
      <MessageActions
        lang="fa"
        onCopy={onCopy}
        feedback={{ verdict: "down", submitting: false }}
        onFeedback={onFeedback}
      />
    );
    expect(screen.getByRole("button", { name: "ارائهٔ بازخورد" }).getAttribute("aria-pressed")).toBe(
      "true"
    );
  });

  it("shows edit only for the student's own message", () => {
    const { rerender } = render(
      <MessageActions lang="fa" onCopy={vi.fn()} canEdit onEdit={vi.fn()} />
    );
    expect(screen.getByRole("button", { name: "ویرایش پیام" })).toBeTruthy();
    rerender(<MessageActions lang="fa" onCopy={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "ویرایش پیام" })).toBeNull();
  });
});

describe("FeedbackSheet", () => {
  it("submits the picked reason and the note", () => {
    const onSubmit = vi.fn();
    const onClose = vi.fn();
    render(
      <FeedbackSheet lang="fa" open busy={false} onClose={onClose} onSubmit={onSubmit} />
    );
    fireEvent.click(screen.getByRole("radio", { name: "با کتاب درسی نمی‌خواند" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "صفحهٔ ۱۰ غلط است" } });
    fireEvent.click(screen.getByRole("button", { name: /ثبت بازخورد/ }));
    expect(onSubmit).toHaveBeenCalledWith("not_from_book", "صفحهٔ ۱۰ غلط است");
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<FeedbackSheet lang="fa" open busy={false} onClose={onClose} onSubmit={vi.fn()} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});
