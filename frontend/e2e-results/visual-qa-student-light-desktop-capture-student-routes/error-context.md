# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: visual-qa.spec.ts >> student light desktop >> capture student routes
- Location: e2e/visual-qa.spec.ts:158:7

# Error details

```
Error: preferences PUT (light) → 403

expect(received).toBeTruthy()

Received: false
```

# Page snapshot

```yaml
- generic [active] [ref=f21e1]:
  - generic [ref=f21e2]:
    - banner [ref=f21e3]:
      - generic [ref=f21e4]:
        - generic [ref=f21e5]:
          - link "بازگشت به کلاس درس" [ref=f21e6] [cursor=pointer]:
            - /url: /app
          - link "د درسیار حساب کاربری" [ref=f21e11] [cursor=pointer]:
            - /url: /app
            - generic [ref=f21e12]: د
            - generic [ref=f21e13]:
              - generic [ref=f21e14]: درسیار
              - generic [ref=f21e15]: حساب کاربری
        - navigation "حساب کاربری" [ref=f21e16]:
          - link "ارتقای پلن" [ref=f21e17] [cursor=pointer]:
            - /url: /app/account/upgrade
          - link "صورتحساب" [ref=f21e21] [cursor=pointer]:
            - /url: /app/account/billing
          - link "مصرف AI" [ref=f21e28] [cursor=pointer]:
            - /url: /app/account/usage
          - link "پروفایل" [ref=f21e32] [cursor=pointer]:
            - /url: /app/account/profile
          - link "تنظیمات" [ref=f21e37] [cursor=pointer]:
            - /url: /app/account/settings/general
          - link "کمک" [ref=f21e42] [cursor=pointer]:
            - /url: /app/account/help
        - generic [ref=f21e47]:
          - generic [ref=f21e48]:
            - generic [ref=f21e49]: د
            - generic [ref=f21e51]: دانش‌آموز آزمون
            - button "خروج از حساب کاربری" [ref=f21e52] [cursor=pointer]
          - button "مرکز اعلان‌ها" [ref=f21e58] [cursor=pointer]
          - button "باز کردن جستجوی سریع" [ref=f21e62] [cursor=pointer]:
            - generic [ref=f21e66]: جستجوی سریع...
            - generic [ref=f21e67]: /
    - main [ref=f21e68]:
      - generic [ref=f21e69]:
        - generic [ref=f21e70]:
          - heading "گزارش مصرف هوش مصنوعی" [level=1] [ref=f21e71]
          - paragraph [ref=f21e72]: مصرف واقعی AI Credit و توکن‌ها به تفکیک هر قابلیت و مدل.
        - generic [ref=f21e73]:
          - link "دفترکل و صورتحساب" [ref=f21e74] [cursor=pointer]:
            - /url: /app/account/billing
          - button "به‌روزرسانی" [ref=f21e77] [cursor=pointer]
        - table [ref=f21e84]:
          - rowgroup [ref=f21e85]:
            - row [ref=f21e86]:
              - columnheader "قابلیت" [ref=f21e87]
              - columnheader "مدل" [ref=f21e88]
              - columnheader "توکن (ورودی/خروجی)" [ref=f21e89]
              - columnheader "کردیت مصرف‌شده" [ref=f21e90]
              - columnheader "هزینه واقعی" [ref=f21e91]
          - rowgroup [ref=f21e92]:
            - row [ref=f21e93]:
              - cell "هنوز مصرفی ثبت نشده است." [ref=f21e94]
  - alert [ref=f21e95]
```

# Test source

