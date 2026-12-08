# Visual QA Report — درسیار (Darsyar)
**Phase F — Real browser screenshots (before/after) · updated 2026-12-08 (run 47949648435)**

Method: GitHub Actions Playwright (Chromium) — local browser installs and
Codespaces are network-blocked in this environment (documented in the session
audit). One workflow (`visual-qa.yml`, `workflow_dispatch`) captures two
snapshots per run: **before** = `main`, **after** = branch
`arena/40e89e32-test01`. Matrix: light/dark × desktop (1280×900) / mobile
(390×844) × 22 student + 12 admin + 3 parent + 3 teacher routes + landing =
**160 pages per side**, all four roles with real sessions. Theme is
applied through the app's own mechanisms (student quick toggle, admin quick
chip, account-preferences API for the parent/teacher portals) and verified via
the rendered `data-theme` attribute.

Artifacts (per run `qa-artifacts/<run_id>-{after,before}` branches + Actions
artifacts `visual-qa-{after,before}`): full PNG sets, `diagnostics.jsonl`
(per-page overflow px, `data-theme`, computed colors, theme-re-apply flags),
Playwright `results.json`, and uvicorn/next/seed logs.

Evidence runs: 47927491841 (runs 1–6 fixes), 47943185809 (run 7,
fix_quick), 47944770983 (run 8, persistence + exams crash), 47949648435
(run 9, control/typography scale), 47956557607 (run 10, step 1), 47961622494 (run 11, step 2),
**47965383943 (run 12, BUG-UI-07 step 3 — current final state)**.

---

## 1. Fixed (verified by before/after screenshots + measurements)

| Finding | Before (main) | After (branch) | Fix |
|---|---|---|---|
| **BUG-UI-02 / UX-DARK-01 — dark mode broken/incomplete** | dark shots rendered light (20/136 pages with theme mismatch; `data-theme` never reached `dark`) | dark shots render true dark (`data-theme=dark`, body `rgb(15,23,26)`); mismatch 20 → 4 → **0** | UI unification (tokens.css single source, 77 color→token replacements), runtime theme contract (27 vars) + `AdminThemeBoot` for standalone admin sub-apps |
| **Mobile admin horizontal overflow** (measured at 390px) | `admin-overview` **+57px**, `admin-users` **+280px** document overflow (both themes) | **0 overflow pages / 160** | root cause was the closed mobile nav drawer (`nav.admin-side-nav`, fixed+translateX in RTL); `visibility:hidden` when closed + `overflow-x: clip` on `.admin-shell` ≤1023px (`globals.css`) |
| **Standalone admin sub-apps ignore theme** (`/admin/education`, `/admin/roles`, `/admin/providers`, `/admin/observability`) | `data-theme` absent (16 shots mismatched, cream hard-coded bg) | themed via cached admin preferences (0 mismatch) | `components/admin/AdminThemeBoot.tsx` (5-line client bootstrap), wrapped in the 4 pages |
| **QA pipeline itself** (5 CI failures fixed across runs 1–6) | n/a | 160/160 shots per side, logs + machine-readable diagnostics published | seed `sys.path` bootstrap, `origin/` refspec checkout, `shell: bash` pipefail, `qa-artifacts` git channel, in-page theme switching (context-level PUT hits CSRF 403), graceful no-toggle fallback |

Before/after visual evidence: `dark__desktop__app-dashboard.png`,
`dark__desktop__admin-overview.png`, `light__mobile__admin-users.png` in the
run artifacts.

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

## 3b. Round 4 (run 47956557607) — BUG-UI-07 step 1: button family migration

All **280** raw variant-button `className` sites in **49 files** now use the
shared `buttonClass()/cx()` primitive from `components/ui` (ternary sites
converted on both branches; `components/ui` internals keep the canonical class
map). A DesignSystem guard forbids raw variant-button classNames outside
`components/ui`. Card/table page migration remains explicit backlog.

Run 10 (`capture_base=true`): AFTER **160 pages — 0 overflow, 0 theme
mismatches, 0 re-applies, 0 goto errors**; only the known 8 benign 404s.
Visual check of `light__desktop__app-teacher.png` (18-button workspace) confirms
identical button rendering. Repo gates: **372/372** tests (DesignSystem 23/23),
tsc 0, eslint 0, build OK.

## 3c. Round 5 (run 47961622494) — BUG-UI-07 step 2: card family centralized

- `account-card`/`admin-card` shells merged into **one core CSS rule** (zero
  computed-style change; per-class rules keep only unique parts).
- **216** card-container `className` sites across **45 files** now use
  `cardClass("account"|"admin"|"kpi")` from `components/ui`.
- Two new DesignSystem guards: shared core rule, and no raw card-family
  container classNames outside `components/ui`.

Run 11 (`capture_base=true`): AFTER **160 pages — 0 overflow, 0 theme
mismatches, 0 re-applies, 0 goto errors**; console resource errors 9 on both
sides (the known `app-exams`/`admin-overview` 404s + one intermittent
`admin-sms` side-resource error present on before-side too). Visual checks:
`light__desktop__admin-overview.png` (admin-card + admin-kpi-card row) and
`light__desktop__app-account-profile.png` (account-card + account-card-head) —
identical rendering. Repo gates: **374/374** tests (DesignSystem 25/25),
tsc 0, eslint 0, build OK.

