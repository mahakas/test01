# Phase 11 — Scope and Data Contract (Learning Analytics MVP)

**Date:** 2026-11-25 · **Status:** implemented · **Ledger:** `learning_events` (Phase 10, migration `a7b6c5d4e3f2`)

This document is the verifiable data contract for the Phase 11 analytics
vertical slice. Everything below was extracted from the real repository and
from real database rows, not from the ADR vocabulary alone.

## 1. Actual event types available

Produced by the running application (verified in code and in stored rows):

| event_type | producer | provenance (internal only) |
|---|---|---|
| `flashcard_reviewed` | direct review flow + study-session answer flow (`app/services/flashcard_service.py`, claim idempotency `study_answer:{session}:{card}` / review-path keys) | `{rating, correct, study_session_id?}` |
| `exam_submitted` | exam submission (`app/api/exams.py`, idempotency `exam_submitted:{exam.id}`) | `{score, total_questions}` |

`LEARNING_EVENT_TYPES` also defines reserved-but-unproduced types
(`exercise_answered`, `study_activity_recorded`, `mistake_created`,
`mistake_resolved`, `learning_objective_updated`). Per the phase spec these are
**not assumed present**. The analytics layer classifies only the two produced
types; any other stored type counts toward "total activity" and appears in the
timeline with the generic label «فعالیت یادگیری», but is never mapped into the
flashcard or exam series. A `mistake_created` guard row is included in the QA
seed and pinned by `test_summary_counts_and_unknown_type_not_misclassified`.

## 2. Actual stored fields (verified against real rows)

`learning_events` columns (Phase 10 model `app/models/phase10.py`):

| field | actual stored value (both produced types) |
|---|---|
| `event_id` | `evt-<24 hex>` — public identifier |
| `user_id` | account id string (owner) |
| `event_type` | `"flashcard_reviewed"` / `"exam_submitted"` |
| `occurred_at` | tz-aware UTC instant (`DateTime(timezone=True)`); SQLite stores UTC wall-clock (driver drops the offset suffix) |
| `source` | `"flashcard_service"` / `"exam_service"` |
| `source_reference` | `card:{card_id}` / `exam_session:{exam_id}` — internal, not exposed |
| `entity_type` | `"flashcard"` / `"exam_session"` |
| `entity_id` | card id string / exam session UUID string |
| `provenance` | producer JSON above — private, never returned by analytics |
| `schema_version` | `1` |
| `idempotency_key` | unique dedup key — internal, never returned by analytics |
| `created_at` | server default `now()` |

Producers always fill `user_id`, `occurred_at`, `source`, `source_reference`,
`entity_type`, `entity_id` and `schema_version`; `provenance` is optional and
may be `NULL` (the metric layer tolerates it).

## 3. Ledger coverage start and non-fabrication

- The ledger went live with migration `a7b6c5d4e3f2` (Phase 10). **Analytics
  coverage starts at the first event written after ledger activation on each
  environment.** There is no backfill for pre-ledger history and none may be
  invented: `FlashcardReview` aggregate state (SM-2 rows) is explicitly NOT
  treated as review events.
- The QA performance database `darsyar_qa11` (68,936 seeded rows) is synthetic
  and clearly labeled (`source="qa_seed"`); its coverage start is
  `2026-08-27T02:00:38+00:00`. It exists to measure query behavior, not to
  imply production history.
- The dashboard never renders more than what the bounded window queries return
  (pinned by `test_no_historical_fabrication_beyond_window`).

## 4. Metric definitions (implemented, all DB-side)

Window: `days ∈ {7, 30, 90}` (server-validated; default 30).
`[start, end)` = `[Tehran midnight of (today − (days−1)), Tehran midnight of
tomorrow)` expressed as UTC instants.

