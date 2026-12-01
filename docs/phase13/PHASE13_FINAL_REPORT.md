# PHASE 13 — FINAL REPORT

**Phase:** 13 — Evidence-Based Mastery & Curriculum Progress (Vertical Slice: Personal Curriculum Evidence Coverage)
**ADR:** ADR-PHASE-13-EVIDENCE-BASED-CURRICULUM-PROGRESS (2026-11-25)
**Architecture:** Modular Monolith — unchanged · **Git Policy:** No Commit, Push, Merge or Deploy
**Date:** 2026-11-25

---

## 1. Repository audit (ADR precondition, §3)

The slice was built **only after** auditing the real models and contracts; nothing was invented:

| question | audit result (real code) |
|---|---|
| `LearningObjective` | `app/models/curriculum.py:258` — `unit_id → curriculum_units`, unique `code`, `is_active`, `assessment_profile` (`knowledge/performance/...`). Catalog-owned, no student ownership. |
| `LearningEvidence` | `app/models/curriculum.py:297` — `user_id` (owner), `objective_id`, `book_id` (nullable, FK), `book_page_id`, `source_type`, `source_ref`, `score`, `qualitative_level`, `rubric_json`, `verification_status`, `feedback`, **`observed_at` + `created_at`** (real timestamps, server default). Unique `(user_id, objective_id, book_id, source_type, source_ref)`. No revision id → upserts emit no events (Phase 12 contract, preserved). |
| Book ↔ Chapter ↔ Objective | `CurriculumUnit` has **no** `book_id`; the canonical chapter tree is grade/subject-scoped. The established Book↔Objective contract is `mastery_service.objective_tree` (`app/services/mastery_service.py:572`): unit matches the book's `grade_id`, academic-year `scope_code`/`academic_year_id` compatibility, branch/field scope, subjects via `BookCurriculumLink`, with **authoritative `BookPageObjective` page mappings** when present, else the book's linked subjects. This service mirrors those exact conditions. |
| "Chapter" identity | The canonical `CurriculumUnit` (`unit_type == "chapter"`, lessons roll up via `parent_id`). `BookPage.chapter_number` is PDF layout with no objective relation — documented decision (ADR §9 fallback clause). |
| Evidence producer | `mastery_service.record_objective_evidence` (creation claims `learning_evidence_recorded` in the same transaction; in-place upserts deliberately emit nothing). The Phase 13 view only **reads** the table. |
| API conventions | `APIRouter(prefix=..., tags=[...])` + `Depends(require_student)` (session-derived user) + `get_session`, Persian `detail` messages, routers registered in `app/main.py` (mirrors `learning_analytics`). |
| Book listing for the UI | Existing `GET /api/v1/curriculum/books` + `BookGradePicker` component (reused, not duplicated). |

## 2. Final API contract (ADR §9)

Adapted to the repository's established prefix pattern (`/api/v1/learning-analytics`):

- `GET /api/v1/learning-progress/books/{book_id}` — **Book Evidence Overview**
- `GET /api/v1/learning-progress/books/{book_id}/chapters/{chapter_id}?limit=&offset=` — **Chapter Evidence Overview** (paginated objectives; `chapter_id` = `CurriculumUnit.id`)

Responses (safe payload only):

- Book: `book`, `academic_year_code`, `eligible_objectives`, `objectives_with_evidence`, `objectives_without_evidence`, `evidence_records`, `unverifiable_evidence_records`, `coverage_percent | null`, `coverage_available`, `message` (when structure incomplete), `chapters[{chapter_id, code, title, eligible_objectives, objectives_with_evidence, evidence_records, coverage_percent}]` (capped at 100 + `chapters_truncated`), `unverifiable_objectives[{id, code, title, status:"not_available", evidence_count, source_summary}]` (capped at 50).
- Chapter: chapter header counters + `objectives[{id, code, title, competency_type, assessment_profile, unit, subject, status, evidence_count, latest_observed_at, source_summary[{source_type, count}]}]` + `pagination{limit, offset, total, has_more}` (limit default 20, max 100 — 422 outside bounds).

**Never exposed:** `score`, `qualitative_level`, `rubric_json`, `feedback`, `review_note`, prompts, page content, other users' evidence (proven by a payload test). `user_id` is never accepted from the client.

## 3. Metrics and the denominator proof (ADR §5)

- **Eligible Objectives** = objectives produced by the mirrored `objective_tree` conditions for the book (complete by construction — the same authoritative query contract; **proven by `test_eligibility_matches_objective_tree_contract`**, a bidirectional set-equality test against `mastery_service.objective_tree` on real fixtures).
- **With/Without Evidence** = distinct objectives (each counted once even with several evidence rows — proven).
- **Evidence Records** = `COUNT(*)` grouped per objective in SQL (≠ objectives count — proven).
- **Coverage %** shown only when `coverage_available` (the eligibility set exists and is complete; denominator 0 → no percentage, message shown, reliable counters remain — proven).
- Evidence on objectives failing the current contract (e.g., deactivated afterwards) → `not_available` in `unverifiable_objectives`, **excluded from all coverage counters** (proven).

## 4. Implementation

