# Visual QA Report — درسیار (Darsyar)
**Phase F — Real browser screenshots (before/after) · 2026-12-07**

Method: GitHub Actions Playwright (Chromium) — local browser installs and
Codespaces are network-blocked in this environment (documented in the session
audit). One workflow (`visual-qa.yml`, `workflow_dispatch`) captures two
snapshots per run: **before** = `main` @ `d05ce0b`, **after** = branch
`arena/40e89e32-test01`. Matrix: light/dark × desktop (1280×900) / mobile
(390×844) × 22 student routes + 12 admin routes + landing = **138 screenshots
per side**. Theme is applied through the app's own UI controls (student quick
toggle / admin quick chip) — the exact real-user path — and verified via the
rendered `data-theme` attribute.

Artifacts (per run `qa-artifacts/<run_id>-{after,before}` branches + Actions
artifacts `visual-qa-{after,before}`): full PNG sets, `diagnostics.jsonl`
(per-page overflow px, `data-theme`, computed colors, widest elements,
theme-re-apply flags), Playwright `results.json`, and uvicorn/next/seed logs.

Final evidence run: **47927491841** (after = `5636fde`).

---

## 1. Fixed (verified by before/after screenshots + measurements)

| Finding | Before (main) | After (branch) | Fix |
|---|---|---|---|
| **BUG-UI-02 / UX-DARK-01 — dark mode broken/incomplete** | dark shots rendered light (20/136 pages with theme mismatch; `data-theme` never reached `dark`) | dark shots render true dark (`data-theme=dark`, body `rgb(15,23,26)`); mismatch 20 → 4 | UI unification (tokens.css single source, 77 color→token replacements), runtime theme contract (27 vars) + `AdminThemeBoot` for standalone admin sub-apps |
| **Mobile admin horizontal overflow** (measured at 390px) | `admin-overview` **+57px**, `admin-users` **+280px** document overflow (both themes) | **0 overflow pages / 136** | root cause was the closed mobile nav drawer (`nav.admin-side-nav`, fixed+translateX in RTL); `visibility:hidden` when closed + `overflow-x: clip` on `.admin-shell` ≤1023px (`globals.css`) |
| **Standalone admin sub-apps ignore theme** (`/admin/education`, `/admin/roles`, `/admin/providers`, `/admin/observability`) | `data-theme` absent (16 shots mismatched, cream hard-coded bg) | themed via cached admin preferences (0 mismatch) | `components/admin/AdminThemeBoot.tsx` (5-line client bootstrap), wrapped in the 4 pages |
| **QA pipeline itself** (5 CI failures fixed across runs 1–6) | n/a | 138/138 shots per side, logs + machine-readable diagnostics published | seed `sys.path` bootstrap, `origin/` refspec checkout, `shell: bash` pipefail, `qa-artifacts` git channel, in-page theme switching (context-level PUT hits CSRF 403), graceful no-toggle fallback |

Before/after visual evidence: `dark__desktop__app-dashboard.png`,
`dark__desktop__admin-overview.png`, `light__mobile__admin-users.png` (before:
table/nav clipped at viewport edge; after: fits) in the run artifacts.

## 2. Remaining (reproduced by the visual QA, not yet fixed)

1. **Admin theme does not persist across in-app navigation** (16 pages/run
   needed a theme re-apply): the admin panel's boot `GET /api/v1/admin/preferences`
   overwrites the newer client cache (`darsyar_admin_preferences_cache_v1`) with
   stale server state after navigation. Evidence: `diagnostics.jsonl` rows with
   `themeReapplied: true`, `cacheTheme: "dark"` but pre-click `dataTheme: "light"`.
   The screenshots show the corrected state (the harness re-applies the real UI
   toggle and flags every occurrence); the underlying app bug remains.
2. **`admin-exams` immersive tab has no theme system at all** (4/136 pages:
   `dataTheme: null`, white canvas, no theme control in the view). Light mode
   looks acceptable; dark mode cannot render there. Small fix candidate: wrap the
   tab's root with `AdminThemeBoot` like the standalone pages.
3. **BUG-UI-02 residuals**: topbar/compact layout polish on some student pages
   at 390px (cosmetic; no overflow measured), BUG-UI-04/05 (44px targets, type
   scale) and BUG-API-01 (44 files raw fetch) remain as previously registered in
   `docs/audit/BUG_FIX_REPORT.md`.

## 3. Unverified (could not be tested here)

- **Parent & teacher role pages** (`/app/parent`, `/app/parent/school`,
  `/app/teacher`) render for the student QA account in the screenshots but a
  real guardian/teacher session flow was not exercised (QA fixtures cover
  student + admin only).
- **Real device testing** (iOS Safari, Android Chrome): Chromium emulation only.
- **Persian font rendering on Windows/macOS hosts** — CI uses Linux fonts.
- **LLM-backed flows** (deep-solve, podcast, living-book AI): pages render,
  backend AI calls run against the stub LLM endpoint; output quality unverified.
- **Performance/load numbers** beyond the earlier P12 load reports.

## 4. Numbers

- Screenshots per side: **138** (22 student × 4 + 12 admin × 4 + 2 landing).
- Overflow pages: before **4** → after **0**.
- Theme mismatches vs target: before **20** → after **4** (all `admin-exams`).
- Theme re-apply events (persistence bug): before **32** → after **16**.
- Repo gates on the branch: backend `881 passed, 17 skipped, 0 failed`;
  frontend `365/365` tests (63 files, incl. 16 DesignSystem); `tsc` 0;
  `eslint` 0; `next build` 53/53 routes.

## 5. How to reproduce

```bash
gh workflow run visual-qa.yml --ref arena/40e89e32-test01 -f capture_base=true
gh run watch <id>
git fetch --depth=1 origin qa-artifacts/<id>-after && git archive FETCH_HEAD | tar -x -C /tmp/qa-after
# PNGs: /tmp/qa-after/qa-out/screenshots-after/ · diagnostics.jsonl alongside
```