## 3d. Round 6 (run 47965383943) — BUG-UI-07 step 3: table family + users-table CSS conflict

- **CSS conflict resolved (honest correction):** `admin-users-table` had a
  *second, competing* definition block whose raw `9.5px` fonts overrode the
  token scale applied in round 3 (same specificity, later in `globals.css`).
  The earlier "headers 13px" claim did not hold for this table until now.
  Both blocks merged into **one definition**: effective paddings/alignment
  preserved; th → `--text-sm` (13px), cells 14px, captions → `--text-2xs`.
- The 9 remaining raw `9.5px` micro fonts swept to `--text-2xs`.
- `admin-table`/`admin-users-table` share one core rule; scroll wrappers share
  one core rule. **71** `className` sites across **21 files** migrate to
  `tableClass("admin"|"users"|"-wrap")`. Three new DesignSystem guards
  (single definition per sub-element, no raw 9.5px, no raw table classNames).

Run 12 (`capture_base=true`): AFTER **160 pages — 0 overflow, 0 theme
mismatches, 0 re-applies, 0 goto errors** (console resource errors 8 = the
known benign set). Visual check `light__desktop__admin-users.png`: headers and
cells now genuinely on the type scale, table fits its scroll wrapper with no
overflow. Repo gates: **377/377** tests (DesignSystem 28/28), tsc 0, eslint 0,
build OK.

## 3. Fixed in round 3 (run 47949648435) — BUG-UI-04 / BUG-UI-05

**Control heights standardized (BUG-UI-04).** `--control-h-sm` (36px) /
`--control-h` (44px) / `--control-h-lg` (52px) now define every control: form
inputs and shared action buttons at 44px (with `--text-md` ≥16px preserved
against iOS auto-zoom), 21 scattered heights (30/32/33/34/38px) — chat menu
items, message actions, feedback chips/submit, icon buttons, student composer
toolbar/send, admin tool buttons, segmented control, p4 tabs — moved to the
scale.

**Typography standardized (BUG-UI-05).** Buttons 14px, table cells 14px,
table headers 13px, captions/meta 10.5–12px via tokens; **all 274 raw
10/10.5/11/11.5px font sizes** in `globals.css` (231), `student-redesign.css`
(43) and `interface-redesign.css` (1) replaced with `--text-2xs`/`--text-xs`.
Six regression guards added to `DesignSystem.test.tsx` (incl. "no raw 10–11.5px
font sizes in the migrated layers").

**Visual verification (run 9, `capture_base=true`):** AFTER side **160 pages —
0 horizontal overflow (incl. 14px tables at 390px mobile), 0 theme mismatches,
0 re-applies, 0 goto errors**; only the known 8 benign console 404s remain
(section 4). BEFORE side (main `eac9573`, already carrying rounds 1–2 fixes)
also measures 0/0/0 — this round introduced no regression. Manual inspection
of `light__mobile__admin-users.png` (14px stacked table on mobile) and
`light__desktop__app-dashboard.png` (36px composer tools) confirms the new
scale renders correctly.

## 4. Remaining (reproduced by the visual QA, not yet fixed)

1. **8 benign console 404s** (a missing side resource on `app-exams` and
   `admin-overview`, both themes/ports): pages render correctly; the failing
   request should be identified and removed or added.
2. **BUG-UI-07** (backlog): full `<Card>`/`<Table>` component adoption in the
   53 pages (button/card/table class families DONE rounds 4–6).
3. **BUG-API-01** (backlog): `authFetch` adoption across 44 files with raw
   `fetch` calls.
4. **BUG-UI-02 residuals**: topbar/compact layout polish on some student pages
   at 390px (cosmetic; no overflow measured).

## 5. Unverified (could not be tested here)

- **Real device testing** (iOS Safari, Android Chrome): Chromium emulation only.
- **Persian font rendering on Windows/macOS hosts** — CI uses Linux fonts.
- **LLM-backed flows** (deep-solve, podcast, living-book AI): pages render,
  backend AI calls run against the stub LLM endpoint; output quality unverified.
- **Performance/load numbers** beyond the earlier P12 load reports.

## 6. Numbers (final state = run 47949648435, after side)

- Screenshots per side: **160** (22 student + 12 admin + 3 parent + 3 teacher
  routes × 4 combos + 2 landing).
- Overflow pages: **0** (was 4 on the original broken main; the round-3
  14px/36px scale adds none at 390px).
- Theme mismatches vs target: **0** (was 20).
- Theme re-apply events: **0** (was 20).
- Page-crash errors: **0** (was 8: admin-exams document crash).
- Console errors: **8–9** benign side-resource load errors (section 4.1; the
  `admin-sms` one is intermittent and appears on both sides).
- Repo gates on the branch: backend `881 passed, 17 skipped, 0 failed`;
  frontend `377/377` tests (63 files, incl. 28 DesignSystem); `tsc` 0;
  `eslint` 0; `next build` OK.

## 7. How to reproduce

```bash
gh workflow run visual-qa --ref arena/40e89e32-test01 -f capture_base=true
gh run watch <id>
git fetch origin "refs/heads/qa-artifacts/<id>-after:refs/remotes/origin/qa-artifacts/<id>-after"
git archive origin/qa-artifacts/<id>-after | tar -x -C /tmp/qa-after
# PNGs: /tmp/qa-after/qa-out/screenshots-after/ · diagnostics.jsonl alongside
```
