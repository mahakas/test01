# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: visual-qa.spec.ts >> admin light desktop >> capture admin routes
- Location: e2e/visual-qa.spec.ts:194:7

# Error details

```
Error: preferences PUT (light) → 403

expect(received).toBeTruthy()

Received: false
```

# Page snapshot

```yaml
- generic [active] [ref=f11e1]:
  - main [ref=f11e2]:
    - generic [ref=f11e3]:
      - generic [ref=f11e4]: درسیار · مدیریت
      - navigation "بخش‌های مدیریت" [ref=f11e9]:
        - link "پنل اصلی" [ref=f11e10] [cursor=pointer]:
          - /url: /admin
        - link "نظام آموزشی" [ref=f11e13] [cursor=pointer]:
          - /url: /admin/education
        - link "ارائه‌دهنده‌ها" [ref=f11e17] [cursor=pointer]:
          - /url: /admin/providers
        - link "نقش‌ها و سهمیه‌ها" [ref=f11e21] [cursor=pointer]:
          - /url: /admin/roles
        - link "شفافیت" [ref=f11e27] [cursor=pointer]:
          - /url: /admin/observability
      - button "خروج" [ref=f11e31] [cursor=pointer]
    - generic [ref=f11e35]:
      - generic [ref=f11e37]:
        - heading "مرکز شفافیت کامل (Glass-Box)" [level=1] [ref=f11e38]
        - paragraph [ref=f11e39]: هر فراخوانی هوش مصنوعی، پرامپت، پاسخ، منابع کتاب، توکن، هزینه و تأخیر — همه قابل بازبینی.
      - generic [ref=f11e40]: دسترسی محافظت‌شده · همهٔ کلیدهای API رمزنگاری‌شده ذخیره می‌شوند و هرگز در پاسخ‌های API بازگردانده نمی‌شوند.
      - generic [ref=f11e45]:
        - generic [ref=f11e46]:
          - generic [ref=f11e47]:
            - heading "گفت‌وگوهای سطل بازیافت (حذف نرم)" [level=3] [ref=f11e48]
            - generic [ref=f11e52]: "مجموع: ۰"
          - paragraph [ref=f11e53]: گفت‌وگوی حذف‌شده‌ای وجود ندارد.
        - generic [ref=f11e54]:
          - generic [ref=f11e55]:
            - generic [ref=f11e56]:
              - heading "مرکز شفافیت کامل (Glass-Box)" [level=2] [ref=f11e57]
              - paragraph [ref=f11e58]: هر فراخوانی هوش مصنوعی با پرامپت، پاسخ، منابع کتاب، توکن، هزینه و تأخیر ثبت می‌شود. هیچ درخواستی از دید مدیر پنهان نیست.
            - generic [ref=f11e59]:
              - generic [ref=f11e60]:
                - text: "بازه:"
                - combobox "بازه:" [ref=f11e61]:
                  - option "۱ روز"
                  - option "۷ روز" [selected]
                  - option "۳۰ روز"
                  - option "۹۰ روز"
              - button "بازخوانی" [ref=f11e62] [cursor=pointer]
          - generic [ref=f11e68]:
            - generic [ref=f11e74]:
              - generic [ref=f11e75]: تعداد فراخوانی
              - generic [ref=f11e76]: ۰
            - generic [ref=f11e82]:
              - generic [ref=f11e83]: توکن ورودی / خروجی
              - generic [ref=f11e84]: ۰ / ۰
            - generic [ref=f11e90]:
              - generic [ref=f11e91]: هزینهٔ تخمینی (دلار)
              - generic [ref=f11e92]: $0.0000
            - generic [ref=f11e97]:
              - generic [ref=f11e98]: خطا / علامت‌خورده
              - generic [ref=f11e99]: 0 / 0
        - generic [ref=f11e100]:
          - generic [ref=f11e102]:
            - heading "گزارش فراخوانی‌ها" [level=2] [ref=f11e103]
            - paragraph [ref=f11e104]: فیلتر بر اساس قابلیت، وضعیت، کاربر و رکوردهای علامت‌خورده.
          - generic [ref=f11e108]:
            - generic [ref=f11e109]:
              - generic [ref=f11e110]: قابلیت
              - combobox "قابلیت" [ref=f11e111]:
                - option "همه" [selected]
                - option "گفت‌وگو"
                - option "حل تمرین"
                - option "آزمون"
                - option "خواندن تصویر"
                - option "گفتار به متن"
                - option "بردارسازی"
                - option "جست‌وجوی برداری"
                - option "پردازش کتاب"
                - option "فلش‌کارت"
            - generic [ref=f11e112]:
              - generic [ref=f11e113]: وضعیت
              - combobox "وضعیت" [ref=f11e114]:
                - option "همه" [selected]
                - option "موفق"
                - option "خطا"
                - option "مسدود"
                - option "علامت‌خورده"
            - generic [ref=f11e115]:
              - generic [ref=f11e116]: شناسهٔ کاربر
              - textbox "شناسهٔ کاربر" [ref=f11e117]:
                - /placeholder: user id
            - button "فقط علامت‌خورده‌ها" [ref=f11e118] [cursor=pointer]
          - generic [ref=f11e121]:
            - generic [ref=f11e126]: رکوردی با این فیلترها پیدا نشد
            - generic [ref=f11e127]: پس از اولین فراخوانی هوش مصنوعی، رکوردها اینجا نمایش داده می‌شوند.
  - alert [ref=f11e128]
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
  86  | }
  87  | 
  88  | async function loginAdmin(context: BrowserContext): Promise<void> {
  89  |   const res = await context.request.post("/api/v1/admin/auth/login", {
  90  |     data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  91  |   });
  92  |   expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  93  |   const body = (await res.json()) as { token?: string; access_token?: string };
  94  |   const token = body.token ?? body.access_token ?? "";
  95  |   expect(token.length, "admin token present").toBeGreaterThan(0);
  96  |   await context.addInitScript(
  97  |     ({ key, value }) => {
  98  |       window.sessionStorage.setItem(key, value);
  99  |     },
  100 |     { key: ADMIN_TOKEN_KEY, value: token }
  101 |   );
  102 | }
  103 | 
  104 | /** Merge-appearance theme switch via the real API + warm the client cache. */
  105 | async function setTheme(context: BrowserContext, theme: "light" | "dark"): Promise<void> {
  106 |   const csrfRes = await context.request.get("/api/v1/auth/csrf");
  107 |   const csrf = ((await csrfRes.json().catch(() => ({}))) as { csrf_token?: string }).csrf_token ?? "";
  108 |   let prefs: Record<string, unknown> = { appearance: { color_mode: theme } };
  109 |   try {
  110 |     const curRes = await context.request.get("/api/v1/account/preferences");
  111 |     const current = (await curRes.json()) as { preferences?: Record<string, unknown> };
  112 |     const raw = current?.preferences ?? {};
  113 |     prefs = {
  114 |       ...raw,
  115 |       appearance: {
  116 |         ...((raw.appearance ?? {}) as Record<string, unknown>),
  117 |         color_mode: theme,
  118 |       },
  119 |     };
  120 |   } catch {
  121 |     /* best effort — the client cache injection below still applies the theme */
  122 |   }
  123 |   const res = await context.request.put("/api/v1/account/preferences", {
  124 |     headers: {
  125 |       "X-CSRF-Token": csrf,
  126 |       "X-CSRFToken": csrf,
  127 |       "X-XSRF-TOKEN": csrf,
  128 |       Origin: BASE,
  129 |     },
  130 |     data: prefs,
  131 |   });
> 132 |   expect.soft(res.ok(), `preferences PUT (${theme}) → ${res.status()}`).toBeTruthy();
      |                                                                         ^ Error: preferences PUT (light) → 403
  133 |   await context.addInitScript(
  134 |     ({ key, adminKey, value }) => {
  135 |       window.localStorage.setItem(key, JSON.stringify(value));
  136 |       window.localStorage.setItem(adminKey, JSON.stringify(value));
  137 |     },
  138 |     { key: PREFS_KEY, adminKey: ADMIN_PREFS_KEY, value: prefs }
  139 |   );
  140 | }
  141 | 
  142 | async function captureRoutes(page: Page, routes: Array<[string, string]>, tag: string): Promise<void> {
  143 |   for (const [name, path] of routes) {
  144 |     await test.step(`shot ${tag}__${name}`, async () => {
  145 |       await page.goto(path, { waitUntil: "domcontentloaded" });
  146 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  147 |       await page.waitForTimeout(900); // charts/KaTeX/settle
  148 |       const overflow = await page.evaluate(
  149 |         () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  150 |       );
  151 |       expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
  152 |       const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
  153 |       expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
  154 |       const diag = await page.evaluate(() => ({
  155 |         dataTheme: document.documentElement.getAttribute("data-theme"),
  156 |         bodyBg: getComputedStyle(document.body).backgroundColor,
  157 |         bodyColor: getComputedStyle(document.body).color,
  158 |       }));
  159 |       await fsp.appendFile(
  160 |         `${SHOTS}/diagnostics.jsonl`,
  161 |         JSON.stringify({ shot: `${tag}__${name}`, overflow, bodyHeight, ...diag }) + "\n",
  162 |         "utf8"
  163 |       );
  164 |       await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
  165 |     });
  166 |   }
  167 | }
  168 | 
  169 | test.describe("landing", () => {
  170 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  171 |     test(`public landing ${vpName}`, async ({ page }) => {
  172 |       await page.setViewportSize(vp);
  173 |       await page.goto("/", { waitUntil: "domcontentloaded" });
  174 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  175 |       await page.waitForTimeout(600);
  176 |       await page.screenshot({ path: `${SHOTS}/landing__${vpName}__landing.png`, fullPage: true });
  177 |     });
  178 |   }
  179 | });
  180 | 
  181 | for (const theme of ["light", "dark"] as const) {
  182 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  183 |     test.describe(`student ${theme} ${vpName}`, () => {
  184 |       test(`capture student routes`, async ({ context, page }) => {
  185 |         test.setTimeout(300_000);
  186 |         await page.setViewportSize(vp);
  187 |         await loginStudent(context);
  188 |         await setTheme(context, theme);
  189 |         await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`);
  190 |       });
  191 |     });
  192 | 
  193 |     test.describe(`admin ${theme} ${vpName}`, () => {
  194 |       test(`capture admin routes`, async ({ context, page }) => {
  195 |         test.setTimeout(300_000);
  196 |         await page.setViewportSize(vp);
  197 |         await loginAdmin(context);
  198 |         await setTheme(context, theme);
  199 |         await captureRoutes(page, ADMIN_ROUTES, `${theme}__${vpName}`);
  200 |       });
  201 |     });
  202 |   }
  203 | }
  204 | 
```