```ts
  16  | const STUDENT_PHONE = process.env.QA_STUDENT_PHONE ?? "09120000002";
  17  | const STUDENT_PASSWORD = process.env.QA_STUDENT_PASSWORD ?? "QaVisualPass1";
  18  | const ADMIN_USERNAME = process.env.QA_ADMIN_USERNAME ?? "admin";
  19  | const ADMIN_PASSWORD = process.env.QA_ADMIN_PASSWORD ?? "QaAdminPass1";
  20  | 
  21  | const PREFS_KEY = "darsyar_preferences_cache_v1";
  22  | const ADMIN_PREFS_KEY = "darsyar_admin_preferences_cache_v1";
  23  | const ADMIN_TOKEN_KEY = "iran_tutor_admin_token";
  24  | 
  25  | const VIEWPORTS: Record<string, { width: number; height: number }> = {
  26  |   desktop: { width: 1280, height: 900 },
  27  |   mobile: { width: 390, height: 844 },
  28  | };
  29  | 
  30  | const STUDENT_ROUTES: Array<[string, string]> = [
  31  |   ["app-dashboard", "/app"],
  32  |   ["app-teacher", "/app/teacher"],
  33  |   ["app-study", "/app/study/1"],
  34  |   ["app-flashcards", "/app/flashcards"],
  35  |   ["app-exams", "/app/exams"],
  36  |   ["app-deep-solve", "/app/deep-solve"],
  37  |   ["app-mistakes", "/app/mistakes"],
  38  |   ["app-mastery", "/app/mastery"],
  39  |   ["app-notebook", "/app/notebook"],
  40  |   ["app-living-book", "/app/living-book"],
  41  |   ["app-podcast", "/app/podcast"],
  42  |   ["app-progress", "/app/progress"],
  43  |   ["app-analytics", "/app/analytics"],
  44  |   ["app-planner", "/app/planner"],
  45  |   ["app-classes", "/app/classes"],
  46  |   ["app-notifications", "/app/notifications"],
  47  |   ["app-parent", "/app/parent"],
  48  |   ["app-parent-school", "/app/parent/school"],
  49  |   ["app-account-profile", "/app/account/profile"],
  50  |   ["app-account-appearance", "/app/account/settings/appearance"],
  51  |   ["app-account-billing", "/app/account/billing"],
  52  |   ["app-account-usage", "/app/account/usage"],
  53  | ];
  54  | 
  55  | const ADMIN_ROUTES: Array<[string, string]> = [
  56  |   ["admin-overview", "/admin"],
  57  |   ["admin-users", "/admin?tab=users"],
  58  |   ["admin-credits", "/admin?tab=credits"],
  59  |   ["admin-sms", "/admin?tab=sms"],
  60  |   ["admin-exams", "/admin?tab=exams"],
  61  |   ["admin-rag", "/admin?tab=rag"],
  62  |   ["admin-agents", "/admin?tab=agents"],
  63  |   ["admin-widgets", "/admin?tab=widgets"],
  64  |   ["admin-education", "/admin/education"],
  65  |   ["admin-roles", "/admin/roles"],
  66  |   ["admin-providers", "/admin/providers"],
  67  |   ["admin-observability", "/admin/observability"],
  68  | ];
  69  | 
  70  | async function loginStudent(context: BrowserContext): Promise<void> {
  71  |   const res = await context.request.post("/api/v1/auth/login", {
  72  |     data: { phone_number: STUDENT_PHONE, password: STUDENT_PASSWORD },
  73  |   });
  74  |   expect(res.ok(), `student login: ${res.status()}`).toBeTruthy();
  75  | }
  76  | 
  77  | async function loginAdmin(context: BrowserContext): Promise<void> {
  78  |   const res = await context.request.post("/api/v1/admin/auth/login", {
  79  |     data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  80  |   });
  81  |   expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  82  |   const body = (await res.json()) as { token?: string; access_token?: string };
  83  |   const token = body.token ?? body.access_token ?? "";
  84  |   expect(token.length, "admin token present").toBeGreaterThan(0);
  85  |   await context.addInitScript(
  86  |     ({ key, value }) => {
  87  |       window.sessionStorage.setItem(key, value);
  88  |     },
  89  |     { key: ADMIN_TOKEN_KEY, value: token }
  90  |   );
  91  | }
  92  | 
  93  | /** Merge-appearance theme switch via the real API + warm the client cache. */
  94  | async function setTheme(context: BrowserContext, theme: "light" | "dark"): Promise<void> {
  95  |   const csrfRes = await context.request.get("/api/v1/auth/csrf");
  96  |   const csrf = ((await csrfRes.json().catch(() => ({}))) as { csrf_token?: string }).csrf_token ?? "";
  97  |   const current = (await (await context.request.get("/api/v1/account/preferences")).json()) as {
  98  |     preferences: Record<string, unknown>;
  99  |   };
  100 |   const prefs = {
  101 |     ...current.preferences,
  102 |     appearance: {
  103 |       ...((current.preferences.appearance ?? {}) as Record<string, unknown>),
  104 |       color_mode: theme,
  105 |     },
  106 |   };
  107 |   const res = await context.request.put("/api/v1/account/preferences", {
  108 |     headers: {
  109 |       "X-CSRF-Token": csrf,
  110 |       "X-CSRFToken": csrf,
  111 |       "X-XSRF-TOKEN": csrf,
  112 |       Origin: BASE,
  113 |     },
  114 |     data: prefs,
  115 |   });
> 116 |   expect.soft(res.ok(), `preferences PUT (${theme}) → ${res.status()}`).toBeTruthy();
      |                                                                         ^ Error: preferences PUT (light) → 403
  117 |   await context.addInitScript(
  118 |     ({ key, adminKey, value }) => {
  119 |       window.localStorage.setItem(key, JSON.stringify(value));
  120 |       window.localStorage.setItem(adminKey, JSON.stringify(value));
  121 |     },
  122 |     { key: PREFS_KEY, adminKey: ADMIN_PREFS_KEY, value: prefs }
  123 |   );
  124 | }
  125 | 
  126 | async function captureRoutes(page: Page, routes: Array<[string, string]>, tag: string): Promise<void> {
  127 |   for (const [name, path] of routes) {
  128 |     await test.step(`shot ${tag}__${name}`, async () => {
  129 |       await page.goto(path, { waitUntil: "domcontentloaded" });
  130 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  131 |       await page.waitForTimeout(900); // charts/KaTeX/settle
  132 |       const overflow = await page.evaluate(
  133 |         () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  134 |       );
  135 |       expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
  136 |       const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
  137 |       expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
  138 |       await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
  139 |     });
  140 |   }
  141 | }
  142 | 
  143 | test.describe("landing", () => {
  144 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  145 |     test(`public landing ${vpName}`, async ({ page }) => {
  146 |       await page.setViewportSize(vp);
  147 |       await page.goto("/", { waitUntil: "domcontentloaded" });
  148 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  149 |       await page.waitForTimeout(600);
  150 |       await page.screenshot({ path: `${SHOTS}/landing__${vpName}__landing.png`, fullPage: true });
  151 |     });
  152 |   }
  153 | });
  154 | 
  155 | for (const theme of ["light", "dark"] as const) {
  156 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  157 |     test.describe(`student ${theme} ${vpName}`, () => {
  158 |       test(`capture student routes`, async ({ context, page }) => {
  159 |         test.setTimeout(300_000);
  160 |         await page.setViewportSize(vp);
  161 |         await loginStudent(context);
  162 |         await setTheme(context, theme);
  163 |         await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`);
  164 |       });
  165 |     });
  166 | 
  167 |     test.describe(`admin ${theme} ${vpName}`, () => {
  168 |       test(`capture admin routes`, async ({ context, page }) => {
  169 |         test.setTimeout(300_000);
  170 |         await page.setViewportSize(vp);
  171 |         await loginAdmin(context);
  172 |         await setTheme(context, theme);
  173 |         await captureRoutes(page, ADMIN_ROUTES, `${theme}__${vpName}`);
  174 |       });
  175 |     });
  176 |   }
  177 | }
  178 | 
```