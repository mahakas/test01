# Phase 12 — Source Audit (Implementation Gate)

**Date:** 2026-11-25 · **Method:** direct code inspection of the real working
tree (Phase 11 state, chain head `a7b6c5d4e3f2`) + live-QA verification. No
domain semantics were inferred from model names; every claim below cites the
function that was read.

## 0. Ledger baseline (unchanged by this phase)

- `app/models/phase10.py::LearningEvent` — append-only; unique
  `idempotency_key` (constraint arbitration), `event_id` unique, indexes
  `ix_learning_events_user_time` / `ix_learning_events_type_time`.
  `schema_version = 1` (`LEARNING_EVENT_SCHEMA_VERSION`).
- `app/services/learning_events.py::claim_learning_event` — dialect-native
  `INSERT … ON CONFLICT (idempotency_key) DO NOTHING`, **no SAVEPOINT**, plain
  DML in the caller's transaction; duplicates return `won=False`;
  `record_learning_event` adds a committed-duplicate fast path and returns
  `None` on duplicates.
- Existing producers (do not touch): `flashcard_reviewed`
  (flashcard_service review paths) and `exam_submitted` (`app/api/exams.py`,
  key `exam_submitted:{exam.id}`).
- Deletion guard (verified, `admin_user_service.delete_user`): a hard delete is
  **refused while any `learning_events` rows exist** for the account; soft
  delete (`deleted_at`) keeps rows and blocks login. This phase adds no new
  deletion behavior — new event types automatically inherit the same guard.

## 1. Candidate: `exercise_answered`

**Reality check (§2 "Do not assume…"):** there is **no Exercise entity, no
exercise-answer endpoint and no attempt model anywhere in the codebase** —
`grep -rln exercise app/` matches only the reserved event-type vocabulary in
`models/phase10.py`. The exam flow already emits `exam_submitted`; AI/study
interactions are not exercises.

The only real graded question-answering flow outside exams is the **Mistake
Bank practice answer**:

- API entry: `POST /api/v1/mistakes/{item_id}/answer` (`app/api/phase5.py:108`)
  → `mistake_bank_service.answer_item` (`app/services/mistake_bank_service.py:232`).
- Source entity/table: `MistakeBankItem` (`models/phase5.py`), PK `id`
  (Integer), `attempts` counter persisted per item.
- Operation: choice validated server-side (`A–D`), graded deterministically
  (`choice == item.correct_option`), `attempts` incremented, status/streak
  updated, committed by the service.
- Ownership: `_owned()` — `item.user_id != user.id → 404`.
- Transaction: single service-owned transaction, commit at the end.
- Stable operation ID: **none supplied by the client and none generated**; the
  persisted `(item_id, attempts-after-increment)` pair identifies the attempt.
  There is no `Idempotency-Key` on this endpoint; a repeated POST is a
  **genuine new attempt** in the domain (attempts increments again).

**Classification: IMPLEMENTABLE_WITH_LIMITATIONS.** Emit after a successful
practice answer with operation id `mistake_item:{id}:{attempts}`. Because the
domain itself has no operation-level retry protection, the event does **not**
claim full operation-level Idempotency: operation identity is the persisted
attempt number (new attempt ⇒ new id; rollback ⇒ retry reproduces the same
id because the uncommitted attempt number is also rolled back). This is
documented in the data contract instead of adding a new `Idempotency-Key`
protocol to an endpoint whose domain semantics (every POST = a new practice
attempt) would have to change.

## 2. Candidate: `mistake_created`

- API/service entry: exam submission → `_record_exam_memory`
  (`app/api/exams.py:179`) → `mistake_bank_service.record_exam_mistakes:84`.
  This is the **only writer** of `MistakeBankItem` (`grep` verified).
- Success condition: rows are inserted for wrong/skipped exam questions that do
  not already exist for `(user_id, exam_id)` (existing-question skip set is the
  duplicate protection; regrading the same exam creates no new rows).
- Ownership: rows carry `user_id` from the authenticated submitter; `user_id`
  FK `users.id ON DELETE CASCADE`.
- Transaction: inserts + `flush()` inside `_record_exam_memory`'s transaction
  (best-effort block: failure rolls back and never blocks grading; the grading
  commit happened earlier — the event shares the **mistake-row** transaction).
- Stable operation ID: the persisted mistake PK (`id`, autoincrement) known
  after `flush()`; consumed sequence values are never reused, so a fresh row
  always yields a fresh id.

**Classification: IMPLEMENTABLE.** Claim after `flush`, before commit, key
`mistake_created:{user_id}:{mistake_id}`. Updates to existing rows skip the
creation path entirely (they are never re-created), so one persisted mistake
can only ever produce one creation event.

## 3. Candidate: `mistake_resolved`

**Reality check:** there is **no `resolved` status and no resolve endpoint** in
this codebase (`MISTAKE_STATUSES = ("unresolved","practiced","mastered")`). The
domain's terminal resolution state is **`mastered`** (two consecutive correct
practice answers), reached only through `answer_item`; a wrong answer resets
streak/status (`unresolved`) — genuine reopen semantics. Practice sets exclude
mastered items, but a direct `POST …/answer` on a mastered item is legal and
can reopen + re-master it (each cycle increments `attempts`).

