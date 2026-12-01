# Phase 11 Final Report — Learning Analytics MVP

**Date:** 2026-11-25 · **Phase:** 11 (Personal Learning Activity Dashboard) ·
**Verdict:** **PASS** (see §10)

## 1. Repository baseline

- Working tree restored from the verified Phase 10 archive
  (`iran-tutor-phase10-data-normalization.zip`, 1,262 entries; integrity-checked,
  Phase 10 merge fix + position-consistency tests verified present after restore).
- Ledger in place: model `app/models/phase10.py::LearningEvent`, service
  `app/services/learning_events.py`, migration chain head **`a7b6c5d4e3f2`**.
- Event producers audited: `flashcard_reviewed` (direct review + study-session
  answer) and `exam_submitted` (exam submission router). No Phase 10 producer
  code was changed in this phase.
- QA infrastructure: isolated PostgreSQL 16.2 cluster (pgvector 0.6.2) at
  `work/phase10b/pgdata:5434`; new database `darsyar_qa11` seeded with 68,936
  synthetic ledger rows (`scripts/phase11_qa_setup.py`, clearly labeled
  `source="qa_seed"`, coverage start `2026-08-27T02:00:38+00:00`); test DB
  `darsyar_qa11_test` for the per-run-wiped PG test suite.

## 2. Files changed

**Backend**
- `app/services/learning_analytics_service.py` (new) — read-only aggregation
  service: window computation, summary, daily series, keyset timeline.
- `app/api/learning_analytics.py` (new) — router `/api/v1/learning-analytics`.
- `app/main.py` — router import + registration (2 lines).
- `tests/test_phase11_learning_analytics.py` (new) — 17 tests (§6 below).

**Frontend**
- `lib/learningAnalytics.ts` (new) — types + fetch helpers + Persian
  (fa-IR/Asia/Tehran) formatting helpers, re-using the project i18n convention.
- `components/LearningAnalyticsWorkspace.tsx` (new) — dashboard: range selector,
  summary cards, daily stacked SVG bar chart (no new chart dependency),
  timeline with keyset «نمایش فعالیت‌های بیشتر», loading/empty/error states.
- `app/analytics/page.tsx` (new) — AccountShell page «تحلیل یادگیری».
- `components/StudentSideNav.tsx` — one nav item under «پیشرفت» (+1 import).
- `tests/LearningAnalyticsWorkspace.test.tsx` (new) — 8 tests.

**Docs / scripts**
- `docs/phase11/PHASE11_SCOPE_AND_DATA_CONTRACT.md` (new) — full data contract.
- `scripts/phase11_qa_setup.py`, `scripts/phase11_perf.py`,
  `scripts/phase11_smoke_service.py`, `scripts/phase11_smoke_api.py` (new,
  outside the repo working tree, kept under `my-project/scripts/`).
- No migration added; no Phase 10 model/service touched.

## 3. API routes

| route | purpose |
|---|---|
| `GET /api/v1/learning-analytics?days={7\|30\|90}` (default 30) | combined payload: `range`, `summary`, `daily`, first timeline page, keyset cursor |
| `GET /api/v1/learning-analytics/events?timeline_limit=…&before=…&before_id=…` | timeline-only page for load-more |

Both: authenticated only (`require_student`), user-scoped, strict validation
(unknown `days` → 422 Persian detail; `timeline_limit` 1–50 via `Query`
bounds; malformed/incomplete cursor → 422 fail-closed).

## 4. Frontend components

`/analytics` page (AccountShell) → `LearningAnalyticsWorkspace`:
- Range selector (۷/۳۰/۹۰ روز, `aria-pressed`, default 30, no page reload).
- Five summary cards with range context («… ۳۰ روز گذشته»), `null` metric → «—».
- Daily chart: stacked SVG bars (reviews blue / exams amber), zero days drawn,
  native `<title>` tooltips, Persian Jalali axis labels, legend, «به‌وقت تهران».
- Timeline: type icon, Persian label, Jalali date/time, source chip, entity
  chip («کارت مرور · ۳۳»), load-more via keyset cursor, de-duplicated append.
- Loading / empty / error (+ retry) states; Persian-first RTL; responsive grid
  (`grid-cols-2 sm:grid-cols-3 lg:grid-cols-5`); API-backed only.

## 5. Database queries and migrations

- Three bounded SELECTs per dashboard load (summary aggregate, daily GROUP BY,
  keyset timeline ≤ limit+1 rows). No Python-side full-history aggregation.
- **No new migration/index** — measured plans show `ix_learning_events_user_time`
  serves window pruning + keyset pagination on both dialects; the computed
  Tehran-day GROUP BY is in-page and stays single-digit ms at realistic scale.
- Alembic chain untouched: head remains `a7b6c5d4e3f2` (verified on `darsyar_qa11`).

## 6. Test commands and outputs

