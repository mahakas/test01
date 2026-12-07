# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: visual-qa.spec.ts >> admin light mobile >> capture admin routes
- Location: e2e/visual-qa.spec.ts:232:7

# Error details

```
Error: light__mobile__admin-overview horizontal overflow (px)

expect(received).toBeLessThanOrEqual(expected)

Expected: <= 2
Received:    57
```

```
Error: light__mobile__admin-users horizontal overflow (px)

expect(received).toBeLessThanOrEqual(expected)

Expected: <= 2
Received:    280
```

```
TimeoutError: locator.click: Timeout 5000ms exceeded.
Call log:
  - waiting for locator('button[aria-label="تغییر سریع حالت رنگ"]').first()

```

# Page snapshot

```yaml
- generic [ref=f4e3]:
  - heading "This page couldn’t load" [level=1] [ref=f4e6]
  - paragraph [ref=f4e7]: Reload to try again, or go back.
  - generic [ref=f4e8]:
    - button "Reload" [ref=f4e10] [cursor=pointer]
    - button "Back" [ref=f4e11] [cursor=pointer]
```

# Test source

```ts
  32  |   ["app-dashboard", "/app"],
  33  |   ["app-teacher", "/app/teacher"],
  34  |   ["app-study", "/app/study/1"],
  35  |   ["app-flashcards", "/app/flashcards"],
  36  |   ["app-exams", "/app/exams"],
  37  |   ["app-deep-solve", "/app/deep-solve"],
  38  |   ["app-mistakes", "/app/mistakes"],
  39  |   ["app-mastery", "/app/mastery"],
  40  |   ["app-notebook", "/app/notebook"],
  41  |   ["app-living-book", "/app/living-book"],
  42  |   ["app-podcast", "/app/podcast"],
  43  |   ["app-progress", "/app/progress"],
  44  |   ["app-analytics", "/app/analytics"],
  45  |   ["app-planner", "/app/planner"],
  46  |   ["app-classes", "/app/classes"],
  47  |   ["app-notifications", "/app/notifications"],
  48  |   ["app-parent", "/app/parent"],
  49  |   ["app-parent-school", "/app/parent/school"],
  50  |   ["app-account-profile", "/app/account/profile"],
  51  |   ["app-account-appearance", "/app/account/settings/appearance"],
  52  |   ["app-account-billing", "/app/account/billing"],
  53  |   ["app-account-usage", "/app/account/usage"],
  54  | ];
  55  | 
  56  | const ADMIN_ROUTES: Array<[string, string]> = [
  57  |   ["admin-overview", "/admin"],
  58  |   ["admin-users", "/admin?tab=users"],
  59  |   ["admin-credits", "/admin?tab=credits"],
  60  |   ["admin-sms", "/admin?tab=sms"],
  61  |   ["admin-exams", "/admin?tab=exams"],
  62  |   ["admin-rag", "/admin?tab=rag"],
  63  |   ["admin-agents", "/admin?tab=agents"],
  64  |   ["admin-widgets", "/admin?tab=widgets"],
  65  |   ["admin-education", "/admin/education"],
  66  |   ["admin-roles", "/admin/roles"],
  67  |   ["admin-providers", "/admin/providers"],
  68  |   ["admin-observability", "/admin/observability"],
  69  | ];
  70  | 
  71  | async function loginStudent(context: BrowserContext): Promise<void> {
  72  |   const res = await context.request.post("/api/v1/auth/login", {
  73  |     data: { phone_number: STUDENT_PHONE, password: STUDENT_PASSWORD },
  74  |   });
  75  |   expect(res.ok(), `student login: ${res.status()}`).toBeTruthy();
  76  |   const body = (await res.json()) as { token?: string };
  77  |   const token = typeof body.token === "string" ? body.token : "";
  78  |   expect.soft(token.length, "student session token present").toBeGreaterThan(0);
  79  |   await context.addInitScript((value) => {
  80  |     try {
  81  |       window.sessionStorage.setItem("iran_tutor_user_token", value);
  82  |     } catch {
  83  |       /* ignore */
  84  |     }
  85  |   }, token);
  86  |   // Warm the client-side preference cache so theme bootstraps are instant.
  87  |   await context.addInitScript(
  88  |     ({ key, value }) => {
  89  |       try {
  90  |         window.localStorage.setItem(key, JSON.stringify(value));
  91  |       } catch {
  92  |         /* ignore */
  93  |       }
  94  |     },
  95  |     { key: PREFS_KEY, value: { appearance: { color_mode: "system" } } }
  96  |   );
  97  | }
  98  | 
  99  | async function loginAdmin(context: BrowserContext): Promise<void> {
  100 |   const res = await context.request.post("/api/v1/admin/auth/login", {
  101 |     data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  102 |   });
  103 |   expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  104 |   const body = (await res.json()) as { token?: string };
  105 |   const token = typeof body.token === "string" ? body.token : "";
  106 |   expect.soft(token.length, "admin token present").toBeGreaterThan(0);
  107 |   await context.addInitScript(
  108 |     ({ key, value }) => {
  109 |       try {
  110 |         window.sessionStorage.setItem(key, value);
  111 |       } catch {
  112 |         /* ignore */
  113 |       }
  114 |     },
  115 |     { key: ADMIN_TOKEN_KEY, value: token }
  116 |   );
  117 | }
  118 | 
  119 | /**
  120 |  * Switch theme exactly like a real user: the student quick toggle
  121 |  * (.theme-toggle) or the admin quick chip (aria-label "تغییر سریع حالت رنگ").
  122 |  * Verifies the resulting document data-theme afterwards.
  123 |  */
  124 | async function setThemeViaUi(page: Page, theme: "light" | "dark", role: "student" | "admin"): Promise<void> {
  125 |   for (let i = 0; i < 4; i++) {
  126 |     const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  127 |     if (mode === theme) break;
  128 |     const btn =
  129 |       role === "student"
  130 |         ? page.locator("button.theme-toggle").first()
  131 |         : page.locator('button[aria-label="تغییر سریع حالت رنگ"]').first();
> 132 |     await btn.click({ timeout: 5000 });
      |               ^ TimeoutError: locator.click: Timeout 5000ms exceeded.
  133 |     await page.waitForTimeout(450);
  134 |   }
  135 |   const applied = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  136 |   expect.soft(applied, `theme applied via UI (${role}/${theme})`).toBe(theme);
  137 | }
  138 | 
  139 | async function captureRoutes(
  140 |   page: Page,
  141 |   routes: Array<[string, string]>,
  142 |   tag: string,
  143 |   role: "student" | "admin",
  144 |   theme: "light" | "dark"
  145 | ): Promise<void> {
  146 |   let first = true;
  147 |   for (const [name, path] of routes) {
  148 |     await test.step(`shot ${tag}__${name}`, async () => {
  149 |       await page.goto(path, { waitUntil: "domcontentloaded" });
  150 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  151 |       await page.waitForTimeout(500);
  152 |       let themeReapplied = false;
  153 |       if (first) {
  154 |         first = false;
  155 |         await setThemeViaUi(page, theme, role);
  156 |         await page.waitForTimeout(350);
  157 |       } else {
  158 |         const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  159 |         if (mode !== theme) {
  160 |           // Known app bug (visual QA finding): the theme does not persist across
  161 |           // in-app navigation. Re-apply through the real UI toggle and flag it.
  162 |           themeReapplied = true;
  163 |           await setThemeViaUi(page, theme, role);
  164 |           await page.waitForTimeout(350);
  165 |         }
  166 |       }
  167 |       const overflow = await page.evaluate(
  168 |         () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  169 |       );
  170 |       expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
  171 |       const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
  172 |       expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
  173 |       const diag = await page.evaluate(() => {
  174 |         const vw = document.documentElement.clientWidth;
  175 |         const wide = Array.from(document.querySelectorAll("body *"))
  176 |           .filter((el) => el.getBoundingClientRect().right > vw + 2 || el.getBoundingClientRect().left < -2)
  177 |           .slice(0, 3)
  178 |           .map((el) => {
  179 |             const cls = typeof el.className === "string" ? el.className : "";
  180 |             return `${el.tagName.toLowerCase()}.${cls.split(" ").filter(Boolean).slice(0, 2).join(".")}`;
  181 |           });
  182 |         const cacheRaw = window.localStorage.getItem("darsyar_admin_preferences_cache_v1")
  183 |           ?? window.localStorage.getItem("darsyar_preferences_cache_v1");
  184 |         let cacheTheme = null;
  185 |         try {
  186 |           cacheTheme = JSON.parse(cacheRaw ?? "null")?.appearance?.color_mode ?? null;
  187 |         } catch {
  188 |           cacheTheme = null;
  189 |         }
  190 |         return {
  191 |           dataTheme: document.documentElement.getAttribute("data-theme"),
  192 |           bodyBg: getComputedStyle(document.body).backgroundColor,
  193 |           bodyColor: getComputedStyle(document.body).color,
  194 |           cacheTheme,
  195 |           wide,
  196 |         };
  197 |       });
  198 |       await fsp.appendFile(
  199 |         `${SHOTS}/diagnostics.jsonl`,
  200 |         JSON.stringify({ shot: `${tag}__${name}`, overflow, bodyHeight, themeReapplied, ...diag }) + "\n",
  201 |         "utf8"
  202 |       );
  203 |       await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
  204 |     });
  205 |   }
  206 | }
  207 | 
  208 | test.describe("landing", () => {
  209 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  210 |     test(`public landing ${vpName}`, async ({ page }) => {
  211 |       await page.setViewportSize(vp);
  212 |       await page.goto("/", { waitUntil: "domcontentloaded" });
  213 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  214 |       await page.waitForTimeout(600);
  215 |       await page.screenshot({ path: `${SHOTS}/landing__${vpName}__landing.png`, fullPage: true });
  216 |     });
  217 |   }
  218 | });
  219 | 
  220 | for (const theme of ["light", "dark"] as const) {
  221 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  222 |     test.describe(`student ${theme} ${vpName}`, () => {
  223 |       test(`capture student routes`, async ({ context, page }) => {
  224 |         test.setTimeout(300_000);
  225 |         await page.setViewportSize(vp);
  226 |         await loginStudent(context);
  227 |         await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`, "student", theme);
  228 |       });
  229 |     });
  230 | 
  231 |     test.describe(`admin ${theme} ${vpName}`, () => {
  232 |       test(`capture admin routes`, async ({ context, page }) => {
```