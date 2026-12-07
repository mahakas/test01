import fsp from "node:fs/promises";
import { test, expect, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";

/**
 * Visual QA — Phase F (real browser screenshots, light/dark, desktop/mobile).
 *
 * Requires the full stack running (backend :8090 + frontend :3000) with the QA
 * fixture accounts from backend/scripts/seed_preview_db.py. Screenshots land in
 * $QA_SHOT_DIR (default: screenshots/) named `{theme}__{viewport}__{page}.png`.
 *
 * Soft assertions: layout problems never stop the run — they are reported and
 * screenshots continue (per the audit directive).
 */

const BASE = process.env.QA_BASE_URL ?? "http://127.0.0.1:3000";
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
}

async function loginAdmin(context: BrowserContext): Promise<void> {
  const res = await context.request.post("/api/v1/admin/auth/login", {
    data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  });
  expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  const body = (await res.json()) as { token?: string; access_token?: string };
  const token = body.token ?? body.access_token ?? "";
  expect(token.length, "admin token present").toBeGreaterThan(0);
  await context.addInitScript(
    ({ key, value }) => {
      window.sessionStorage.setItem(key, value);
    },
    { key: ADMIN_TOKEN_KEY, value: token }
  );
}

/** Merge-appearance theme switch via the real API + warm the client cache. */
async function setTheme(context: BrowserContext, theme: "light" | "dark"): Promise<void> {
  const csrfRes = await context.request.get("/api/v1/auth/csrf");
  const csrf = ((await csrfRes.json().catch(() => ({}))) as { csrf_token?: string }).csrf_token ?? "";
  let prefs: Record<string, unknown> = { appearance: { color_mode: theme } };
  try {
    const curRes = await context.request.get("/api/v1/account/preferences");
    const current = (await curRes.json()) as { preferences?: Record<string, unknown> };
    const raw = current?.preferences ?? {};
    prefs = {
      ...raw,
      appearance: {
        ...((raw.appearance ?? {}) as Record<string, unknown>),
        color_mode: theme,
      },
    };
  } catch {
    /* best effort — the client cache injection below still applies the theme */
  }
  const res = await context.request.put("/api/v1/account/preferences", {
    headers: {
      "X-CSRF-Token": csrf,
      "X-CSRFToken": csrf,
      "X-XSRF-TOKEN": csrf,
      Origin: BASE,
    },
    data: prefs,
  });
  expect.soft(res.ok(), `preferences PUT (${theme}) → ${res.status()}`).toBeTruthy();
  await context.addInitScript(
    ({ key, adminKey, value }) => {
      window.localStorage.setItem(key, JSON.stringify(value));
      window.localStorage.setItem(adminKey, JSON.stringify(value));
    },
    { key: PREFS_KEY, adminKey: ADMIN_PREFS_KEY, value: prefs }
  );
}

async function captureRoutes(page: Page, routes: Array<[string, string]>, tag: string): Promise<void> {
  for (const [name, path] of routes) {
    await test.step(`shot ${tag}__${name}`, async () => {
      await page.goto(path, { waitUntil: "domcontentloaded" });
      await page.waitForLoadState("networkidle").catch(() => undefined);
      await page.waitForTimeout(900); // charts/KaTeX/settle
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
      const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
      expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
      const diag = await page.evaluate(() => ({
        dataTheme: document.documentElement.getAttribute("data-theme"),
        bodyBg: getComputedStyle(document.body).backgroundColor,
        bodyColor: getComputedStyle(document.body).color,
      }));
      await fsp.appendFile(
        `${SHOTS}/diagnostics.jsonl`,
        JSON.stringify({ shot: `${tag}__${name}`, overflow, bodyHeight, ...diag }) + "\n",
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
        await setTheme(context, theme);
        await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`);
      });
    });

    test.describe(`admin ${theme} ${vpName}`, () => {
      test(`capture admin routes`, async ({ context, page }) => {
        test.setTimeout(300_000);
        await page.setViewportSize(vp);
        await loginAdmin(context);
        await setTheme(context, theme);
        await captureRoutes(page, ADMIN_ROUTES, `${theme}__${vpName}`);
      });
    });
  }
}
