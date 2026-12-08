import { render, screen } from "@testing-library/react";
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import JalaliDateHint from "@/components/JalaliDateHint";
import { formatJalali, formatJalaliLong, toJalaliParts } from "@/lib/jalali";

describe("lib/jalali", () => {
  it("converts known Gregorian dates to Jalali", () => {
    expect(toJalaliParts("2026-12-08")).toEqual({ jy: 1405, jm: 9, jd: 17 });
    expect(formatJalali("2026-12-08")).toBe("۱۴۰۵/۹/۱۷");
    // Nowruz 1403
    expect(toJalaliParts("2024-03-20")).toEqual({ jy: 1403, jm: 1, jd: 1 });
    expect(formatJalaliLong("2024-03-20")).toBe("۱ فروردین ۱۴۰۳");
  });

  it("returns empty/null for non-dates", () => {
    expect(toJalaliParts("")).toBeNull();
    expect(toJalaliParts("not-a-date")).toBeNull();
    expect(toJalaliParts("2026-13-40")).toBeNull();
    expect(formatJalali("")).toBe("");
    expect(formatJalaliLong("")).toBe("");
  });
});

describe("JalaliDateHint", () => {
  it("renders nothing until a date is picked (compact rows keep their layout)", () => {
    const { container } = render(<JalaliDateHint value="" />);
    expect(container.textContent).toBe("");
  });

  it("shows the Jalali equivalent for a picked date", () => {
    render(<JalaliDateHint value="2026-12-08" />);
    expect(screen.getByText(/شمسی: ۱۷ آذر ۱۴۰۵/)).toBeTruthy();
  });
});

describe("OVERHAUL-01 guard — jalali hint CSS contract", () => {
  const globals = fs.readFileSync(path.join(process.cwd(), "app/globals.css"), "utf8");

  it("defines the hint styles exactly once (family single-definition rule)", () => {
    const matches = globals.match(/\.jalali-date-hint \{/g) || [];
    expect(matches.length).toBe(1);
    expect(globals).toContain(".jalali-date-field { display: flex; flex-direction: column; gap: 2px; }");
    expect(globals).toMatch(/\.jalali-date-hint \{[^}]*white-space: nowrap/);
  });
});
