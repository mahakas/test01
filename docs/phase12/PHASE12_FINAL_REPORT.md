# Phase 12 Final Report — Learning Event Coverage Expansion & Evidence Integrity

**Date:** 2026-11-25 · **Verdict:** **PASS** (implemented subset complete, tested on
both dialects; one candidate deferred with documented reasons)

> **Phase 12-A addendum (same working tree):** a post-review pass hardened
> concurrent practice attempts and exam-mistake transaction integrity — see
> §11 "Concurrent Practice Attempt & Mistake Creation Transaction Verification"
> at the end of this report.

## 1. Repository baseline

- Phase 11 working tree restored from the verified Phase 11 archive after a
  sandbox recycle; QA PostgreSQL 16.2 cluster restarted (empty runtime dirs
  recreated), `darsyar_qa10b/qa11/qa11_test` intact, `darsyar_qa12` +
  `darsyar_qa12_test` created fresh.
- Ledger chain head `a7b6c5d4e3f2` unchanged; Phase 10 producers
  (`flashcard_reviewed`, `exam_submitted`) untouched.
- Source audit (implementation gate) completed **before** coding:
  `docs/phase12/PHASE12_SOURCE_AUDIT.md`.

## 2. Producer call graphs

```
Exam submission (existing, unchanged grading)
  └─ _record_exam_memory (app/api/exams.py, best-effort memory pass)
       └─ mistake_bank_service.record_exam_mistakes
            ├─ INSERT MistakeBankItem rows (skip existing question ids)
            ├─ flush → persisted PKs
            └─ record_learning_event ×N  →  mistake_created          [same txn]

POST /api/v1/mistakes/{id}/answer
  └─ mistake_bank_service.answer_item
       ├─ _owned (404 on foreign item)
       ├─ server-side grading, attempts++, status/streak transition
       ├─ record_learning_event → exercise_answered                   [same txn]
       ├─ if status → "mastered" (from ≠ mastered):
       │    record_learning_event → mistake_resolved                  [same txn]
       └─ mastery_service.record_component (unchanged)
       └─ commit (service-owned, unchanged)

POST /api/v1/mastery/evidence (existing, unchanged validation)
  └─ mastery_service.record_objective_evidence
       ├─ existing (user,objective,book,source_type,source_ref) row?
       │    ├─ yes → in-place upsert  → NO event (revision, no id)
       │    └─ no  → INSERT new LearningEvidence
       │         ├─ flush → persisted PK
       │         └─ record_learning_event → learning_evidence_recorded [same txn]
       └─ commit (service-owned, unchanged)
```

## 3. Implemented and deferred producers

| producer | classification | key format | emit point |
|---|---|---|---|
| `mistake_created` | IMPLEMENTABLE | `mistake_created:{user}:{mistake_id}` | `record_exam_mistakes`, after flush |
| `exercise_answered` | IMPLEMENTABLE_WITH_LIMITATIONS | `exercise_answered:{user}:mistake_item:{item_id}:{attempts}` | `answer_item`, before commit |
| `mistake_resolved` | IMPLEMENTABLE_WITH_LIMITATIONS | `mistake_resolved:{user}:{mistake_id}:{attempts}` | `answer_item`, on →mastered transition |
| `learning_evidence_recorded` | IMPLEMENTABLE | `learning_evidence_recorded:{user}:{evidence_id}` | `record_objective_evidence` creation branch |
| `learning_objective_updated` | **DEFERRED** | — | — (admin catalog entity: no user ownership / transition log / operation identity) |
| `exercise_answered` (standalone exercise entity) | **DEFERRED as such** | — | no Exercise entity/endpoint exists anywhere in the repo; the practice-answer flow above is the only graded question-answering outside exams |

Limitations (documented in the data contract, not hidden): the practice-answer
endpoint has no operation-level retry dedup — each POST is a genuine new
attempt in the domain. Operation identity is the persisted
`(item_id, attempts)` pair; no full Idempotency is claimed, exactly as §4.1
requires when retry protection cannot be guaranteed.

## 4. Files changed

