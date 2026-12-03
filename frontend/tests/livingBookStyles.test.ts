import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Style invariants for the «کتاب زندهٔ فصل» reader.
 *
 * The reader keeps all three tab panels mounted so tab-local progress survives
 * switching, which means `[hidden]` is the only thing keeping the inactive panels
 * off screen. An author-level `display: flex` outranks the browser's `[hidden]`
 * rule, so the block below is not cosmetic — without it every panel stacks.
 */
const css = readFileSync(join(process.cwd(), "app/globals.css"), "utf-8");

/**
 * Parse flat CSS (no nesting) into selector/body pairs.
 *
 * A regex cannot do this safely: `.a > span { … }` looks like an at-rule, and
 * anchoring on `}` makes the next rule start one character late. This walks braces
 * instead, skips `@media`/`@keyframes` wrappers, and flattens nested rules by
 * joining their selectors.
 */
function allRules(source: string = css, prefix = ""): { selector: string; body: string }[] {
  const rules: { selector: string; body: string }[] = [];
  let depth = 0;
  let start = 0;
  let head = "";
  for (let i = 0; i < source.length; i += 1) {
    const char = source[i];
    if (char === "{") {
      if (depth === 0) head = source.slice(start, i).replace(/\/\*[\s\S]*?\*\//g, "").trim();
      depth += 1;
    } else if (char === "}") {
      depth -= 1;
      if (depth === 0) {
        const body = source.slice(source.indexOf("{", start) + 1, i);
        if (head.startsWith("@")) {
          // Wrapper such as @media: recurse into its body with the same context.
          rules.push(...allRules(body, prefix));
        } else {
          rules.push({ selector: head.split(/\s*,\s*/).map((part) => `${prefix}${part}`).join(", "), body });
        }
        start = i + 1;
      }
    }
  }
  return rules;
}

/** Deepest declaration block for an exact selector, or null. */
function ruleFor(selector: string): string | null {
  const match = allRules().find((rule) => rule.selector === selector);
  return match ? match.body : null;
}

describe("living-book reader styles", () => {
  it("really hides inactive tab panels", () => {
    const panel = ruleFor(".lb-tabpanel");
    expect(panel).toBeTruthy();
    // The active panel is flex, so the hidden state must be stated explicitly.
    expect(panel).toMatch(/display:\s*flex/);
    expect(ruleFor(".lb-tabpanel[hidden]")).toMatch(/display:\s*none/);
  });

  it("gives the three tabs the same width instead of sizing them to their labels", () => {
    const tabs = ruleFor(".lb-tabs");
    expect(tabs).toBeTruthy();
    expect(tabs).toMatch(/grid-auto-flow:\s*column/);
    expect(tabs).toMatch(/grid-auto-columns:\s*1fr/);
  });

  it("caps the content column so the picker is not glued to one edge", () => {
    const shell = ruleFor(".living-book");
    expect(shell).toBeTruthy();
    expect(shell).toMatch(/max-width:\s*760px/);
    expect(shell).toMatch(/margin:\s*0 auto/);
  });

  it("centres the shared page header over the card, without touching other pages", () => {
    const header = ruleFor(
      ".account-page-shell .account-container:has(> .living-book) .account-page-header"
    );
    expect(header).toBeTruthy();
    expect(header).toMatch(/max-width:\s*760px/);
    expect(header).toMatch(/margin-inline:\s*auto/);

    // Scoping matters: the shared header is only recentred inside this page.
    const headerRules = allRules().filter((rule) => rule.selector.includes(".account-page-header"));
    expect(headerRules.length).toBeGreaterThan(0);
    for (const rule of headerRules) {
      if (/margin-inline:\s*auto/.test(rule.body)) {
        expect(rule.selector).toContain(":has(> .living-book)");
      }
    }
  });

  it("does not restyle class names owned by the shared block renderer", () => {
    // LearningBlockRenderer paints `.lb-quiz`, `.lb-quiz-options`, `.lb-flashcard`
    // and `.lb-quiz-result` in chat and notebooks. Inside the Living Book section,
    // rules for those names must be scoped to the reader, or the whole app's
    // flashcards change shape.
    //
    // Scoped by section rather than diffed against git: CI checks out the merge
    // commit, where HEAD already contains these rules.
    const start = css.indexOf("/* Living Book — chapter picker");
    const end = css.indexOf("UI polish layer", start);
    expect(start).toBeGreaterThan(-1);
    expect(end).toBeGreaterThan(start);

    const shared = ["lb-quiz", "lb-quiz-options", "lb-flashcard", "lb-quiz-result"];
    const readerRules = allRules(css.slice(start, end)).filter((rule) =>
      rule.selector
        .split(/[\s,>+~]+/)
        .filter(Boolean)
        .some((part) => shared.includes(part.replace(/^\./, "").split(":")[0]))
    );

    expect(readerRules.length).toBeGreaterThan(0);
    for (const rule of readerRules) {
      expect(rule.selector).toMatch(/^\.lb-reader\b/);
    }
  });

  it("stacks the picker fields on narrow screens", () => {
    const mobile = css.slice(css.indexOf("@media (max-width: 720px)"));
    expect(mobile).toMatch(/grid-template-columns:\s*1fr;/);
    // The desktop spans (book + chapter side by side) must be reset on mobile.
    expect(mobile).toMatch(/\.lb-form-grid > \.lb-field\s*\{\s*grid-column:\s*auto;/);
  });

  it("keeps the picker a row on the pages that mount it outside Living Book", () => {
    // DeepSolve, LearningProgress, Mastery, MistakeBank and Notebook place the picker
    // directly in a grid parent; without its own row every field stacks full width.
    const row = ruleFor(".lb-picker-row");
    expect(row).toBeTruthy();
    expect(row).toMatch(/display:\s*flex/);
    expect(row).toMatch(/flex-wrap:\s*wrap/);
    expect(ruleFor(".lb-picker-row > .lb-field")).toMatch(/flex:/);
  });

  it("places every picker field without an orphan row", () => {
    const grid = ruleFor(".lb-form-grid");
    expect(grid).toMatch(/grid-template-columns:\s*repeat\(3,/);
    // The picker's wrapper must not break the outer placement.
    expect(ruleFor(".lb-form-grid > .lb-picker-row")).toMatch(/display:\s*contents/);

    // Grades 10–12 add branch/field: first row of three, book + chapter below.
    const upper = ruleFor('.lb-form-grid[data-level="upper"]');
    expect(upper).toMatch(/repeat\(6,/);
    const spans = allRules()
      .filter((rule) => rule.selector.includes('[data-level="upper"]'))
      .filter((rule) => /grid-column/.test(rule.body));
    expect(spans.length).toBeGreaterThanOrEqual(2);
    for (const rule of spans) {
      expect(rule.body).toMatch(/grid-column:\s*span \d/);
    }
    // 3 + 2 = the six columns, so the second row fills fully.
    // The 4- and 5-field variants must each fill their six columns exactly.
    const spansOf = (selector: string) => {
      const rule = allRules().find((item) => item.selector === selector);
      const value = Number(rule?.body.match(/grid-column:\s*span (\d)/)?.[1] ?? 0);
      return selector.split(/\s*,\s*/).map(() => value);
    };
    const threeFields = spansOf(
      '.lb-form-grid[data-level="upper"] > .lb-picker-row > .lb-field-grade, .lb-form-grid[data-level="upper"] > .lb-picker-row > .lb-field-branch, .lb-form-grid[data-level="upper"] > .lb-picker-row > .lb-field-field'
    );
    const twoFields = spansOf(
      '.lb-form-grid[data-level="upper"] > .lb-picker-row > .lb-field-book, .lb-form-grid[data-level="upper"] > .lb-field-chapter'
    );
    const total = (values: number[]) => values.reduce((sum, value) => sum + value, 0);
    expect(total(threeFields)).toBe(6);
    expect(total(twoFields)).toBe(6);
  });
});