- Genuine persisted transition: `status != "mastered"` → `"mastered"` inside
  `answer_item`'s transaction.
- No separate resolve endpoint exists or is added (§4.3 rule respected).
- Stable transition ID: the same persisted `(item_id, attempts)` operation
  identity as the answer that caused the transition; reopen→re-master produces
  a new attempts value ⇒ distinct key, so a per-cycle key (not a permanent
  per-mistake key) is used, as §4.3 requires.

**Classification: IMPLEMENTABLE_WITH_LIMITATIONS.** Emitted on the
not-mastered→mastered transition only, transition id = attempts, key
`mistake_resolved:{user_id}:{mistake_id}:{transition_id}`. Same retry-semantics
caveat as `exercise_answered` (domain has no operation-level dedup; documented,
not claimed).

## 4. Candidate: `learning_evidence_recorded`

- API entry: `POST /api/v1/mastery/evidence` (`app/api/phase5.py:156`) →
  `mastery_service.record_objective_evidence` (`mastery_service.py:360`).
  **Only writer** of `LearningEvidence` (`grep` verified);
  `learner_memory_service` writes `LearnerMemory` (aggregate, evidence_count
  upsert) — a different table, not evidence rows.
- Create vs update: with `source_ref`, an existing
  `(user_id, objective_id, book_id, source_type, source_ref)` row (unique
  constraint `uq_learning_evidence_book_source`) is **mutated in place**
  (upsert); without a matching row — or without `source_ref` — a **new row**
  is created (PK after flush). Verified user ownership via `user_id` param from
  `current_user.id` and row scoping.
- Transaction: single service-owned transaction, commit at `:497`.
- Aggregate-mutation caveat: updates to an existing row are meaningful
  revisions but carry no revision/operation identifier → per §4.4 they are NOT
  recorded as events; only the creation branch emits.

**Classification: IMPLEMENTABLE.** Claim in the creation branch only, before
the service commit, key `learning_evidence_recorded:{user_id}:{evidence_id}`.
No mastery/success is inferred from the event; it records that an authoritative
evidence row was created.

## 5. Candidate: `learning_objective_updated`

`LearningObjective` (`models/curriculum.py:258`) is a **curriculum-catalog**
entity managed by admin catalog flows (`admin_catalog_service`); mastery
progress lives in `MasteryChapterProgress`/objective trees (aggregate upserts,
no before/after transition log, no stable operation identity, no per-user
ownership of the objective row).

**Classification: DEFERRED** — fails §4.5 requirements (explicit before/after
transition + stable operation identity + validated user ownership). No endpoint
is invented.

## 6. Phase 11 analytics integration surface (§2 inventory)

- Service: `app/services/learning_analytics_service.py` — `EVENT_LABELS`
  (2 produced types + generic fallback), `compute_window` (7/30/90, Tehran),
  `activity_summary` (one aggregate SELECT), `daily_series` (GROUP BY Tehran
  day, zero-fill), `recent_events` (keyset `(occurred_at DESC, id DESC)`).
- API: `GET /api/v1/learning-analytics` (combined) + `GET /events`
  (`app/api/learning_analytics.py`), `require_student`, user-scoped.
- Frontend: `frontend/lib/learningAnalytics.ts` (types/formatting),
  `components/LearningAnalyticsWorkspace.tsx` (summary cards, stacked SVG
  chart, timeline), `app/analytics/page.tsx`, nav entry.
- Existing tests to keep green: 17 analytics tests (SQLite + PG), 8 frontend
  tests, 180 frontend total. Phase 11 fixtures that seed `mistake_created` as
  "unknown" must be updated to a truly-unknown type once `mistake_created`
  becomes classified — semantics evolved, guard stays (see §7 below).

## 7. Decision summary

| candidate | classification | idempotency key | emit point |
|---|---|---|---|
| `exercise_answered` | IMPLEMENTABLE_WITH_LIMITATIONS | `exercise_answered:{user_id}:mistake_item:{item_id}:{attempts}` | `answer_item`, after grading, before commit |
| `mistake_created` | IMPLEMENTABLE | `mistake_created:{user_id}:{mistake_id}` | `record_exam_mistakes`, after flush, before caller commit |
| `mistake_resolved` | IMPLEMENTABLE_WITH_LIMITATIONS | `mistake_resolved:{user_id}:{mistake_id}:{attempts}` | `answer_item`, on →mastered transition, before commit |
| `learning_evidence_recorded` | IMPLEMENTABLE | `learning_evidence_recorded:{user_id}:{evidence_id}` | `record_objective_evidence` creation branch, before commit |
| `learning_objective_updated` | DEFERRED | — | — |

One practice answer may therefore emit up to **two** events
(`exercise_answered` always; `mistake_resolved` only on the mastered
transition) — each type at most once per operation, each with its own
idempotency key, both in the same transaction. Coverage start for every new
producer is the deployment of this phase; no historical rows are converted into
events (§8).
