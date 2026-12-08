# Supabase database audit and migration readiness

**Project:** `jmqgzaqydvkjysqlaloe`  
**Database:** PostgreSQL 17.11  
**Plan:** Free  
**Audit date:** 2026-12-08  
**Scope:** Read-only inspection only. No schema, policy, privilege, or row changes have been applied.

## Executive result

The project was successfully restored and is now `ACTIVE_HEALTHY`. The connected database is **behind the current application migration chain** and is not ready for an application deployment using the current `gpt` branch.

- Supabase migration registry: 6 entries (`enable_pgvector_and_trgm`, `apply_alembic_schema`, curriculum seed, auth/plans/usage, profile/preferences/storage/session, admin preferences/page original).
- Current database Alembic revision: `b3c4d5e6f7a8`.
- The current `gpt` branch contains many Alembic revisions after `b3c4d5e6f7a8`; the exact active head(s) are now printed and verified by the CI upgrade-path job (`alembic heads` / `alembic current`). A previous audit note naming `0a1b2c3d4e5f` as the head was stale and must not be used as the deployment target.
- Current database: 41 public tables; several core and later-phase tables required by the current application are absent. `ai_providers`, `feature_model_routes`, `ai_audit_logs`, `user_quotas`, `ai_credit_ledger`, `ai_credit_wallets`, `answer_verification_policies`, `agent_definitions`, `classrooms`, `parent_school_courses`, `extracted_formulas` and `learning_events` are missing.
- All 41 public tables have RLS enabled.
- Only 2 public RLS policies exist: public SELECT on `grades` and `majors`.
- 0 public users, 0 books, 0 book pages, 0 embeddings, 0 sessions, 0 payment transactions and 0 Storage objects were found. Existing rows are seed/configuration metadata (education catalog, plans, billing settings, catalog source and rights review).
- Seed/configuration rows do exist and must be preserved: education catalog, plans, billing settings, catalog source metadata and source-rights review metadata.

## Important schema drift

The following application tables are absent from the connected database, although they are part of the current application schema/migration chain:

- `ai_providers`
- `feature_model_routes`
- `ai_audit_logs`
- `user_quotas`
- `ai_credit_ledger` / `ai_credit_wallets`
- `answer_verification_policies`
- `agent_definitions`
- `classrooms`
- `parent_school_courses`
- `extracted_formulas`
- `learning_events`
- `ai_credit_transactions`

This is not a harmless warning: the current backend may query tables that do not yet exist in this Supabase database. The database must be upgraded through the reviewed Alembic chain before the current application can rely on it.

## Extensions and Edge Functions

- `vector` (pgvector) 0.8.2 is installed in schema `extensions`.
- `pg_trgm`, `pgcrypto`, `pg_stat_statements` and `uuid-ossp` are installed.
- No Supabase Edge Functions are currently deployed.

## RLS and grants

- All 41 public tables have RLS enabled.
- Only `grades` and `majors` have policies, each allowing SELECT for `anon` and `authenticated`.
- The other 39 tables have no policies. With RLS enabled, the Data API denies access by default; this is fail-closed, not evidence of public data exposure.
- `anon` and `authenticated` have broad SQL table grants on public tables. RLS currently blocks access where no policy exists. Before exposing any table through the Data API, define narrowly scoped policies and review grants. The frontend does not depend on `@supabase/supabase-js`; application data access is server-side through SQLAlchemy and `DATABASE_URL`. Verify the configured database role in the deployment environment before production. Do not add client policies merely to silence the linter.

## Security findings

- No critical Supabase security findings were returned.
- Supabase linter warnings identify `public.rls_auto_enable()` as a SECURITY DEFINER function executable by `anon` and `authenticated`. Inspection shows it is an event-trigger function attached to the `ensure_rls` `ddl_command_end` event trigger, has a fixed `search_path=pg_catalog`, and only enables RLS on newly created public tables. Treat this as a platform/project automation warning; do not drop or rewrite it without verifying Supabase's event-trigger requirements.
- Supabase reports 39 tables with RLS enabled but no policy. This is expected to deny Data API access; policies should be added only for intended client access.
- Two duplicate-index warnings:
  - `payment_transactions`: `ix_payment_transactions_user_id` and `ix_payment_user`
  - `plans`: `plans_code_key` and `uq_plans_code`
