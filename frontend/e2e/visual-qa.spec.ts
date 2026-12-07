import fsp from "node:fs/promises";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";

/**
 * Visual QA — real browser screenshots (light/dark, desktop/mobile) for the
 * UI unification directive. Runs against a seeded stack (backend + frontend).
 *
 * Theme is applied THROUGH THE APP'S OWN UI CONTROLS (student quick toggle /
 * admin quick chip) — the exact path a real user takes — and verified via the
 * resulting `data-theme` attribute before any screenshot is taken.
 *
 * Soft assertions: layout problems never stop the run — they are recorded and
 * screenshots continue (per the audit directive).
 */

const SHOTS = process.env.QA_SHOT_DIR ?? "screenshots";
const STUDENT_PHONE = process.env.QA_STUDENT_PHONE ?? "09120000002";
const STUDENT_PASSWORD = process.env.QA_STUDENT_PASSWORD ?? "QaVisualPass1";
const ADMIN_USERNAME = process.env.QA_ADMIN_USERNAME ?? "admin";
const ADMIN_PASSWORD = process.env.QA_ADMIN_PASSWORD ?? "QaAdminPass1";

const PREFS_KEY = "darsyar_preferences_cache_v1";
const ADMIN_PREFS_KEY = "darsyar_admin_preferences_cache_v1";
const ADMIN_TOKEN_KEY = "iran_tutor_admin_token";

const VIEWPORTS: Record<string, { width: number; height: number }> = {
  desktop: { width: 1280, height: 900 },
  mobile: { width: 390, height: 844 },
};

const STUDENT_ROUTES: Array<[string, string]> = [
  ["app-dashboard", "/app"],
  ["app-teacher", "/app/teacher"],
  ["app-study", "/app/study/1"],
  ["app-flashcards", "/app/flashcards"],
  ["app-exams", "/app/exams"],
  ["app-deep-solve", "/app/deep-solve"],
  ["app-mistakes", "/app/mistakes"],
  ["app-mastery", "/app/mastery"],
  ["app-notebook", "/app/notebook"],
  ["app-living-book", "/app/living-book"],
  ["app-podcast", "/app/podcast"],
  ["app-progress", "/app/progress"],
  ["app-analytics", "/app/analytics"],
  ["app-planner", "/app/planner"],
  ["app-classes", "/app/classes"],
  ["app-notifications", "/app/notifications"],
  ["app-parent", "/app/parent"],
  ["app-parent-school", "/app/parent/school"],
  ["app-account-profile", "/app/account/profile"],
  ["app-account-appearance", "/app/account/settings/appearance"],
  ["app-account-billing", "/app/account/billing"],
  ["app-account-usage", "/app/account/usage"],
];

const ADMIN_ROUTES: Array<[string, string]> = [
  ["admin-overview", "/admin"],
  ["admin-users", "/admin?tab=users"],
  ["admin-credits", "/admin?tab=credits"],
  ["admin-sms", "/admin?tab=sms"],
  ["admin-exams", "/admin?tab=exams"],
  ["admin-rag", "/admin?tab=rag"],
  ["admin-agents", "/admin?tab=agents"],
  ["admin-widgets", "/admin?tab=widgets"],
  ["admin-education", "/admin/education"],
  ["admin-roles", "/admin/roles"],
  ["admin-providers", "/admin/providers"],
  ["admin-observability", "/admin/observability"],
];

async function loginStudent(context: BrowserContext): Promise<void> {
  const res = await context.request.post("/api/v1/auth/login", {
    data: { phone_number: STUDENT_PHONE, password: STUDENT_PASSWORD },
  });
  expect(res.ok(), `student login: ${res.status()}`).toBeTruthy();
  const body = (await res.json()) as { token?: string };
  const token = typeof body.token === "string" ? body.token : "";
  expect.soft(token.length, "student session token present").toBeGreaterThan(0);
  await context.addInitScript((value) => {
    try {
      window.sessionStorage.setItem("iran_tutor_user_token", value);
    } catch {
      /* ignore */
    }
  }, token);
  // Warm the client-side preference cache so theme bootstraps are instant.
  await context.addInitScript(
    ({ key, value }) => {
      try {
        window.localStorage.setItem(key, JSON.stringify(value));
      } catch {
        /* ignore */
      }
    },
    { key: PREFS_KEY, value: { appearance: { color_mode: "system" } } }
  );
}

async function loginAdmin(context: BrowserContext): Promise<void> {
  const res = await context.request.post("/api/v1/admin/auth/login", {
    data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  });
  expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  const body = (await res.json()) as { token?: string };
  const token = typeof body.token === "string" ? body.token : "";
  expect.soft(token.length, "admin token present").toBeGreaterThan(0);
  await context.addInitScript(
    ({ key, value }) => {
      try {
        window.sessionStorage.setItem(key, value);
      } catch {
        /* ignore */
      }
    },
    { key: ADMIN_TOKEN_KEY, value: token }
  );
}

