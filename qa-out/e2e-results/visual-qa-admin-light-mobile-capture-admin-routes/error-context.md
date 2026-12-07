# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: visual-qa.spec.ts >> admin light mobile >> capture admin routes
- Location: e2e/visual-qa.spec.ts:336:7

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
  114 |       try {
  115 |         window.sessionStorage.setItem(key, value);
  116 |       } catch {
  117 |         /* ignore */
  118 |       }
  119 |     },
  120 |     { key: USER_TOKEN_KEY, value: token }
  121 |   );
  122 |   return token;
  123 | }
  124 | 
  125 | async function loginAdmin(context: BrowserContext): Promise<string> {
  126 |   const res = await context.request.post("/api/v1/admin/auth/login", {
  127 |     data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
  128 |   });
  129 |   expect(res.ok(), `admin login: ${res.status()}`).toBeTruthy();
  130 |   const body = (await res.json()) as { token?: string };
  131 |   const token = typeof body.token === "string" ? body.token : "";
  132 |   expect.soft(token.length, "admin token present").toBeGreaterThan(0);
  133 |   await context.addInitScript(
  134 |     ({ key, value }) => {
  135 |       try {
  136 |         window.sessionStorage.setItem(key, value);
  137 |       } catch {
  138 |         /* ignore */
  139 |       }
  140 |     },
  141 |     { key: ADMIN_TOKEN_KEY, value: token }
  142 |   );
  143 |   return token;
  144 | }
  145 | 
  146 | /**
  147 |  * Theme via the account preferences API with token auth (CSRF-exempt) — the
  148 |  * exact save path the appearance settings page uses. Also warms the client
  149 |  * cache so the first paint matches.
  150 |  */
  151 | async function setUserTheme(context: BrowserContext, token: string, theme: "light" | "dark"): Promise<void> {
  152 |   let prefs: Record<string, unknown> = { appearance: { color_mode: theme } };
  153 |   try {
  154 |     const curRes = await context.request.get("/api/v1/account/preferences", {
  155 |       headers: userAuthHeaders(token),
  156 |     });
  157 |     const current = (await curRes.json()) as { preferences?: Record<string, unknown> };
  158 |     const raw = current?.preferences ?? {};
  159 |     prefs = {
  160 |       ...raw,
  161 |       appearance: {
  162 |         ...((raw.appearance ?? {}) as Record<string, unknown>),
  163 |         color_mode: theme,
  164 |       },
  165 |     };
  166 |   } catch {
  167 |     /* best effort */
  168 |   }
  169 |   const csrfRes = await context.request.get("/api/v1/auth/csrf", { headers: userAuthHeaders(token) });
  170 |   const csrf = ((await csrfRes.json().catch(() => ({}))) as { csrf_token?: string }).csrf_token ?? "";
  171 |   const res = await context.request.put("/api/v1/account/preferences", {
  172 |     headers: {
  173 |       ...userAuthHeaders(token),
  174 |       "X-CSRF-Token": csrf,
  175 |       "Content-Type": "application/json",
  176 |     },
  177 |     data: prefs,
  178 |   });
  179 |   expect.soft(res.ok(), `preferences PUT (${theme}) → ${res.status()}`).toBeTruthy();
  180 |   await context.addInitScript(
  181 |     ({ key, value }) => {
  182 |       try {
  183 |         window.localStorage.setItem(key, JSON.stringify(value));
  184 |       } catch {
  185 |         /* ignore */
  186 |       }
  187 |     },
  188 |     { key: PREFS_KEY, value: prefs }
  189 |   );
  190 | }
  191 | 
  192 | /**
  193 |  * Switch theme through the app's own quick control (student toggle / admin
  194 |  * chip) and verify the resulting document data-theme afterwards.
  195 |  */
  196 | async function setThemeViaUi(page: Page, theme: "light" | "dark", role: "student" | "admin"): Promise<void> {
  197 |   for (let i = 0; i < 4; i++) {
  198 |     const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  199 |     if (mode === theme) return;
  200 |     const btn =
  201 |       role === "student"
  202 |         ? page.locator("button.theme-toggle").first()
  203 |         : page.locator('button[aria-label="تغییر سریع حالت رنگ"]').first();
  204 |     try {
  205 |       await btn.click({ timeout: 3000 });
  206 |     } catch {
  207 |       // Page without the theme control (immersive/standalone view) — record the
  208 |       // mismatch through the soft assertion below and continue the sweep.
  209 |       break;
  210 |     }
  211 |     await page.waitForTimeout(450);
  212 |   }
  213 |   const applied = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
> 214 |   expect.soft(applied, `theme applied via UI (${role}/${theme})`).toBe(theme);
      |                                                                   ^ Error: theme applied via UI (admin/light)
  215 | }
  216 | 
  217 | async function captureRoutes(
  218 |   page: Page,
  219 |   routes: Array<[string, string]>,
  220 |   tag: string,
  221 |   role: Role,
  222 |   theme: "light" | "dark"
  223 | ): Promise<void> {
  224 |   const pageErrors: string[] = [];
  225 |   page.on("pageerror", (err) => pageErrors.push(`pageerror: ${String(err).slice(0, 200)}`));
  226 |   page.on("console", (msg) => {
  227 |     if (msg.type() === "error") pageErrors.push(`console: ${msg.text().slice(0, 160)}`);
  228 |   });
  229 | 
  230 |   let first = true;
  231 |   for (const [name, path] of routes) {
  232 |     await test.step(`shot ${tag}__${name}`, async () => {
  233 |       let gotoError: string | null = null;
  234 |       try {
  235 |         await page.goto(path, { waitUntil: "domcontentloaded" });
  236 |         await page.waitForLoadState("networkidle").catch(() => undefined);
  237 |       } catch (err) {
  238 |         gotoError = String(err).slice(0, 200);
  239 |       }
  240 |       await page.waitForTimeout(500);
  241 |       let themeReapplied = false;
  242 |       if (first) {
  243 |         first = false;
  244 |         if (role === "student" || role === "admin") {
  245 |           await setThemeViaUi(page, theme, role);
  246 |         }
  247 |         await page.waitForTimeout(350);
  248 |       } else if (role === "student" || role === "admin") {
  249 |         const mode = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  250 |         if (mode !== theme) {
  251 |           // Known app bug (visual QA finding): admin theme does not always
  252 |           // persist across in-app navigation. Re-apply through the real UI
  253 |           // toggle and flag it.
  254 |           themeReapplied = true;
  255 |           await setThemeViaUi(page, theme, role);
  256 |           await page.waitForTimeout(350);
  257 |         }
  258 |       }
  259 |       const overflow = await page.evaluate(
  260 |         () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  261 |       );
  262 |       expect.soft(overflow, `${tag}__${name} horizontal overflow (px)`).toBeLessThanOrEqual(2);
  263 |       const bodyHeight = await page.evaluate(() => document.body.scrollHeight);
  264 |       expect.soft(bodyHeight, `${tag}__${name} body height`).toBeGreaterThan(120);
  265 |       const diag = await page.evaluate(() => {
  266 |         const vw = document.documentElement.clientWidth;
  267 |         const wide = Array.from(document.querySelectorAll("body *"))
  268 |           .filter((el) => el.getBoundingClientRect().right > vw + 2 || el.getBoundingClientRect().left < -2)
  269 |           .slice(0, 3)
  270 |           .map((el) => {
  271 |             const cls = typeof el.className === "string" ? el.className : "";
  272 |             return `${el.tagName.toLowerCase()}.${cls.split(" ").filter(Boolean).slice(0, 2).join(".")}`;
  273 |           });
  274 |         const cacheRaw =
  275 |           window.localStorage.getItem("darsyar_admin_preferences_cache_v1") ??
  276 |           window.localStorage.getItem("darsyar_preferences_cache_v1");
  277 |         let cacheTheme = null;
  278 |         try {
  279 |           cacheTheme = JSON.parse(cacheRaw ?? "null")?.appearance?.color_mode ?? null;
  280 |         } catch {
  281 |           cacheTheme = null;
  282 |         }
  283 |         return {
  284 |           dataTheme: document.documentElement.getAttribute("data-theme"),
  285 |           bodyBg: getComputedStyle(document.body).backgroundColor,
  286 |           bodyColor: getComputedStyle(document.body).color,
  287 |           cacheTheme,
  288 |           url: location.href.slice(0, 120),
  289 |           title: document.title.slice(0, 60),
  290 |           text: (document.body?.innerText ?? "").replace(/\s+/g, " ").slice(0, 90),
  291 |           wide,
  292 |         };
  293 |       });
  294 |       await fsp.appendFile(
  295 |         `${SHOTS}/diagnostics.jsonl`,
  296 |         JSON.stringify({
  297 |           shot: `${tag}__${name}`,
  298 |           overflow,
  299 |           bodyHeight,
  300 |           themeReapplied,
  301 |           gotoError,
  302 |           pageErrors: pageErrors.splice(0),
  303 |           ...diag,
  304 |         }) + "\n",
  305 |         "utf8"
  306 |       );
  307 |       await page.screenshot({ path: `${SHOTS}/${tag}__${name}.png`, fullPage: true });
  308 |     });
  309 |   }
  310 | }
  311 | 
  312 | test.describe("landing", () => {
  313 |   for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
  314 |     test(`public landing ${vpName}`, async ({ page }) => {
```