- Four unindexed foreign keys were reported on `books`, `catalog_sources`, and `curriculum_majors`.
- 51 unused-index notices were returned. Since the database has very little activity and many tables are empty, these are not sufficient evidence to drop indexes.
- RLS linter reference: https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy
- SECURITY DEFINER linter reference: https://supabase.com/docs/guides/database/database-linter?lint=0028_anon_security_definer_function_executable
- Duplicate-index linter reference: https://supabase.com/docs/guides/database/database-linter?lint=0009_duplicate_index
- Unindexed-FK linter reference: https://supabase.com/docs/guides/database/database-linter?lint=0001_unindexed_foreign_keys

## Backup requirement before migration

The organization is on Supabase Free. Free projects can pause after a period of inactivity and do not include automatic daily backups; a manual logical export is required before schema upgrades. This is not a suitable default for a continuously available production database. Official references: https://supabase.com/docs/guides/platform/backups and https://supabase.com/pricing
https://supabase.com/docs/guides/platform/backups

A manual encrypted backup workflow has been added:

`.github/workflows/supabase-pre-migration-backup.yml`

Before running it, add these GitHub repository Actions secrets (Settings → Secrets and variables → Actions):

1. `SUPABASE_DB_URL`: the PostgreSQL connection URI from Supabase. Prefer the Session Pooler URI (not Transaction Pooler) if direct IPv6 connectivity is unavailable; include `sslmode=require`. Never paste this value into chat or commit it.
2. `BACKUP_PASSPHRASE`: a strong, unique passphrase of at least 24 characters. Keep it outside GitHub and store it safely.

Then run the `supabase-pre-migration-backup` workflow on branch `gpt`. It uses PostgreSQL 17 `pg_dump`, validates the archive with `pg_restore --list`, encrypts the dump with AES-256 before uploading an Actions artifact, and publishes only the encrypted artifact plus its SHA-256 checksum. The artifact is retained for 7 days; download it and keep an off-site copy before proceeding.

Database dumps do not include Storage object bytes. The current audit found zero rows in `storage.objects`; repeat this check immediately before migration if Storage use changes.

## Safe next sequence

1. Configure the two GitHub Actions secrets and run the encrypted backup workflow.
2. A CI migration-upgrade test has been added: it starts at `b3c4d5e6f7a8`, upgrades to the current Alembic head, prints the active head/current revision, and runs `alembic check`. Its result is pending.
3. Review any migration that changes or drops existing data/constraints; correct migration drift in code first.
4. Only after the backup is available and the upgrade-path test passes, apply the reviewed Alembic upgrade to this Supabase project.
5. Verify the resulting Alembic revision, schema/model parity, critical indexes, RLS state, policies, and Supabase advisors.
6. Do not grant client access to the 39 policy-less tables unless a specific application feature requires it and a table-specific ownership policy has been tested.

## Migration workflow

A guarded manual workflow is also available:

`.github/workflows/supabase-apply-alembic-migrations.yml`

It runs only on branch `gpt`, requires the `backup_confirmed=true` dispatch input, verifies the database is still at the audited starting revision `b3c4d5e6f7a8`, then applies `alembic upgrade head` and runs `alembic check`. It uses the same `SUPABASE_DB_URL` secret and converts the standard PostgreSQL URI to the async SQLAlchemy driver format. The CI path test from `b3c4d5e6f7a8` to the current branch head has passed in the isolated PostgreSQL job; the complete CI suite is tracked separately.

## Current status

**Read-only audit complete; production database migration intentionally not started.** The next blocking prerequisite is the encrypted logical backup, because the Free plan has no automatic backups and the database contains seed/configuration data that must be preserved. The manual Alembic upgrade workflow is ready but must not be dispatched until that backup is safely stored.
