import fs from "node:fs";
import path from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import Badge from "@/components/ui/Badge";
import Button, { ButtonLink, buttonClass } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Modal from "@/components/ui/Modal";
import PageHeader from "@/components/ui/PageHeader";
import StatCard from "@/components/ui/StatCard";
import Table from "@/components/ui/Table";
import { EmptyState, ErrorState, LoadingState, Skeleton } from "@/components/ui/States";
import { applyPreferencesToDocument, DEFAULT_PREFERENCES, THEME_PRESETS, contrastRatio, normalizePreferencesClient } from "@/lib/preferences";

const readCss = (rel: string) => fs.readFileSync(path.join(process.cwd(), rel), "utf8");

describe("Design tokens contract", () => {
  const tokens = readCss("app/tokens.css");

  it("tokens.css is the single source: defines the full runtime palette contract", () => {
    for (const name of [
      "--ink", "--ink-secondary", "--muted", "--line", "--line-strong", "--canvas",
      "--card", "--elevated", "--surface-muted", "--teal", "--teal-dark", "--teal-soft",
      "--accent-ink", "--success", "--warning", "--danger", "--ui-font-family",
      "--radius-card", "--radius-control", "--shadow", "--touch-min",
    ]) {
      expect(tokens, `missing ${name}`).toContain(`${name}:`);
    }
  });

  it("defines semantic aliases and the typography/spacing/control scales", () => {
    for (const name of [
      "--color-text", "--color-surface", "--color-border", "--color-accent",
      "--text-xs", "--text-sm", "--text-base", "--text-md", "--text-lg", "--text-2xl",
      "--space-1", "--space-4", "--space-6", "--control-h", "--control-h-sm",
      "--shadow-soft", "--radius-md", "--z-modal",
    ]) {
      expect(tokens, `missing ${name}`).toContain(`${name}:`);
    }
  });

  it("keeps visual-style variants (standard / modern / compact) for radius", () => {
    expect(tokens).toContain('[data-visual-style="modern"]');
    expect(tokens).toContain('[data-visual-style="compact"]');
    expect(tokens).toContain(':root[data-visual-style="standard"]');
  });
});