| suite | command | result |
|---|---|---|
| Phase 11 backend — SQLite | `pytest tests/test_phase11_learning_analytics.py -q` | **17 passed** |
| Phase 11 backend — real PG | `PHASE11_TEST_DB_URL=…darsyar_qa11_test… pytest …` | **17 passed** |
| Backend full regression — SQLite | `pytest tests/ -q` | **648 passed, 13 skipped, 0 failed** (624 Phase-10 baseline + 7 position + 17 new) |
| Backend regression — real PG | combined Phase 10+11 suites (`test_phase11_learning_analytics.py`, `test_phase10_transaction_integrity.py`, `test_phase10_data_normalization.py`, `test_phase10_study_position_consistency.py`) on `darsyar_qa10b`/`darsyar_qa11_test` | **73 passed** |
| Frontend full suite | `npx vitest run` | **180 passed (22 files)** incl. 8 new |
| TypeScript | `npx tsc --noEmit` | clean |

Phase 11 coverage of the mandated §12 items (both dialects): personal review /
exam / total counts; distinct active days; daily aggregation; zero-fill;
7/30/90 boundaries; Tehran-midnight triplet (20:29/20:30/20:31 UTC); keyset
pagination with no overlap/duplication; stable ordering for identical
timestamps; user isolation (service + API); NULL entity references; unknown
event types not misclassified; empty ledger; no historical fabrication; no
provenance/idempotency/internal-reference exposure; anonymous → 401 via the
real dependency; invalid range/limit/cursor → 422.

## 7. Security test evidence

- `test_api_requires_authentication_and_expired_session` — no session → 401
  through the real `require_student` path (which also 401s soft-deleted
  accounts, unchanged from Phase 10 rules).
- `test_user_a_never_sees_user_b_activity` + `test_api_timeline_pagination_
  cross_user_safety` — user B paging with/without user A's cursors never
  observes A's rows.
- `test_api_combined_payload_and_privacy` — response JSON contains no
  `provenance`, no `idempotency*`, no `source_reference`, no `user_id`, and no
  ratings/scores; timeline items have exactly the seven public fields.
- Client-side: workspace sends no user id (asserted) and renders only API data
  (asserted).

## 8. Query performance measurements

`scripts/phase11_perf.py` on the real PG QA cluster (68,936 rows; median of 5):

| profile | summary 30d | series 30d | series 90d | timeline p1 | timeline p2 |
|---|---|---|---|---|---|
| heavy (2,166 rows) | 2.0 ms | 1.5 ms | 2.3 ms | 1.0 ms | 1.1 ms |
| light (166 rows) | 1.2 ms | 0.9 ms | 1.0 ms | 0.9 ms | 1.1 ms |
| empty | 1.1 ms | 0.8 ms | 0.8 ms | 0.6 ms | — |
| stress (65,520 rows) | 21.0 ms | 14.7 ms | 70.4 ms | 1.4 ms | 1.1 ms |
| empty ledger DB | 1.3 ms | 0.9 ms | 0.9 ms | 0.6 ms | — |

Plan evidence: timeline → `Index Scan Backward using ix_learning_events_user_time`
(30 buffers); SQLite → `SEARCH … USING INDEX ix_learning_events_user_time
(user_id=?)`; summary/series prune by the same index and sort in-page for the
day expression. Raw data: `work/qa/phase11_perf.json`. No caching, no workers,
no materialized views added (per §11); the read-model stop-rule was evaluated
against the stress profile and not triggered at current scale — documented in
the data contract (§8) instead of silently expanding scope.

## 9. Known limitations

1. Metrics are exposure metrics (activity), not achievement metrics — the UI
   copy states this; unsupported metrics are deliberately absent.
2. Coverage starts at ledger activation; pre-ledger history does not exist and
   is not fabricated. On fresh deployments the dashboard starts empty.
3. Day bucketing is fixed to `Asia/Tehran` (project convention). A per-user
   timezone preference does not exist in the data model; when one is added the
   window computation is the single place to extend.
4. SQLite day bucketing uses the fixed `+210 minutes` shift (Iran, no DST since
   2022). If the zone rules change, only `_tehran_day_expr` needs updating —
   both dialects are pinned by the midnight-triplet test.
5. `distinct_reviewed_cards` depends on producer entity references
   (`entity_type='flashcard'`); both producers currently always fill them.
6. The stress profile (one user, 65k rows) shows 70 ms for the 90-day series —
   the first signal that a read-model table could eventually matter; not
   justified at current realistic scale (stop-rule respected).

## 10. Final verdict

**PASS** — analytics read from real `learning_events` rows only; no fabricated
history; every metric has a documented definition; ownership enforced
server-side; PostgreSQL and SQLite aggregation tests pass with exact day-boundary
semantics; the frontend is API-backed with no hardcoded values; Phase 10
behavior unchanged (full regression green); performance measured; documentation
complete (data contract + this report). No commit, push, merge or deploy was
performed; the working tree is intact for owner review.
