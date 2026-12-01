# Phase 12 — Event Data Contract

**Date:** 2026-11-25 · **Ledger:** `learning_events` (Phase 10 model, unchanged) ·
**schema_version:** 1 (compatibility preserved; no new columns, no migration)

All producers reuse `record_learning_event` / `claim_learning_event`
(`app/services/learning_events.py`): dialect-native
`INSERT … ON CONFLICT (idempotency_key) DO NOTHING`, plain DML inside the
caller's transaction, no SAVEPOINT, no independent commit, unique-constraint
arbitration, duplicates return `None` without raising.

---

## 1. `mistake_created`

| aspect | contract |
|---|---|
| Source operation | Exam-submission memory pass inserts new `MistakeBankItem` rows for wrong/skipped questions (`mistake_bank_service.record_exam_mistakes`, called from `app/api/exams.py::_record_exam_memory`) |
| Source table | `mistake_bank_items` (PK `id`, Integer autoincrement) |
| Ownership rule | `user_id` taken from the authenticated exam submitter; row FK `users.id ON DELETE CASCADE` |
| Operation ID | The persisted mistake PK, known after `flush()` |
| Idempotency key | `mistake_created:{user_id}:{mistake_id}` |
| Transaction boundary | Same transaction as the row inserts (the best-effort memory pass); grading commit precedes it and is unaffected by ledger errors — a ledger failure rolls back the mistake rows of this pass exactly as any other memory failure |
| Allowed provenance | `{exam_id, question_id, book_id, chapter_number, error_tag}` |
| Forbidden data | prompt, choices, correct_option, explanation, student answer |
| Retry behavior | Re-running the exam memory pass skips already-existing question ids (no new rows ⇒ no new events); a rolled-back attempt leaves no event; duplicate delivery absorbed by the unique key |
| Coverage start | Deployment of this phase; no conversion of existing mistake rows into events |

## 2. `exercise_answered`

| aspect | contract |
|---|---|
| Source operation | Mistake-bank practice answer — `POST /api/v1/mistakes/{item_id}/answer` → `mistake_bank_service.answer_item` (server-side choice validation, deterministic grading `choice == item.correct_option`, persisted `attempts` increment) |
| Source table | `mistake_bank_items` |
| Ownership rule | `_owned()`: `item.user_id != user.id → 404`; user resolved from the authenticated session |
| Operation ID | `mistake_item:{item_id}:{attempts}` — the persisted (item, attempt-number) pair |
| Idempotency key | `exercise_answered:{user_id}:mistake_item:{item_id}:{attempts}` |
| Transaction boundary | Claimed inside `answer_item`'s transaction before its commit; ledger insert failure prevents the practice answer from committing; rollback removes attempt state and event together |
| Allowed provenance | `{mistake_item_id, book_id, chapter_number, error_tag, is_correct, attempts}` — `is_correct` is the server-derived deterministic grading result |
| Forbidden data | student answer text, choices, correct_option, explanation, question prompt |
| Retry behavior | **Limitation (documented, not claimed as full Idempotency):** this endpoint has no operation-level retry dedup — every POST is a genuine new attempt in the domain (a new `attempts` value ⇒ a new event). Retry after full rollback reproduces the same attempt number and succeeds once. Concurrent duplicate answers are arbitrated by the unique key (tested). |
| Coverage start | Deployment of this phase |

## 3. `mistake_resolved`

| aspect | contract |
|---|---|
| Source operation | The genuine persisted not-mastered → `mastered` transition inside `answer_item` (two consecutive correct practice answers). The bank has no `resolved` status and no separate resolve endpoint; `mastered` is its terminal resolution state — none was invented and no endpoint was added |
| Source table | `mistake_bank_items` (`status`) |
| Ownership rule | Same as `exercise_answered` |
| Operation ID / transition ID | The causing practice answer's `(item_id, attempts)` pair |
| Idempotency key | `mistake_resolved:{user_id}:{mistake_id}:{attempts}` — per-cycle (NOT a permanent per-mistake key) because reopen (wrong answer → `unresolved`) and a later re-master produce a new attempts value ⇒ a distinct, valid resolution event |
| Transaction boundary | Same transaction as the status transition and the paired `exercise_answered` event |
| Allowed provenance | `{mistake_item_id, book_id, chapter_number, error_tag, previous_status, attempts}` |
| Forbidden data | answer content of any kind |
| Retry behavior | Same documented limitation as `exercise_answered`; duplicate absorption via the unique key (tested: exactly one event per mastered transition; a third already-mastered answer emits nothing) |
| Coverage start | Deployment of this phase |

## 4. `learning_evidence_recorded`

| aspect | contract |
|---|---|
| Source operation | Creation branch of `mastery_service.record_objective_evidence` (`POST /api/v1/mastery/evidence`) — a NEW `LearningEvidence` row (no matching `(user_id, objective_id, book_id, source_type, source_ref)` row). In-place upsert of an existing row is a revision without a revision identifier and deliberately emits nothing |
| Source table | `learning_evidence` (PK `id`; unique constraint `uq_learning_evidence_book_source`) |
| Ownership rule | `user_id` from `current_user.id`; evidence lookups scoped by `user_id`; objective/book/page consistency validated server-side by the existing function |
| Operation ID | The persisted evidence PK (after `flush()`) |
| Idempotency key | `learning_evidence_recorded:{user_id}:{evidence_id}` |
| Transaction boundary | Claimed after the row insert, before the service commit; a ledger failure prevents the evidence row from committing (tested) |
| Allowed provenance | `{objective_id, book_id, source_type}` — stable references only |
| Forbidden data | score, qualitative level, rubric, feedback, page content |
| Retry behavior | Row PK consumed sequence values are never reused, so creation retries after rollback yield fresh ids and succeed; a duplicate committed key returns `None` |
| Coverage start | Deployment of this phase |

## 5. `learning_objective_updated` — DEFERRED

`LearningObjective` is admin-managed curriculum catalog data (no per-user
ownership, no before/after transition log, no stable operation identity).
Per spec §4.5 the event is deferred; nothing was invented.

---

## Privacy rules (§6, all implemented events)

- Public API responses (`/api/v1/learning-analytics*`) expose only
  `event_id, event_type, event_label, occurred_at, source, entity_type,
  entity_id` — never `provenance`, `idempotency_key`, `source_reference`,
  `user_id`, or raw event JSON.
- Every payload above was asserted key-by-key in tests
  (`test_practice_answer_emits_exercise_answered_once`,
  `test_exam_mistake_creation_emits_one_event_per_new_row`, evidence tests).
- Strict `user_id` isolation: events carry the authenticated owner; analytics
  and timeline queries filter by session identity only.
- `learning_events.user_id` has no FK: the Phase 10 deletion guard (hard delete
  refused while events exist) applies unchanged to the new event types —
  verified by `test_account_deletion_guard_with_event_history`.
