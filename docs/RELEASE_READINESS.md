# Release Readiness (Milestones 1–7)

Branch: `arena/67538167-iran-tutor` (base `c0497ca`, Phase 6 merged).
Scope: security audit and hardening, configuration parity, production guards, and verification.
Product features are unchanged except where listed under section 2.

> The verification table in section 1 is a historical Phase 7 snapshot, not a validation result for Milestone 7. Current Milestone 7 validation is recorded in the security addendum below.

## Current security addendum (Milestone 7)

- The live-demo launcher and Next.js development server bind to `127.0.0.1` by default. The demo is for local use and should not be published as a public service.
- There is no built-in shared admin password. If `ADMIN_PASSWORD` is unset, local legacy password/header login is disabled. Production always disables this route; production RBAC admin sessions continue to use their separate, database-backed `user_sessions` rows.
- Local HMAC shared-password tokens now have a database row in `legacy_admin_sessions`. Logout revokes the presented token server-side. An authenticated administrator can call `POST /api/v1/admin/auth/revoke-legacy-sessions` to revoke all active legacy tokens; this does not revoke RBAC sessions. For direct local password headers, rotate/remove `ADMIN_PASSWORD` if the credential itself must be retired.
- Migration `c2d3e4f5a6b7_legacy_admin_session_revocation.py` adds the revocation table. Run `alembic upgrade head` before using the new schema. The demo setup helper generates a per-install `SECRET_KEY` in the ignored `backend/.env` and removes known old weak password placeholders without printing secrets.
- Milestone 7 regression tests cover loopback defaults, optional passwords, logout/replay rejection, bulk token revocation, production legacy-auth blocking, and continued RBAC access.

### Milestone 7 validation

- Backend: upgraded a fresh disposable SQLite database to Alembic head `c2d3e4f5a6b7`, then ran `python3 -m pytest -q tests`: **708 passed, 14 skipped, 0 failed** in 285.22 seconds. No PostgreSQL server or unknown database was used.
- The backend run emitted four non-failing SQLAlchemy warnings: two async SQLite connection-cleanup warnings in `test_phase10_auto_publish.py::test_general_book_mapping_is_unchanged`, plus two SQLite warnings about reflection of the expression-based curriculum index.
- Focused checks also passed: `test_admin_billing_and_user_management` (1 passed) and `test_migration_single_head_and_guarded_downgrade` (1 passed). The new migration's upgrade/downgrade/upgrade round-trip was verified on a disposable SQLite database.
- Frontend validation passed with Node `22.23.5`, npm `10.9.9`, and Vitest `4.1.12`: ESLint, all **189 Vitest tests**, and the Next.js production build.
- `python3 -m compileall` and `bash -n scripts/run-live-demo.sh` passed. The PostgreSQL-specific smoke test was not run in this milestone; SQLite does not establish PostgreSQL production compatibility.

## 1. Historical verification results (earlier Phase 7 snapshot)

| Check | Result |
|---|---|
| `pytest -q tests` (default environment) | **308 passed, 1 skipped** |
| `pytest -q tests` with `PHASE4_PG_URL` set (real PostgreSQL 16.2) | **309 passed, 0 skipped** |
| Phase 7 targeted tests (`test_phase7_hardening.py`, `test_phase7_followup.py`) | 10 + 14 = 24 passed |
| `alembic upgrade head` on a fresh **PostgreSQL 16.2** database | OK (head `d4e5f6a7b8c9`) |
| `alembic check` on the same PostgreSQL database | **No new upgrade operations detected** |
| `alembic downgrade c3d4e5f6a7b8` then `upgrade head` (PostgreSQL) | OK (migration is reversible) |
| `alembic check` on the SQLite development database | Dialect-only type drift (`JSONB`→`JSON`), unchanged from the previous audit; not a schema gap |
| `tsc --noEmit` | Clean (exit 0) |
| `npm run build` | Passed |
| Production start on PostgreSQL (`APP_ENV=production`, strong secrets) | `GET /health` → `{"status":"ok","mode":"production"}`; `GET /api/v1/curriculum/grades` → 200 |
| Production start with weak secrets (`ADMIN_PASSWORD=123`, no `SECRET_KEY`) | Refused at startup (uvicorn exit 3) with the reason in the log |

