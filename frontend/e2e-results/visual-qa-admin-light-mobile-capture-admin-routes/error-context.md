# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: visual-qa.spec.ts >> admin light mobile >> capture admin routes
- Location: e2e/visual-qa.spec.ts:238:7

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
Error: theme applied via UI (admin/light)

expect(received).toBe(expected) // Object.is equality

Expected: "light"
Received: null
```

```
Error: theme applied via UI (admin/light)

expect(received).toBe(expected) // Object.is equality

Expected: "light"
Received: null
```

```
Error: theme applied via UI (admin/light)

expect(received).toBe(expected) // Object.is equality

Expected: "light"
Received: null
```

```
Error: theme applied via UI (admin/light)

expect(received).toBe(expected) // Object.is equality

Expected: "light"
Received: null
```

```
Error: theme applied via UI (admin/light)

expect(received).toBe(expected) // Object.is equality

Expected: "light"
Received: null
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
  127 |     if (mode === theme) return;
  128 |     const btn =
  129 |       role === "student"
  130 |         ? page.locator("button.theme-toggle").first()
  131 |         : page.locator('button[aria-label="تغییر سریع حالت رنگ"]').first();
  132 |     try {
  133 |       await btn.click({ timeout: 3000 });
  134 |     } catch {
  135 |       // Page without the theme control (immersive/standalone view) — record the
  136 |       // mismatch through the soft assertion below and continue the sweep.
  137 |       break;
  138 |     }
  139 |     await page.waitForTimeout(450);
  140 |   }
  141 |   const applied = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
> 142 |   expect.soft(applied, `theme applied via UI (${role}/${theme})`).toBe(theme);
      |                                                                   ^ Error: theme applied via UI (admin/light)
  143 | }
  144 | 
  145 | async function captureRoutes(
  146 |   page: Page,
  147 |   routes: Array<[string, string]>,
  148 |   tag: string,
  149 |   role: "student" | "admin",
  150 |   theme: "light" | "dark"
  151 | ): Promise<void> {
  152 |   let first = true;
  153 |   for (const [name, path] of routes) {
  154 |     await test.step(`shot ${tag}__${name}`, async () => {
  155 |       await page.goto(path, { waitUntil: "domcontentloaded" });
  156 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  157 |       await page.waitForTimeout(500);
  158 |       let themeReapplied = false;
  159 |       if (first) {
  160 |         first = false;
  161 |         await setThemeViaUi(page, theme, role);
  162 |         await page.waitForTimeout(350);
  163 |       } else {
  164 |         const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  165 |         if (mode !== theme) {
  166 |           // Known app bug (visual QA finding): the theme does not persist across
  167 |           // in-app navigation. Re-apply through the real UI toggle and flag it.
  168 |           themeReapplied = true;
  169 |           await setThemeViaUi(page, theme, role);
  170 |           await page.waitForTimeout(350);
  171 |         }
  172 |       }
  173 |       const overflow = await page.evaluate(
  174 |         () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  175 |       );
  176 |       expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
  177 |       const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
  178 |       expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
  179 |       const diag = await page.evaluate(() => {
  180 |         const vw = document.documentElement.clientWidth;
  181 |         const wide = Array.from(document.querySelectorAll("body *"))
  182 |           .filter((el) => el.getBoundingClientRect().right > vw + 2 || el.getBoundingClientRect().left < -2)
  183 |           .slice(0, 3)
  184 |           .map((el) => {
  185 |             const cls = typeof el.className === "string" ? el.className : "";
  186 |             return `${el.tagName.toLowerCase()}.${cls.split(" ").filter(Boolean).slice(0, 2).join(".")}`;
  187 |           });
  188 |         const cacheRaw = window.localStorage.getItem("darsyar_admin_preferences_cache_v1")
  189 |           ?? window.localStorage.getItem("darsyar_preferences_cache_v1");
  190 |         let cacheTheme = null;
  191 |         try {
  192 |           cacheTheme = JSON.parse(cacheRaw ?? "null")?.appearance?.color_mode ?? null;
  193 |         } catch {
  194 |           cacheTheme = null;
  195 |         }
  196 |         return {
  197 |           dataTheme: document.documentElement.getAttribute("data-theme"),
  198 |           bodyBg: getComputedStyle(document.body).backgroundColor,
  199 |           bodyColor: getComputedStyle(document.body).color,
  200 |           cacheTheme,
  201 |           wide,
  202 |         };
  203 |       });
  204 |       await fsp.appendFile(
  205 |         `${SHOTS}/diagnostics.jsonl`,
  206 |         JSON.stringify({ shot: `${tag}__${name}`, overflow, bodyHeight, themeReapplied, ...diag }) + "\n",
  207 |         "utf8"
  208 |       );
  209 |       await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
  210 |     });
  211 |   }
  212 | }
  213 | 
  214 | test.describe("landing", () => {
  215 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  216 |     test(`public landing ${vpName}`, async ({ page }) => {
  217 |       await page.setViewportSize(vp);
  218 |       await page.goto("/", { waitUntil: "domcontentloaded" });
  219 |       await page.waitForLoadState("networkidle").catch(() => undefined);
  220 |       await page.waitForTimeout(600);
  221 |       await page.screenshot({ path: `${SHOTS}/landing__${vpName}__landing.png`, fullPage: true });
  222 |     });
  223 |   }
  224 | });
  225 | 
  226 | for (const theme of ["light", "dark"] as const) {
  227 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  228 |     test.describe(`student ${theme} ${vpName}`, () => {
  229 |       test(`capture student routes`, async ({ context, page }) => {
  230 |         test.setTimeout(300_000);
  231 |         await page.setViewportSize(vp);
  232 |         await loginStudent(context);
  233 |         await captureRoutes(page, STUDENT_ROUTES, `${theme}__${vpName}`, "student", theme);
  234 |       });
  235 |     });
  236 | 
  237 |     test.describe(`admin ${theme} ${vpName}`, () => {
  238 |       test(`capture admin routes`, async ({ context, page }) => {
  239 |         test.setTimeout(300_000);
  240 |         await page.setViewportSize(vp);
  241 |         await loginAdmin(context);
  242 |         await captureRoutes(page, ADMIN_ROUTES, `${theme}__${vpName}`, "admin", theme);
```