**Backend**
- `app/services/mistake_bank_service.py` — 3 producer insertions
  (`record_exam_mistakes`, `answer_item`), import of `record_learning_event`.
- `app/services/mastery_service.py` — 1 producer insertion
  (`record_objective_evidence` creation branch only).
- `app/services/learning_analytics_service.py` — additive: 4 new labels,
  `OTHER_ACTIVITY_TYPES`, `exercise_answers` in summary, `exercise_answers` +
  `other_activities` in the daily series (docstring fix of a stale phase-11
  comment included).
- `tests/test_phase12_event_coverage.py` (new, 19 tests).
- `tests/test_phase11_learning_analytics.py` — 2 tests updated for the evolved
  classification (unknown-type guard kept with a truly unknown type;
  empty-ledger dict gains the additive key). No assertion weakened.

**Frontend**
- `lib/learningAnalytics.ts` — additive summary/daily fields + entity labels.
- `components/LearningAnalyticsWorkspace.tsx` — «پاسخ تمرین» summary card,
  4-segment stacked chart + legend, timeline icons for new types.
- `tests/LearningAnalyticsWorkspace.test.tsx` — payload/assertion updates.

**Docs / scripts**
- `docs/phase12/PHASE12_SOURCE_AUDIT.md`,
  `docs/phase12/PHASE12_EVENT_DATA_CONTRACT.md`, this report.
- `scripts/phase12_perf.py` (outside the repo tree).

**Migration status: none.** The existing `learning_events` schema (columns +
unique constraint) fulfilled every requirement; Alembic head remains
`a7b6c5d4e3f2`; no index added (plans unchanged, §8).

## 5. Transaction integrity evidence

All producers are plain DML in the caller's transaction via the Phase 10
`claim_learning_event` (ON CONFLICT DO NOTHING, no SAVEPOINT):

- `test_event_failure_blocks_source_commit_then_retry_succeeds` — a failing
  ledger write rolls back the practice answer (attempts unchanged, no event);
  after the fault is removed the retry succeeds exactly once.
- `test_evidence_event_failure_blocks_evidence_commit` — same guarantee for the
  evidence creation path (row absent after rollback; retry emits one event).
- Concurrent-answers arbitration (as hardened by Phase 12-A §11.4 below):
  serialized allocation guarantees every independent concurrent POST its own
  attempt identity and event; the unique key absorbs only true duplicates.
- `test_exam_mistake_regrade_does_not_reemit` — duplicate import/upsert emits
  nothing (2 events stay 2).
- `test_reopen_and_resolve_again_distinct_transition` — reopen → re-master
  yields a second, distinct resolution event (per-cycle keys, as §4.3 requires).

## 6. Test results

| suite | command | result |
|---|---|---|
| Phase 12 producers — SQLite | `pytest tests/test_phase12_event_coverage.py -q` | **31 passed** (19 Phase-12 + 12 Phase-12-A scenario/injection/contract tests) |
| Phase 12 producers — real PG 16 | `PHASE12_TEST_DB_URL=… pytest …` | **31 passed** |
| Phase 10+11+12 combined — real PG | 5 suite files on `qa10b`/`qa11_test`/`qa12_test` | **104 passed** |
| Backend full regression — SQLite | `pytest tests/ -q` | **679 passed, 13 skipped, 0 failed** (648 Phase-11 baseline + 19 Phase-12 + 12 Phase-12-A) |
| Phase 11 analytics — SQLite | `pytest tests/test_phase11_learning_analytics.py -q` | **17 passed** |
| Frontend full suite | `npx vitest run` | **180 passed (22 files)** |
| TypeScript | `npx tsc --noEmit` | clean |

Phase 11's `test_summary_counts_and_unknown_type_not_misclassified` and
`test_empty_ledger` were updated because `mistake_created` is now a classified
type — the unknown-type guard itself was preserved by seeding a genuinely
unknown type (`ai_report_v99`).

## 7. Privacy and security tests

- Payload allow-lists asserted per event type (no prompt/choices/
  correct_option/explanation/answers anywhere; evidence provenance is exactly
  `{objective_id, book_id, source_type}`).