| file | role |
|---|---|
| `app/services/learning_progress_service.py` | Eligibility mirror, chapter roll-up, **SQL aggregation** (`GROUP BY` counts / max / per-source counts — evidence rows never loaded), safe payload builders, caps. |
| `app/api/learning_progress.py` | The two routes, `require_student` session auth, Query bounds. |
| `app/main.py` | Router registration (no other change). |
| `frontend/lib/learningProgress.ts` | Typed read-only client. |
| `frontend/components/LearningProgressWorkspace.tsx` | «پیشرفت آموزشی من»: book picker (existing `BookGradePicker`), coverage summary, chapter list, paginated objectives, loading/empty/error/retry states, RTL, responsive. |
| `frontend/app/progress/page.tsx` | `AccountShell` page «پیشرفت آموزشی من». |
| `frontend/components/StudentSideNav.tsx` | Nav entry (GraduationCap) next to «تحلیل یادگیری». |
| `backend/tests/test_phase13_learning_progress.py` | 10 integration tests (below). |
| `frontend/tests/LearningProgressWorkspace.test.tsx` | 4 UI tests (below). |

## 5. Test results

### Backend — `tests/test_phase13_learning_progress.py` (10 tests)

| test | what it proves |
|---|---|
| `test_book_overview_counters_and_coverage` | §5 metrics; objective with 2 evidences counted once; coverage 50.0; lesson objectives roll up to parent chapter. |
| `test_eligibility_matches_objective_tree_contract` | **Denominator completeness**: eligible set == `objective_tree` objective set (both directions). |
| `test_chapter_overview_pagination_status_and_safe_payload` | pagination (`limit/offset/total/has_more`), statuses, source summary, and NO `score/rubric/feedback/qualitative/review_note/prompt/choices/correct_option/source_ref` in payload. |
| `test_ownership_isolation_and_book_scoping` | another user sees zero evidence; book-scoped evidence never leaks across books. |
| `test_not_available_excluded_from_coverage` | deactivated objective → `not_available`, excluded from counters/coverage, reported separately. |
| `test_unknown_book_unready_book_unknown_chapter` | 404 for unknown/unready book, unknown chapter, and a lesson id (not a chapter root). |
| `test_no_curriculum_structure_counts_still_reliable` | no links/mappings → no percentage, message, reliable zeros. |
| `test_reading_emits_no_learning_events` | view is read-only; evidence creation's event (Phase 12) unchanged, reading adds none. |
| `test_query_budget_no_n1_and_timing` | statement count identical after doubling evidence volume (N+1 disproven); ≤12 statements per view; timings printed. |
| `test_api_routes_session_owned_and_no_user_param` | real routes: session-owned data, 422 pagination caps, stranger isolation, no `user_id` anywhere. |

| suite | result |
|---|---|
| Phase 13 — SQLite | **10 passed** |
| Phase 13 — real PostgreSQL 16 (`darsyar_qa13_test`) | **10 passed** (identical logic and numbers) |
| Phase 10+11+12+13 combined — real PG 16 | **114 passed** |
| Backend full regression — SQLite | **689 passed, 13 skipped, 0 failed** (679 Phase-12-A baseline + 10 Phase-13) |
| Frontend full suite | **184 passed (23 files)** — 180 prior + 4 new; Phase 10/11/12 suites untouched and green |

### Frontend — `tests/LearningProgressWorkspace.test.tsx` (4 tests)

Overview counters + coverage; explicit «شاهد ثبت‌شده» ≠ «تسلط تأییدشده» disclaimer and **absence of any mastery percentage**; chapter drill-down with evidence badges and safe source summary; error + retry state; no-structure empty state without a percentage.

## 6. Performance (ADR §13, measured in-test on both dialects)

- Book overview: **8 SQL statements**, ~24 ms (PG, populated book); Chapter overview: **6 statements**, ~5 ms.
- Statement count **identical after doubling evidence volume** — no N+1, aggregation in the database, evidence rows never materialized.
- No new index (existing `learning_evidence` indexes on `user_id`/`objective_id`/`book_id` serve the grouped queries); no cache/queue/worker; no migration (`learning_objectives` / `learning_evidence` / `learning_events` untouched).

## 7. Scope discipline (ADR §11/§12/§14)

- **No mastery engine**: no score, threshold, `mastered` or `in_progress` status is computed here; `evidence_recorded` / `no_evidence` / `not_available` only.
- **No schema change, no backfill, no new events, no fabricated data**; `learning_events` untouched (read-only API proven by test).
- SM-2, exam grading, quotas/billing, roles/permissions: untouched.

## 8. Verdict (ADR §15)

**PASS** — structure extracted from real catalog relations; denominator completeness proven by set-equality with the established contract; evidence read only from the session user's valid records; each objective counted once; evidence current state kept strictly separate from the event history; no private payload exposure; SQLite and PostgreSQL 16 produce identical logical results; performance measured; Phase 10/11/12 regression green on both dialects and the frontend.

**Known limitation (honest scoping):** books whose curriculum links/units are not yet established show no percentage by design (`coverage_available=false`); the level-3 "objective detail" is delivered inside the paginated chapter view (per ADR §9's two proposed routes) — a dedicated objective endpoint is a natural follow-up once the Mastery Engine ADR defines evidence quality weighting.