/**
 * Switch theme exactly like a real user: the student quick toggle
 * (.theme-toggle) or the admin quick chip (aria-label "تغییر سریع حالت رنگ").
 * Verifies the resulting document data-theme afterwards.
 */
async function setThemeViaUi(page: Page, theme: "light" | "dark", role: "student" | "admin"): Promise<void> {
  for (let i = 0; i < 4; i++) {
    const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
    if (mode === theme) return;
    const btn =
      role === "student"
        ? page.locator("button.theme-toggle").first()
        : page.locator('button[aria-label="تغییر سریع حالت رنگ"]').first();
    try {
      await btn.click({ timeout: 3000 });
    } catch {
      // Page without the theme control (immersive/standalone view) — record the
      // mismatch through the soft assertion below and continue the sweep.
      break;
    }
    await page.waitForTimeout(450);
  }
  const applied = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  expect.soft(applied, `theme applied via UI (${role}/${theme})`).toBe(theme);
}

async function captureRoutes(
  page: Page,
  routes: Array<[string, string]>,
  tag: string,
  role: "student" | "admin",
  theme: "light" | "dark"
): Promise<void> {
  let first = true;
  for (const [name, path] of routes) {
    await test.step(`shot ${tag}__${name}`, async () => {
      await page.goto(path, { waitUntil: "domcontentloaded" });
      await page.waitForLoadState("networkidle").catch(() => undefined);
      await page.waitForTimeout(500);
      let themeReapplied = false;
      if (first) {
        first = false;
        await setThemeViaUi(page, theme, role);
        await page.waitForTimeout(350);
      } else {
        const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
        if (mode !== theme) {
          // Known app bug (visual QA finding): the theme does not persist across
          // in-app navigation. Re-apply through the real UI toggle and flag it.
          themeReapplied = true;
          await setThemeViaUi(page, theme, role);
          await page.waitForTimeout(350);
        }
      }
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
      const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
      expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
      const diag = await page.evaluate(() => {
        const vw = document.documentElement.clientWidth;
        const wide = Array.from(document.querySelectorAll("body *"))
          .filter((el) => el.getBoundingClientRect().right > vw + 2 || el.getBoundingClientRect().left < -2)
          .slice(0, 3)
          .map((el) => {
            const cls = typeof el.className === "string" ? el.className : "";
            return `${el.tagName.toLowerCase()}.${cls.split(" ").filter(Boolean).slice(0, 2).join(".")}`;
          });
        const cacheRaw = window.localStorage.getItem("darsyar_admin_preferences_cache_v1")
          ?? window.localStorage.getItem("darsyar_preferences_cache_v1");
        let cacheTheme = null;
        try {
          cacheTheme = JSON.parse(cacheRaw ?? "null")?.appearance?.color_mode ?? null;
        } catch {
          cacheTheme = null;
        }
        return {
          dataTheme: document.documentElement.getAttribute("data-theme"),
          bodyBg: getComputedStyle(document.body).backgroundColor,
          bodyColor: getComputedStyle(document.body).color,
          cacheTheme,
          wide,
        };
      });
      await fsp.appendFile(
        `${SHOTS}/diagnostics.jsonl`,
        JSON.stringify({ shot: `${tag}__${name}`, overflow, bodyHeight, themeReapplied, ...diag }) + "\n",
        "utf8"
      );
      await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
    });
  }
}

test.describe("landing", () => {
  for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
    test(`public landing ${vpName}`, async ({ page }) => {
      await page.setViewportSize(vp);
      await page.goto("/", { waitUntil: "domcontentloaded" });
      await page.waitForLoadState("networkidle").catch(() => undefined);
      await page.waitForTimeout(600);
      await page.screenshot({ path: `${SHOTS}/landing__${vpName}__landing.png`, fullPage: true });
    });
  }
});

for (const theme of ["light", "dark"] as const) {
  for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
    test.describe(`student ${theme} ${vpName}`, () => {
      test(`capture student routes`, async ({ context, page }) => {
        test.setTimeout(300_000);
        await page.setViewportSize(vp);
        await loginStudent(context);
        await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`, "student", theme);
      });
    });

    test.describe(`admin ${theme} ${vpName}`, () => {
      test(`capture admin routes`, async ({ context, page }) => {
        test.setTimeout(300_000);
        await page.setViewportSize(vp);
        await loginAdmin(context);
        await captureRoutes(page, ADMIN_ROUTES, `${theme}__${vpName}`, "admin", theme);
      });
    });
  }
}