### PostgreSQL environment used for these results

Docker is not available in the audit sandbox, and there was no system PostgreSQL. The results above
come from an **embedded PostgreSQL 16.2** server (`pgserver` 0.1.4, a real Postgres binary) running
on a Unix socket. It is a genuine PostgreSQL server, so migrations and queries are real, but it is
not the production container.

**First action before any deployment:** run `alembic upgrade head` and `alembic check` against the
production PostgreSQL (section 4, step 2). Do this before starting the API.

## 2. Work completed in this revision

### 2.1 Student access to source figures (`/api/v1/curriculum/books/{book_id}/figures/{figure_id}/image`)

- Previously the student reader (`/study/[bookId]`) got figure metadata from
  `/api/v1/immersive/books/{id}/pages/{n}` (student-scoped, `ready` books only) and showed captions
  only. It never loaded image bytes, so it did not use the admin route.
- A new read-only endpoint now serves figure images to students. It requires `require_student`,
  checks the `immersive_reader` capability, returns 404 unless the book is `ready`, requires the
  figure to belong to that book, and refuses any path outside that book's `figures/` folder.
- `/api/v1/admin/kb/figures/{id}/image` is unchanged and still admin-only.
- Tests: `test_student_figure_image_only_for_ready_books`,
  `test_student_figure_image_refuses_paths_outside_book_folder`.
- **Note:** the reader UI does not render these images yet. The endpoint is ready for that UI.

### 2.2 Production startup guard (`app/core/production_guard.py`)

- New setting `APP_ENV` (alias `ENVIRONMENT`), default `local`.
- With `APP_ENV=production` (or `prod`), startup raises `RuntimeError` and stops when:
  - a configured `ADMIN_PASSWORD` is a known weak value, shorter than 12 characters, or starts with
    `change_me` / `replace_with`;
  - `SECRET_KEY` is missing, shorter than 32 characters, or a placeholder.
- The legacy shared-password route is disabled in production regardless of password settings. Outside production, an unset `ADMIN_PASSWORD` disables that route; a configured weak value still triggers a warning.
- `.env.example` placeholders are rejected in production on purpose, so the operator must replace them.
- Tests: 7 cases in `test_phase7_followup.py`, including the `ENVIRONMENT` alias.

### 2.3 Per-capability quota and textbook grounding guard (Phase 5 open items)

**Per-capability quota.**
- Usage counters were already stored per `feature_key` in `user_quotas`. The limits were global, so
  every capability shared one cap value.
- Limits can now be overridden per capability under `billing_settings.system_config.quotas.per_feature`.
  Omitted fields inherit the global value.
- Enforcement (`enforce_ai_quota`, the per-minute rate bucket, and `get_quota_snapshot`) uses the
  effective limits for the feature.
- Admin API: `GET /api/v1/admin/quotas` (now also returns `feature_overrides`),
  `PUT /api/v1/admin/quotas/features/{feature_key}`, and `DELETE /api/v1/admin/quotas/features/{feature_key}`.
  Keys must match `^[a-z][a-z0-9_]{1,63}$`.
- The global `PUT /api/v1/admin/quotas` previously overwrote the whole quotas block. It now keeps
  the overrides. This was found while writing the test.
- `/admin` → "سقف مصرف به‌تفکیک قابلیت" section: lists overrides, adds or updates one, and removes one.
- Test: `test_per_capability_quota_override_is_isolated_and_admin_managed`.

**Textbook grounding guard (`app/services/grounding_guard.py`).**
- Runs inside `capability_runtime` (`run_capability_text` and `run_capability_json`) for every call
  scoped to one book. It checks the citations against the database:
  - the book exists and is `ready`;
  - each citation has the same `book_id` (no cross-book references);
  - each `pdf_page_index` exists in that book;
  - each `printed_page_number` equals the stored value.