| metric | formula (over the user's rows inside the window) |
|---|---|
| `flashcard_reviews` | `SUM(event_type = 'flashcard_reviewed')` |
| `exam_submissions` | `SUM(event_type = 'exam_submitted')` |
| `total_events` | `COUNT(*)` (includes unclassified event types) |
| `active_days` | `COUNT(DISTINCT Tehran-day of occurred_at)` |
| `distinct_reviewed_cards` | `COUNT(DISTINCT entity_id)` restricted to `event_type='flashcard_reviewed' AND entity_type='flashcard'`; `NULL` semantics reserved if references become unreliable — currently always computable, rendered «—» when `null` |
| daily series | per Tehran-day `SUM` of the two produced types, zero-filled in Python across the bounded ≤90-day list |
| timeline | rows ordered `occurred_at DESC, id DESC`, keyset pagination `(occurred_at, id) < (before, before_id)`, limit default 20 / max 50 |

**Explicitly unsupported metrics** (not implemented; would require validated
data that does not exist): exam score trends, accuracy / correct-answer
percentages, subject mastery, completion percentage, predicted proficiency,
ability scores, efficiency scores, AI evaluations, streaks. Activity counts are
exposure metrics and are presented as such; the UI copy never equates them with
mastery.

## 5. Date/time boundaries and timezone handling

- **Display timezone: `Asia/Tehran`.** There is no per-user timezone preference
  in the data model (audited); the project's established convention is the
  frontend default in `frontend/lib/i18n.ts` (`formatDateTime` →
  `timezone = "Asia/Tehran"`). The backend re-uses it (`DISPLAY_TIMEZONE`).
- Iran has no DST since 2022 (fixed +03:30). PostgreSQL buckets with the IANA
  zone (`timezone('Asia/Tehran', occurred_at)`); SQLite (no tz database) with
  the equivalent fixed `date(occurred_at, '+210 minutes')` modifier applied to
  the UTC wall-clock the driver stores. Both are pinned to identical boundary
  behavior by `test_distinct_active_days_with_tehran_midnight_crossing`
  (UTC 20:29 → previous day, 20:30 → next day, 20:31 → next day).
- Window edges: `occurred_at >= start AND occurred_at < end` — inclusive
  start, exclusive end (pinned by `test_window_edges_are_inclusive_start_exclusive_end`).

## 6. Ownership and privacy rules

- Every endpoint requires an authenticated user (`require_student`, the same
  dependency as student-facing flashcards) and derives ownership from
  `current_user.id`. No endpoint accepts a user id parameter; a client-supplied
  user id cannot influence any query.
- Every query filters `learning_events.user_id == current_user.id`.
- Public payloads contain: `event_id`, `event_type`, `event_label`,
  `occurred_at`, `source`, `entity_type`, `entity_id`. They never contain
  `provenance`, `idempotency_key`, `source_reference`, `user_id`, or any other
  user's identifiers (pinned by `test_api_combined_payload_and_privacy`).
- No new role, no admin analytics, no retention/consent change, no write to the
  ledger from analytics reads.

## 7. Query strategy

- One aggregate SELECT for the summary (COUNT/SUM CASE + DISTINCTs), one
  GROUP-BY SELECT for the daily series, one bounded keyset SELECT for the
  timeline — three statements per dashboard load via the combined endpoint.
- Existing indexes are reused: `ix_learning_events_user_time
  (user_id, occurred_at)` (window pruning + keyset pagination), `uq_learning_
  events_idempotency_key`, `learning_events_pkey`. **No new migration or index
  was added** — the measured plans (§8) do not justify one.
- SQLAlchemy 2 select-style queries; no N+1; no OFFSET pagination; stable
  ordering via `(occurred_at DESC, id DESC)`.

## 8. Performance measurements (median of 5, service level, no caching)

Database `darsyar_qa11` on the isolated real PostgreSQL 16 QA cluster
(68,936 rows). Full data: `work/qa/phase11_perf.json`.

| user profile | summary 30d | series 30d | series 90d | timeline p1 |
|---|---|---|---|---|
| heavy (2,166 rows) | 2.0 ms | 1.5 ms | 2.3 ms | 1.0 ms |
| light (166 rows) | 1.2 ms | 0.9 ms | 1.0 ms | 0.9 ms |
| empty | 1.1 ms | 0.8 ms | 0.8 ms | 0.6 ms |
| stress (65,520 rows) | 21.0 ms | 14.7 ms | 70.4 ms | 1.4 ms |
| empty ledger DB (`darsyar_qa10b`) | 1.3 ms | 0.9 ms | 0.9 ms | 0.6 ms |

Query plans (stress user, `EXPLAIN ANALYZE`):

- Timeline: **Index Scan Backward using `ix_learning_events_user_time`** —
  presorted by `occurred_at`, 30 buffer hits, ~0.03 ms.
- Summary/series: index-pruned to the user's rows, then an in-page sort for the
  Tehran-day expression (`GROUP BY` on a computed expression cannot use an
  index for grouping). At realistic per-user scale this stays single-digit ms.
- SQLite (`EXPLAIN QUERY PLAN`): `SEARCH learning_events USING INDEX
  ix_learning_events_user_time (user_id=?)`.

Verdict: at realistic Ledger scale the read layer is comfortably fast without
caching; the 90-day series on a hypothetical 65k-row single user (70 ms) is
the first datapoint where a read-model table could eventually matter, but it
does not justify one now (§11 stop-rule) — documented, not built.
