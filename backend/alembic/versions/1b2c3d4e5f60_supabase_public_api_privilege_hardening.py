"""Harden Supabase public Data API grants.

Revision ID: 1b2c3d4e5f60
Revises: 0a1b2c3d4e5f
Create Date: 2026-12-08
"""

from __future__ import annotations

from alembic import op

revision = "1b2c3d4e5f60"
down_revision = "0a1b2c3d4e5f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # This migration changes PostgreSQL roles, ACLs, and default privileges.
    # SQLite is used by a subset of the legacy migration-chain tests and has
    # no equivalent privilege model; keep those schema-only tests portable.
    if op.get_bind().dialect.name != "postgresql":
        return

    # The application uses its authenticated backend and a server-side PostgreSQL
    # connection. Do not expose internal application tables to Supabase's browser
    # Data API roles. RLS remains enabled as defense in depth.
    op.execute(
        """
        DO $migration$
        DECLARE
            role_name text;
        BEGIN
            FOR role_name IN
                SELECT rolname
                FROM pg_catalog.pg_roles
                WHERE rolname IN ('anon', 'authenticated')
            LOOP
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM %I',
                    role_name
                );
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM %I',
                    role_name
                );
            END LOOP;

            -- These two curriculum lookup tables intentionally remain public-read.
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'anon') THEN
                GRANT SELECT ON TABLE public.grades, public.majors TO anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'authenticated') THEN
                GRANT SELECT ON TABLE public.grades, public.majors TO authenticated;
            END IF;

            -- Event-trigger execution does not require client EXECUTE grants.
            -- Keep the trigger owned by its database owner, not callable as an RPC.
            IF to_regprocedure('public.rls_auto_enable()') IS NOT NULL THEN
                REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC;
                FOR role_name IN
                    SELECT rolname
                    FROM pg_catalog.pg_roles
                    WHERE rolname IN ('anon', 'authenticated', 'service_role')
                LOOP
                    EXECUTE format(
                        'REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM %I',
                        role_name
                    );
                END LOOP;
            END IF;

            -- Prevent future objects created by the migration owner from being
            -- exposed automatically. current_user is the role running Alembic
            -- (postgres in the hosted project; iran_tutor in isolated CI).
            FOR role_name IN
                SELECT rolname
                FROM pg_catalog.pg_roles
                WHERE rolname IN ('anon', 'authenticated')
            LOOP
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON TABLES FROM %I',
                    current_user, role_name
                );
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I',
                    current_user, role_name
                );
            END LOOP;

            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
                current_user
            );
            FOR role_name IN
                SELECT rolname
                FROM pg_catalog.pg_roles
                WHERE rolname IN ('anon', 'authenticated', 'service_role')
            LOOP
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM %I',
                    current_user, role_name
                );
            END LOOP;
        END
        $migration$;
        """
    )


def downgrade() -> None:
    # Intentionally do not restore broad anon/authenticated grants. Re-exposing
    # every public table on downgrade would silently undo the security boundary.
    # Any required public endpoint must be granted explicitly in a reviewed
    # forward migration with a matching RLS policy.
    pass