describe("CSS architecture invariants (regression guards)", () => {
  it("globals.css has no duplicated single-class definitions", () => {
    // Regression guard for the merged duplicate definitions (Phase B):
    // the same exact single-class selector must not appear as its own block twice.
    // (Base + state/multi-selector rules like `.btn {}` + `.btn:hover {}` are fine.)
    const src = readCss("app/globals.css");
    const defs = new Map<string, number>();
    for (const line of src.split("\n")) {
      const m = line.match(/^(\.[a-z][\w-]*)\s*\{/);
      if (m && !line.slice(0, line.indexOf("{")).includes(",")) {
        defs.set(m[1], (defs.get(m[1]) ?? 0) + 1);
      }
    }
    const dups = [...defs.entries()].filter(([, n]) => n > 1);
    expect(dups, `duplicated: ${dups.map(([s]) => s).join(", ")}`).toEqual([]);
  });

  it("globals.css does not re-define design tokens (they live in tokens.css only)", () => {
    const globals = readCss("app/globals.css");
    expect(globals).not.toContain("--radius-card:");
    expect(globals).not.toContain("--shadow:");
  });

  it("layout imports tokens.css before globals.css", () => {
    const layout = readCss === undefined ? "" : fs.readFileSync(path.join(process.cwd(), "app/layout.tsx"), "utf8");
    const tokensIdx = layout.indexOf('import "./tokens.css"');
    const globalsIdx = layout.indexOf('import "./globals.css"');
    expect(tokensIdx).toBeGreaterThan(-1);
    expect(globalsIdx).toBeGreaterThan(-1);
    expect(tokensIdx).toBeLessThan(globalsIdx);
  });
});

describe("UI primitives", () => {
  it("Button maps variants to the shared legacy classes + ds modifiers", () => {
    expect(buttonClass("primary")).toContain("primary-button");
    expect(buttonClass("danger")).toContain("danger-button");
    expect(buttonClass("outline", "sm", true)).toContain("ds-btn--sm");
    expect(buttonClass("outline", "sm", true)).toContain("ds-btn--block");
  });

  it("Button disables and marks busy while loading", () => {
    render(<Button loading>ذخیره</Button>);
    const btn = screen.getByRole("button", { name: /ذخیره/ });
    expect(btn).toBeDisabled();
    expect(btn.getAttribute("aria-busy")).toBe("true");
  });

  it("ButtonLink renders an anchor with button styling", () => {
    render(<ButtonLink href="/app">برو</ButtonLink>);
    const link = screen.getByRole("link", { name: /برو/ });
    expect(link.getAttribute("href")).toBe("/app");
    expect(link.className).toContain("primary-button");
  });

  it("Badge renders tone classes", () => {
    const { container } = render(<Badge tone="success">فعال</Badge>);
    expect(container.querySelector(".ds-badge--success")).not.toBeNull();
  });

  it("StatCard renders label/value/hint", () => {
    render(<StatCard label="دانش‌آموزان" value="۱۲۰" hint="امروز" />);
    expect(screen.getByText("دانش‌آموزان")).toBeDefined();
    expect(screen.getByText("۱۲۰")).toBeDefined();
  });

  it("PageHeader renders title/description/actions", () => {
    render(<PageHeader title="گزارش‌ها" description="ماهانه" actions={<button type="button">خروجی</button>} />);
    expect(screen.getByRole("heading", { name: "گزارش‌ها" })).toBeDefined();
    expect(screen.getByText("ماهانه")).toBeDefined();
  });

  it("Card renders title and body", () => {
    render(<Card title="عنوان">بدنه</Card>);
    expect(screen.getByRole("heading", { name: "عنوان" })).toBeDefined();
    expect(screen.getByText("بدنه")).toBeDefined();
  });

  it("Table renders rows and the empty state", () => {
    type Row = { id: number; name: string };
    const cols = [{ key: "name", header: "نام" }];
    const { rerender } = render(
      <Table<Row> columns={cols} rows={[{ id: 1, name: "الف" }]} rowKey={(r) => String(r.id)} />
    );
    expect(screen.getByText("الف")).toBeDefined();
    rerender(<Table<Row> columns={cols} rows={[]} rowKey={(r) => String(r.id)} empty={<span>خالی</span>} />);
    expect(screen.getByText("خالی")).toBeDefined();
  });

  it("Modal closes on Escape and exposes dialog semantics", () => {
    const onClose = vi.fn();
    render(
      <Modal title="عنوان" onClose={onClose}>
        محتوا
      </Modal>
    );
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    fireEvent.keyDown(dialog.closest(".ds-modal-backdrop")!, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("States render with roles", () => {
    const { container } = render(
      <div>
        <LoadingState />
        <EmptyState title="چیزی نیست" />
        <ErrorState message="خطا" onRetry={() => {}} />
        <Skeleton height={20} />
      </div>
    );
    expect(container.querySelectorAll('[role="status"]').length).toBeGreaterThan(0);
    expect(container.querySelector('[role="alert"]')).not.toBeNull();
  });
});

describe("Control height & typography scale (BUG-UI-04 / BUG-UI-05 guards)", () => {
  const globals = readCss("app/globals.css");
  const student = readCss("app/student-redesign.css");
  const tokens = readCss("app/tokens.css");

  it("control height scale is standardized on 36 / 44 / 52", () => {
    expect(tokens).toContain("--control-h-sm: 36px");
    expect(tokens).toContain("--control-h: 44px");
    expect(tokens).toContain("--control-h-lg: 52px");
    expect(tokens).toContain("--touch-min:");
  });

  it("form inputs use the 44px control height and the anti-auto-zoom text size", () => {
    expect(globals).toMatch(/\.form-field input, \.form-field select \{[^}]*min-height: var\(--control-h\)/);
    expect(globals).toMatch(/\.form-field input, \.form-field select \{[^}]*font-size: var\(--text-md\)/);
    expect(globals).toMatch(/\.form-field > span \{[^}]*font-size: var\(--text-sm\)/);
  });

  it("shared action buttons use the standard control height and base text", () => {
    expect(globals).toMatch(/\.primary-button, \.outline-button, \.quiet-button, \.btn-primary, \.btn-ghost \{[^}]*min-height: var\(--control-h\)/);
    expect(globals).toMatch(/\.primary-button, \.outline-button, \.quiet-button, \.btn-primary, \.btn-ghost \{[^}]*font-size: var\(--text-base\)/);
  });

  it("admin data tables use the standard type scale", () => {
    expect(globals).toMatch(/\.admin-table, \.admin-users-table \{[^}]*font-size: var\(--text-base\)/);
    expect(globals).toMatch(/\.admin-users-table th \{[^}]*font-size: var\(--text-sm\)/);
    expect(globals).toMatch(/\.admin-table th \{[^}]*font-size: var\(--text-sm\)/);
  });

  it("compact chat controls meet the 36px touch minimum", () => {
    expect(student).toMatch(/\.app-shell \.tool-button \{[^}]*min-height: var\(--control-h-sm\)/);
    expect(student).toMatch(/\.app-shell \.send-button \{[^}]*width: var\(--control-h-sm\)/);
  });

  it("no raw 10-11.5px font sizes remain in the migrated CSS layers", () => {
    for (const [name, src] of [["globals", globals], ["student-redesign", student]] as const) {
      expect(src, `${name} still has raw micro font sizes`).not.toMatch(/font-size:\s*1[01](\.5)?px/);
    }
  });
});

describe("BUG-UI-07 guard — button family uses the shared primitive", () => {
  it("no raw variant-button className left in components/app (outside components/ui)", () => {
    const roots = ["components", "app"];
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = `${dir}/${e.name}`;
        if (e.isDirectory()) {
          if (p === "components/ui") continue;
          walk(p);
        } else if (e.name.endsWith(".tsx")) {
          const src = fs.readFileSync(p, "utf8");
          if (/className="[^"]*(primary|outline|quiet|danger)-button/.test(src)) offenders.push(p);
        }
      }
    };
    for (const r of roots) walk(r);
    expect(offenders).toEqual([]);
  });
});

describe("BUG-UI-07 guard — card family is centralized (round 2)", () => {
  const globals = readCss("app/globals.css");

  it("account/admin card share one core rule (no duplicated card shell)", () => {
    expect(globals).toMatch(/\.account-card, \.admin-card \{[^}]*padding: var\(--space-5\)[^}]*background: var\(--card\)/);
    // the per-class rules only carry their unique parts now
    expect(globals).toMatch(/\.admin-card \{ display: flex; flex-direction: column; gap: var\(--space-3\); \}/);
    expect(globals).toMatch(/\.account-card \{ margin-top: 0; \}/);
  });

  it("no raw card-family container className left outside components/ui", () => {
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = `${dir}/${e.name}`;
        if (e.isDirectory()) {
          if (p === "components/ui") continue;
          walk(p);
        } else if (e.name.endsWith(".tsx")) {
          const src = fs.readFileSync(p, "utf8");
          if (/className="[^"]*(?<![a-z-])(account-card|admin-card|admin-kpi-card)(?=\s|")/.test(src)) offenders.push(p);
        }
      }
    };
    for (const r of ["components", "app"]) walk(r);
    expect(offenders).toEqual([]);
  });
});