- `test_cross_user_practice_rejected_no_event` — foreign item → 404, zero
  events for either user.
- `test_user_isolation_with_new_events` — user B's flows invisible to A.
- `test_account_deletion_guard_with_event_history` — hard delete refused with
  event history (falls back to soft delete); events retained, never
  transferred; sessions revoked; credentials cleared.
- Anonymous/401 and cursor validation behaviors are covered by the unchanged
  Phase 11 API tests (92-run above includes them).

## 8. Performance measurements (`scripts/phase12_perf.py`, real PG QA)

| measurement | median |
|---|---|
| Ledger event insert overhead (200 sequential claims) | **1.53 ms/event** |
| Full practice-answer transaction (source op + 1-2 event claims) | **3.13 ms** |
| Analytics summary 30d — heavy user (QA11, +600 new-type events) | 2.7 ms |
| Daily series 30d / 90d — heavy | 2.3 / 3.4 ms |
| Timeline page 1 — heavy | 1.4 ms |
| Stress user (65,520 rows): summary / 30d / 90d / timeline | 22.0 / 18.5 / 78.2 / 1.6 ms |

Plan evidence: the extended daily-series expression uses the same
`ix_learning_events_user_time` pruning as Phase 11 (GroupAggregate over the
user's window rows, in-page sort). Raw data: `work/qa/phase12_perf.json`.
No caching, queue, worker or materialized view added; no performance migration
justified.

## 9. Known limitations

1. Practice-answer producers cannot claim operation-level Idempotency because
   the domain endpoint itself has none — **as re-proven by Phase 12-A, every
   independent POST is a genuinely new attempt with its own allocated
   identity** (unique-key arbitration prevents double events for true
   duplicates only).
2. `mistake_resolved` maps to the domain's terminal `mastered` transition; the
   bank has no separate "resolved" status and none was invented.
3. `learning_objective_updated` deferred (admin catalog semantics).
4. Evidence revisions (in-place upserts) intentionally produce no events —
   they lack a stable revision identifier.
5. Coverage starts at this phase's deployment; pre-phase rows are never
   converted into events.

## 10. Final verdict

**PASS** — all implemented producers represent real successful operations;
event history is append-only; operation identity + unique-constraint
arbitration proven on PostgreSQL 16 and SQLite; no double events; user
ownership enforced; sensitive payloads excluded; no fabricated history; Phase 11
analytics remain correct and backward-compatible (additive keys only, full
regression green); performance measured; documentation complete. No commit,
push, merge or deploy; working tree intact for owner review.

---

## 11. Concurrent Practice Attempts & Mistake Creation Atomicity

**Phase 12-A addendum — added 2026-11-25, final hardening pass same day.**
Two integrity concerns from the review of Phase 12 were audited, corrected and
proven with real-database integration tests on both dialects. Phase 12's API
behavior, grading semantics, Mistake Bank behavior, the Event Data Contract
and Phase 10/11 contracts are unchanged.

### 11.1 Root cause 1 — concurrent practice attempts collapsed

`answer_item` read `item.attempts` from the ORM identity map (loaded by a
plain `_owned` fetch), incremented it **in Python**, and derived the event key
from that stale value. Two independent concurrent POSTs therefore both
allocated attempt **1**: one lost increment, one `exercise_answered` event for
two genuine operations — violating the documented domain rule that every POST
without an operation-level Idempotency-Key is a genuine new attempt. A second,
latent race was exposed in the same call path: `mastery_service.record_component`
used SELECT-then-INSERT for `MasteryChapterProgress`, so two concurrent
answers for different items of the same user/book/chapter collided on
`uq_mastery_progress_user_book_chapter` and one transaction failed outright.

### 11.2 Root cause 2 — exam-memory path review (no defect, now proven)

`_record_exam_memory` is intentionally best-effort: exam grading commits in a
separate earlier transaction; the memory pass wraps learner memory, mastery
and mistake creation in ONE transaction and on any failure **rolls back first,
then logs** (`await session.rollback()` precedes the log call) — nothing is
swallowed inside the event insertion helper (the ledger claim absorbs only a
true duplicate-key conflict, by contract) and `record_learning_event` holds no
independent commit. Because `record_exam_mistakes` inserts rows and claims
events in that same transaction, a Learning-Event failure can never leave a
committed Mistake row without its event — both commit or both roll back
together. This atomicity is now **proven by failure-injection tests** instead
of being merely implied; grading and submission results are unchanged.

### 11.3 Code changes — transaction & lock strategy by dialect

1. `app/services/mistake_bank_service.py` — `answer_item` now follows the
   mandated order: **1.** ownership → **2.** choice validation →
   **3.** lock → **4.** read latest committed attempts/status/streak →
   **5.** allocate → **6.** grade/transition → **7.** claim
   `exercise_answered` with the allocated number → **8.** claim
   `mistake_resolved` only on the real transition → **9.** commit through the
   existing transaction owner. Serialization lives in
   `_begin_practice_attempt`:
   - **PostgreSQL:** `SELECT … FOR UPDATE` + `populate_existing()` (the
     project's existing locking convention, `flashcard_service`) — the
     locking read returns the **latest committed** row, concurrent writers
     block until this transaction commits or rolls back, then read fresh.
   - **SQLite:** no row locks, so allocation is a single **atomic
     `UPDATE … SET attempts = attempts + 1 … RETURNING attempts, status,
     correct_streak`** (SQLite ≥ 3.35 / SQLAlchemy 2.0; QA driver is 3.53).
     The engine's write lock serializes concurrent answers; the returned row
     IS the latest persisted state and the identity-map object is re-synced
     from it, so the later flush cannot write back stale attributes.
     `database is locked` contention retries from scratch (bounded, 3 tries,
     rollback between tries); otherwise the caller sees the failure. Tested
     on both dialects — not an untested workaround.
   - No savepoint/`begin_nested()`, no helper-level commit, no manual `BEGIN`,
     no queue/worker — the caller's transaction boundary is preserved and a
     rollback removes the allocated attempt and its events together.
2. `answer_item` no longer increments `attempts` itself; the allocated value
   and the serialized state drive grading, so `previous_status` and the
   `mistake_resolved` transition identity are the actual persisted transition.
3. `app/services/mastery_service.py::record_component` — race-free creation:
   `INSERT … ON CONFLICT DO NOTHING` against the existing unique constraint
   (both PG and SQLite dialects), then re-read of the surviving row
   (`FOR UPDATE` + `populate_existing` on PostgreSQL) so the counter
   increments are serialized. Counter arithmetic, weights and return contract
   unchanged.

### 11.4 Concurrency test results (real connections, `asyncio.gather`)

The misleading `test_concurrent_same_attempt_single_event` (which asserted one
event for two POSTs) was **replaced** by the §5/§6 scenario suite in
`tests/test_phase12_event_coverage.py`, with **explicit distinct allocated
attempt numbers**:

| scenario (§5) | SQLite | PostgreSQL 16 | attempts | events |
|---|---|---|---|---|
| 1. two concurrent POSTs, same item | PASS | PASS | **2** (no lost increment) | 2 distinct `exercise_answered` (attempts 1,2) |
| 2. three concurrent POSTs, same item | PASS | PASS | **3** | 3 distinct + exactly 1 `mistake_resolved` |
| 3. concurrent POSTs, different items | PASS | PASS | 1 + 1 (independent) | 2 distinct |
| 4. concurrent transition to mastered | PASS | PASS | 2 | exactly **1** `mistake_resolved`, identity = the persisted transition's attempt (1), `previous_status=practiced` |
| 5. already-mastered item, concurrent | PASS | PASS | 2, streak 4 | 0 `mistake_resolved` (no duplicate resolution) |
| 6. failure after allocation, before event | PASS | PASS | allocation **rolled back** (0) | 0 |
| 7. retry after complete rollback | PASS | PASS | 1 (newly allocated) | 1 |
| 8. history integrity after concurrency | PASS | PASS | 3 | unique keys only; provenance attempts == {1,2,3}; events == attempts |

Status/streak under serialization: with three correct answers the bank sees
`practiced → mastered (+resolution) → mastered` in exactly the committed
order — responses reflect valid persisted operations.

### 11.5 Mistake-creation failure-injection results (§7)

- Event insert failure during `record_exam_mistakes` → the exception
  propagates; the mistake rows of that transaction are rolled back
  (**zero** rows, **zero** events) — on both dialects.
- Previously committed exam grade input (`ExamSession`) remains **present and
  intact** after the failed memory pass (grading commits first, by design).
- Successful retry after the rollback → expected rows + one event per newly
  inserted row, created together.
- Duplicate exam reprocessing → no re-emit for existing rows (unchanged
  Phase 12 behavior).
- `_record_exam_memory` with a failing event insert → does **not** raise
  (best-effort contract preserved), rolls back BEFORE logging
  ("exam memory update failed"), mistake rows and events rolled back
  together; retry through the same pass commits rows and events.
- Practice path: event insert failure after attempt allocation rolls back the
  allocation AND the event (§6.6/§6.7) — a failed attempt never persists.

### 11.6 Additional mandatory coverage (§6.8-6.10)

- Event key + provenance contract: exact `exercise_answered:{user_id}:
  mistake_item:{item_id}:{attempts}` and `mistake_resolved:{user_id}:
  {mistake_id}:{attempts}` keys asserted; provenance key set equals the
  allowed list; `correct_option` / `student_answer` / `explanation` /
  question text absent from stored payloads.
- Cross-user access rejection: another user's answer gets 404 with **zero**
  allocation and zero events.
- Account-deletion policy with practice history: hard delete refused while
  the ledger holds the account's events; soft delete keeps the 2 practice
  answers + 1 resolution.
- Reopen-and-resolve-again: two resolutions carry distinct transition
  identities (attempts 2 and 5) with genuine `previous_status` values.

### 11.7 Regression results (§8)

| suite | result |
|---|---|
| Phase 12 suite — SQLite (incl. `UPDATE…RETURNING` allocation path) | **31 passed** (19 Phase-12 + 12 Phase-12-A tests) |
| Phase 12 suite — real PostgreSQL 16 | **31 passed** |
| Phase 10+11+12 combined — real PG 16 | **104 passed** |
| Backend full regression — SQLite | **679 passed, 13 skipped, 0 failed** (648 Phase-11 baseline + 19 Phase-12 + 12 Phase-12-A) |
| Frontend suite (untouched) | 180 passed (22 files) |

`learning_events` schema unchanged (no migration, head still `a7b6c5d4e3f2`);
no historical data fabricated; Phase 11 dashboard summary/daily/timeline/keyset
tests all green; Phase 10 transaction integrity, chat normalization, study
concurrency/position tests green; ownership and privacy tests green; SM-2,
exam grading, quota and billing untouched. No test deleted or weakened.

### 11.8 Remaining limitations

1. Operation-level Idempotency is still NOT claimed for the practice endpoint
   (per spec §2) — retries are new attempts by design; duplicate-event
   protection remains the unique-key arbitration for true duplicates.
2. The SQLite allocation relies on the engine's write-lock serialization with
   a bounded `database is locked` retry; a client that exhausts the retry
   under pathological contention receives a 503-style HTTP error rather than a
   silent collapse. (No WAL-specific behavior was introduced; the default
   journal mode of the application is unchanged.)
3. `MasteryChapterProgress` counter increments are now serialized per row on
   PostgreSQL; historical counter values are not recomputed (no fabrication).

### 11.9 Phase 12-A verdict

**PASS** — every independent successful POST receives its own valid,
monotonically allocated attempt identity (A → N, B → N+1); no attempt
increment is lost under concurrent requests on either dialect; every
successful attempt has exactly one matching event; resolution events match
genuine persisted transitions only; mistake rows and creation events commit
or roll back together (proven by failure injection); already committed exam
grading survives memory-pass failure; PostgreSQL and SQLite integration
suites pass; Phase 10/11/12 regression remains green.
