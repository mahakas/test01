# Visual QA Report — درسیار (Darsyar)
**Phase F — Real browser screenshots (before/after) · 2026-12-07**

Method: GitHub Actions Playwright (Chromium) — local browser installs and
Codespaces are network-blocked in this environment (documented in the session
audit). One workflow (`visual-qa.yml`, `workflow_dispatch`) captures two
snapshots per run: **before** = `main` @ `d05ce0b`, **after** = branch
`arena/40e89e32-test01`. Matrix: light/dark × desktop (1280×900) / mobile
(390×844) × 22 student + 12 admin + 3 parent + 3 teacher routes + landing =
**162 screenshots per side**, all four roles with real sessions. Theme is
applied through the app's own mechanisms (student quick toggle, admin quick
chip, account-preferences API for the parent/teacher portals) and verified via
the rendered `data-theme` attribute.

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

## 2. Fixed in the follow-up round (run 47944770983)

1. **Admin theme persistence (was: 16 pages/run needed a theme re-apply).**
   Root cause: the admin panel discarded the login-issued token on
   cookie-authenticated reloads (`setActiveToken(null)`), so the quick-theme
   save went out with no `X-Admin-Token`; behind the Next.js proxy the browser
   `Origin` never matches the API Host, the CSRF origin check rejected the PUT
   (silent 403), and every navigation re-fetched stale-light server state.
   Fix (two layers): the boot keeps the stored token for header auth (CSRF-exempt
   by design), and the CI/preview deployments set `CSRF_ALLOWED_ORIGINS` for
   cookie-authenticated mutations. Final run: **0 re-applies, 0 mismatches**.
2. **`/admin?tab=exams` crashed the whole document** ("This page couldn't load",
   `pageerror: Cannot read properties of undefined (reading 'coverage_pct')`).
   Root cause: `AdminExamsPanel` read a flattened `fsrs/bkt/bank_*` payload while
   the API ships `learning_sciences`/`question_bank`; the missing `fsrs` object
   crashed the render and took the document down. Fixed with a normalizing
   adapter (honest "—"/0 defaults where the API has no field, e.g. avg score).
3. **Parent & teacher role sweeps added** (the previously-unverified gap): QA
   fixtures `09120000003`/`QaTeacherPass1` (teacher) and `09120000004`/
   `QaGuardianPass1` (guardian) in `seed_preview_db.py`; 3 routes per role ×
   light/dark × desktop/mobile. Theme for these portals is set through the same
   account-preferences API the appearance settings page uses (their chrome has
   no quick toggle).

Final state (after, run 47944770983): **160 pages, 0 overflow, 0 theme
mismatches, 0 re-applies**; the `screenshots (after)` job is green. The
`before` (main) job still fails on the known findings (4 overflows, 20 theme
mismatches) — that is the honest before-state.

## 3. Remaining (reproduced by the visual QA, not yet fixed)

1. **8 benign console 404s** (a missing side resource on `app-exams` and
   `admin-overview`, both themes/ports): pages render correctly; the failing
   request should be identified and removed or added.
2. **BUG-UI-02 residuals**: topbar/compact layout polish on some student pages
   at 390px (cosmetic; no overflow measured), BUG-UI-04/05 (44px targets, type
   scale) and BUG-API-01 (44 files raw fetch) remain as previously registered in
   `docs/audit/BUG_FIX_REPORT.md`.

## 4. Unverified (could not be tested here)

- **Real device testing** (iOS Safari, Android Chrome): Chromium emulation only.
- **Persian font rendering on Windows/macOS hosts** — CI uses Linux fonts.
- **LLM-backed flows** (deep-solve, podcast, living-book AI): pages render,
  backend AI calls run against the stub LLM endpoint; output quality unverified.
- **Performance/load numbers** beyond the earlier P12 load reports.

## 5. Numbers

- Screenshots per side: **162** (22 student + 12 admin + 3 parent + 3 teacher
  routes × 4 combos + 2 landing).
- Overflow pages: before **4** → after **0**.
- Theme mismatches vs target: before **20** → after **0**.
- Theme re-apply events (persistence bug): before **20** → after **0**.
- Page-crash errors: before **8** (admin-exams document crash) → after **0**.
- Repo gates on the branch: backend `881 passed, 17 skipped, 0 failed`;
  frontend `365/365` tests (63 files, incl. 16 DesignSystem); `tsc` 0;
  `eslint` 0; `next build` 53/53 routes.

## 6. How to reproduce

```bash
gh workflow run visual-qa.yml --ref arena/40e89e32-test01 -f capture_base=true
gh run watch <id>
git fetch --depth=1 origin qa-artifacts/<id>-after && git archive FETCH_HEAD | tar -x -C /tmp/qa-after
# PNGs: /tmp/qa-after/qa-out/screenshots-after/ · diagnostics.jsonl alongside
```