- The guard itself is non-raising and writes suspicious results to `ai_audit_logs` as
  `flagged` decisions with `flag_reason=grounding_mismatch`.
- Enforcement is selected by the caller: strict textbook-bound calls in
  `capability_runtime` refuse delivery (HTTP 422) for invalid citations, cross-book references,
  missing/unapproved pages, and incorrect printed page numbers. Non-strict calls retain
  flag-only compatibility.
- **Latest hardening (2026-12-08):** if a strict call cannot run the grounding check because the
  DB/session/guard is unavailable, it now fails closed with HTTP 503 rather than delivering an
  unverified answer. Explicit page references in answer text are also checked against the
  delivered citations; fabricated page numbers are refused.
- Audit logging remains best-effort so an audit-write outage does not crash the request; this is
  separate from the source-validation decision.
- Regression tests: `backend/tests/test_grounding_guard_fail_closed.py` covers unavailable
  validation, non-strict compatibility, fabricated page rejection, and valid page acceptance.

### 2.4 Feedback flag ownership

- The rule requested is: allow the flag when `audit.user_id == current_user.id` or `audit.user_id is None`,
  otherwise refuse. **The current code already implements exactly this** (`if row.user_id is not None and row.user_id != user.id` → 403).
  A tighter variant from the previous session was reverted because it broke the existing product test.
- Added the negative test `test_student_cannot_flag_another_users_audit_row`: another student's row
  returns 403 and is not modified.
- `test_student_can_flag_an_ai_answer_into_admin_queue` still passes unchanged.

### 2.5 PostgreSQL drift fix (migration `d4e5f6a7b8c9`)

Found by running `alembic check` on real PostgreSQL. Only PostgreSQL is affected:
- `plans.code`, `users.phone_number`, and `user_sessions.token_nonce` had a `uq_*` unique constraint
  beside a plain `ix_*` index, while the models declare a single unique `ix_*` index. Uniqueness was
  already enforced, so the fix only aligns the names and makes the enforcement match the model.
- `flashcard_decks.user_id` and `flashcard_reviews.user_id` were `VARCHAR(64)` in the database and
  `VARCHAR(36)` in the models. User ids are UUIDs (36 characters), so the width is aligned to the model.
- The migration is reversible (`downgrade` restores the previous shape; verified).

### 2.6 Also in this revision

- `/admin` quota copy now says "برای هر کاربر و هر قابلیت" (the counters are per capability).
- `.env.example` documents `APP_ENV`.
- `docker-compose.yml` has a header comment that points to the production runbook.

## 3. Skipped test explained

The single skip in a default `pytest` run is `tests/test_phase4_postgres_smoke.py:30`:
`set PHASE4_PG_URL to run the PostgreSQL smoke test`.

- It exercises `create_all`/`drop_all` on a real PostgreSQL database, so it cannot run on SQLite.
- It is skipped by design when `PHASE4_PG_URL` is not set (CI and the local default do not have a PostgreSQL server).
- With `PHASE4_PG_URL` pointing at PostgreSQL 16.2 it **passes** (309 passed, 0 skipped).
- **Warning:** the smoke test drops every table at teardown. Never point `PHASE4_PG_URL` at a database
  you want to keep. Use a dedicated, empty database.

## 4. Production run (exact sequence)

Run from the repository root. Use a dedicated PostgreSQL database for production.

**Step 1: configure secrets (once, never commit them).**
```bash
cp .env.example .env            # Compose variables (POSTGRES_*)
cp .env.example backend/.env    # backend settings
```
Edit `backend/.env` and set at least:
`APP_ENV=production`, `DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST:5432/DB`,
`SECRET_KEY` (32+ characters,
e.g. `python3 -c "import secrets;print(secrets.token_urlsafe(48))"`), `LLM_BASE_URL`, `LLM_API_KEY`,
the `VISION_MODEL_*` values, and `DEMO_MODE=false`.