describe("BUG-UI-07 guard — table family is centralized (round 3)", () => {
  const globals = readCss("app/globals.css");

  it("admin/users table share one core rule and one definition per sub-element", () => {
    expect(globals).toMatch(/\.admin-table, \.admin-users-table \{ width: 100%; border-collapse: collapse; font-size: var\(--text-base\); \}/);
    expect(globals).toMatch(/\.admin-table-wrap, \.admin-users-table-wrap \{ overflow-x: auto; margin-top: 12px; \}/);
    // the competing duplicate block must never come back
    expect(globals.match(/\.admin-users-table th \{/g)).toHaveLength(1);
    expect(globals.match(/\.admin-users-table td \{/g)).toHaveLength(1);
  });

  it("no raw 9.5px micro fonts in globals.css (BUG-UI-05 residual swept)", () => {
    expect(globals).not.toMatch(/font-size:\s*9\.5px/);
  });

  it("no raw table-family container className left outside components/ui", () => {
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = `${dir}/${e.name}`;
        if (e.isDirectory()) {
          if (p === "components/ui") continue;
          walk(p);
        } else if (e.name.endsWith(".tsx")) {
          const src = fs.readFileSync(p, "utf8");
          if (/className="[^"]*(?<![a-z-])(admin-table|admin-users-table|admin-table-wrap|admin-users-table-wrap)(?=\s|")/.test(src)) offenders.push(p);
        }
      }
    };
    for (const r of ["components", "app"]) walk(r);
    expect(offenders).toEqual([]);
  });
});

describe("Exam surface theme consistency", () => {
  it("uses semantic accent and border tokens instead of standalone blue styling", () => {
    const workspace = fs.readFileSync(path.join(process.cwd(), "components/ExamsWorkspace.tsx"), "utf8");
    const runner = fs.readFileSync(path.join(process.cwd(), "components/ExamRunner.tsx"), "utf8");
    const globalCss = readCss("app/globals.css");
    expect(workspace).not.toContain("#2563eb");
    expect(workspace).not.toContain("#1d4ed8");
    expect(workspace).not.toContain("rgba(0,0,0,0.16)");
    expect(runner).not.toContain("#1d4ed8");
    expect(runner).not.toContain("var(--border-color");
    expect(globalCss).not.toContain("background: #2563eb");
  });
});

describe("Shared component and runtime theme tokens", () => {
  it("defines one accessible baseline for shared action buttons", () => {
    const shared = readCss("app/ds-components.css");
    expect(shared).toMatch(/\.ds-btn \{[^}]*min-height: var\(--control-h\)/);
    expect(shared).toContain(".ds-btn:focus-visible");
    expect(shared).toContain("var(--focus-ring)");
  });

  it("derives focus indication from the user's selected accent", () => {
    const prefs = JSON.parse(JSON.stringify(DEFAULT_PREFERENCES));
    prefs.appearance.light.accent = "#0e7490";
    applyPreferencesToDocument(prefs, false);
    expect(document.documentElement.style.getPropertyValue("--focus-ring")).toContain("14, 116, 144");
  });
});

describe("Cross-surface theme consistency", () => {
  it("public landing page consumes the shared semantic tokens", () => {
    const landing = fs.readFileSync(path.join(process.cwd(), "components/PublicLandingPage.tsx"), "utf8");
    expect(landing).toContain("var(--canvas)");
    expect(landing).toContain("var(--ink)");
    expect(landing).toContain("var(--teal)");
    expect(landing).toContain("var(--card)");
    const appearance = fs.readFileSync(path.join(process.cwd(), "app/app/account/settings/appearance/page.tsx"), "utf8");
    expect(appearance).toContain('normalizeHex(activePalette.accent, "#4f46e5")');
    expect(appearance).not.toContain("#177e77");
    const parentPortal = fs.readFileSync(path.join(process.cwd(), "app/app/parent/page.tsx"), "utf8");
    const secondaryTokens = readCss("app/interface-redesign.css");
    expect(parentPortal).toContain("<AccountShell");
    expect(parentPortal).toContain('className="parent-portal-content"');
    expect(parentPortal).not.toContain("rgba(0,0,0,0.2)");
    expect(secondaryTokens).toContain(".parent-portal-content :where(input, select, textarea)");
    const parentSchool = fs.readFileSync(path.join(process.cwd(), "components/ParentSchoolWorkspace.tsx"), "utf8");
    expect(parentSchool).toContain("<AccountShell");
    expect(parentSchool).toContain('className="parent-school-content"');
    expect(parentSchool).not.toContain("--accent-color");
    expect(parentSchool).not.toContain("--border-color");
    expect(secondaryTokens).toContain(".parent-school-content :where(input, select, textarea)");
  });
});

describe("Darsyar Indigo theme contract", () => {
  it("uses the new light and dark brand palettes as the defaults", () => {
    expect(DEFAULT_PREFERENCES.appearance.light.accent).toBe("#4f46e5");
    expect(DEFAULT_PREFERENCES.appearance.light.background).toBe("#f5f6fc");
    expect(DEFAULT_PREFERENCES.appearance.dark.accent).toBe("#a5b4fc");
    expect(DEFAULT_PREFERENCES.appearance.dark.background).toBe("#11152a");
    expect(THEME_PRESETS[0].nameEn).toBe("Darsyar Indigo");
  });

  it("keeps the primary button text contrast above WCAG AA in both modes", () => {
    expect(contrastRatio("#ffffff", THEME_PRESETS[0].light.accent)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio("#111827", THEME_PRESETS[0].dark.accent)).toBeGreaterThanOrEqual(4.5);
  });

  it("migrates only untouched legacy Mint defaults in both light and dark modes", () => {
    const migrated = normalizePreferencesClient({
      appearance: {
        light: {
          theme: "darsyar", accent: "#16865f", background: "#f9fbfa",
          foreground: "#1d2925", font_family: "vazir",
        },
        dark: {
          theme: "darsyar", accent: "#2dd4bf", background: "#0f171a",
          foreground: "#e8f1ef", font_family: "vazir",
        },
      },
    } as any);
    expect(migrated.appearance.light.accent).toBe("#4f46e5");
    expect(migrated.appearance.dark.accent).toBe("#a5b4fc");
  });

  it("migrates the exact legacy backend light palette without touching custom accents", () => {
    const migrated = normalizePreferencesClient({
      appearance: {
        light: {
          theme: "darsyar", accent: "#177e77", background: "#f7f9f8",
          foreground: "#202b35", font_family: "vazir",
        },
      },
    } as any);
    expect(migrated.appearance.light.accent).toBe("#4f46e5");
    expect(migrated.appearance.light.background).toBe("#f5f6fc");
  });

  it("applies the migrated backend default palette to document tokens", () => {
    const migrated = normalizePreferencesClient({
      appearance: {
        light: {
          accent: "#177e77", background: "#f7f9f8",
          foreground: "#202b35", font_family: "vazir",
        },
      },
    } as any);
    applyPreferencesToDocument(migrated, false);
    expect(document.documentElement.style.getPropertyValue("--teal")).toBe("#4f46e5");
    expect(document.documentElement.style.getPropertyValue("--canvas")).toBe("#f5f6fc");
  });

  it("preserves user-customized legacy colors instead of overwriting them", () => {
    const customized = normalizePreferencesClient({
      appearance: {
        light: {
          theme: "darsyar", accent: "#0b7285", background: "#f9fbfa",
          foreground: "#1d2925", font_family: "vazir",
        },
      },
    } as any);
    expect(customized.appearance.light.accent).toBe("#0b7285");
  });
});


describe("OVERHAUL-01 guard — legacy button affordance contract", () => {
  const globals = readCss("app/globals.css");

  it("btn-primary / btn-ghost are wired to the shared button family (styled, not bare HTML)", () => {
    // base contract shared with primary-button/outline-button/quiet-button
    expect(globals).toMatch(/\.primary-button, \.outline-button, \.quiet-button, \.btn-primary, \.btn-ghost \{ display: inline-flex;/);
    // primary look
    expect(globals).toMatch(/\.primary-button, \.btn-primary \{ color: var\(--accent-ink\); background: var\(--teal\);/);
    // ghost look: bordered secondary with hover affordance
    expect(globals).toMatch(/\.outline-button, \.btn-ghost \{ color: var\(--ink-secondary\); background: var\(--card\); border: 1px solid var\(--line-strong\)/);
    expect(globals).toMatch(/\.outline-button:hover, \.btn-ghost:hover \{ color: var\(--teal\);/);
    // disabled state
    expect(globals).toContain(".btn-primary:disabled, .btn-ghost:disabled");
  });

  it("mobile grid breakpoints use minmax(0, 1fr) so long content cannot blow out columns", () => {
    const student = readCss("app/student-redesign.css");
    expect(student).toContain(".app-shell .widget-grid { grid-template-columns: minmax(0, 1fr); gap: 11px; }");
    expect(student).toMatch(/\.app-shell \.widget-card-title \{[^}]*overflow-wrap: break-word/);
    expect(globals).toContain(".usage-stats-row, .admin-kpi-grid { grid-template-columns: minmax(0, 1fr); }");
    expect(globals).toContain(".admin-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }");
    expect(globals).toMatch(/\.card-heading \{[^}]*flex-wrap: wrap/);
  });

  it("global keyboard-focus baseline exists for interactive controls", () => {
    expect(globals).toMatch(/button:focus-visible, a:focus-visible, \[role="button"\]:focus-visible/);
  });

  it("text-button reads as a clickable control (link color + hover underline)", () => {
    expect(globals).toMatch(/\.text-button \{[^}]*color: var\(--teal\)[^}]*font-weight: 700/);
    expect(globals).toContain(".text-button:hover { text-decoration: underline; }");
  });

  it("every raw btn-primary/btn-ghost/text-button usage is a <button> or <Link> (no clickable divs)", () => {
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = `${dir}/${e.name}`;
        if (e.isDirectory()) { walk(p); continue; }
        if (!e.name.endsWith(".tsx")) continue;
        const src = fs.readFileSync(p, "utf8");
        const re = /<(div|span|li)\b[^>]*className="(?:[^"]*\b(?:btn-primary|btn-ghost|text-button)\b[^"]*)"/g;
        if (re.test(src)) offenders.push(p);
      }
    };
    for (const r of ["components", "app"]) walk(r);
    expect(offenders).toEqual([]);
  });
});

describe("OVERHAUL-01 guard — security headers contract", () => {
  const config = readCss("next.config.ts");

  it("ships the standard security headers incl. HSTS", () => {
    for (const key of [
      "X-Content-Type-Options",
      "Content-Security-Policy",
      "X-Frame-Options",
      "Referrer-Policy",
      "Permissions-Policy",
      "Cross-Origin-Opener-Policy",
      "Strict-Transport-Security",
    ]) {
      expect(config, `missing ${key}`).toContain(key);
    }
    expect(config).toContain("max-age=31536000; includeSubDomains");
  });
});