**Step 2: start infrastructure (PostgreSQL, Qdrant, Redis).**
```bash
docker compose up -d postgres qdrant redis
```
Compose binds these ports to `127.0.0.1` only.

**Step 3: install the backend and migrate. Stop if either command fails.**
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
.venv/bin/alembic check        # must print: No new upgrade operations detected.
```

**Step 4: start the API (single worker: the rate limiter is in-process when Redis is not set).**
```bash
APP_ENV=production .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```
Check: `curl -s http://127.0.0.1:8000/health` must return `{"status":"ok","mode":"production"}`.

**Step 5: build and start the web app (in another terminal, from the repository root).**
```bash
cd frontend
npm ci
BACKEND_ORIGIN=http://127.0.0.1:8000 npm run build
BACKEND_ORIGIN=http://127.0.0.1:8000 npm run start -- -p 3000
```
The Next.js server proxies `/api/*` to `BACKEND_ORIGIN`, so the browser never reaches the API directly.
Put a TLS reverse proxy in front of port 3000 (and do not expose 8000 or the infrastructure ports).

## 5. Open items and residual risk

- **Feedback flag on an unowned audit row (accepted, low):** a student who knows the id of an audit row
  with `user_id = NULL` can add a flag. The flag only adds a queue entry and changes no content.
  Revisit if audit ids become guessable.
- **Grounding guard is detect-and-flag only:** it does not remove or rewrite citations. Admins must
  review `grounding_mismatch` rows in the audit queue.
- **Quota counters are per capability:** a user's daily cap applies to each capability separately,
  not to all capabilities combined. The per-capability override makes this explicit. A combined cap
  would be a separate change.
- **Legacy shared-password/header credentials are not an RBAC account:** unset `ADMIN_PASSWORD` to keep the route disabled; when intentionally used for local development, rotate it if the password itself is exposed. Issued HMAC tokens can be revoked with logout or the revoke-all endpoint.
- **Image endpoint not yet used by the reader UI** (section 2.1).
- **Docker not verified in this sandbox:** the Compose file is infrastructure-only and its only change is a comment.
  Run `docker compose config` on the target host.
- **Earlier carry-over:** the Phase 5 open item for a deterministic text-to-book check outside Living Book is now
  covered by the shared grounding guard. Its scope is citation validation, not semantic answer checking.

## 6. Earlier audit results (unchanged from the first revision)

- **IDOR candidates verified scoped:** `deep_solve_service.get_owned`, `notebook_service` (`_owned_notebook`,
  `_owned_block`), `flashcard_sources` (`user_id` checks), `mistake_bank_service._owned`, account storage
  (`user_id` and `status=active`), and `api/kb.py` figure image (router-level `require_admin`).
- **Uploads:** `services/upload_guard.py` checks magic bytes for personal uploads, chat audio (against the
  declared MIME type), and admin PDF uploads. Admin stored suffixes are server-chosen.
- **Persian search:** `services/search_normalize.py` folds `ي/ك/ة` and ZWNJ for chat and curriculum search
  (Python and SQL sides). RAG already normalized these.
- **Provider probe audit:** every `probe_endpoint` call writes a `provider_probe` audit row without the key.
- **Secrets:** provider responses return `api_key: None`. `probe_endpoint` scrubs keys from errors. No
  `NEXT_PUBLIC_*` secrets and no frontend console logging.
- **XSS:** SVG is sanitized with DOMPurify plus an allowlist, and never during SSR. Mermaid runs with
  `securityLevel: "strict"` after a safety check.
- **AI governance:** SDK and HTTP calls for AI live only in `core/llm_client.py`, reached only through `ai_gateway.py`.
- **Capabilities:** `api/exams.py` enforces the `quiz` capability. Account, curriculum, and kb routes have no
  capability check, and they are not AI-backed (kb is admin-only).
- **Content serving:** HTML is served as `text/plain` unless downloaded, with `nosniff`.
