"""Phase 1 (T1.5): add ON DELETE SET NULL foreign keys for legacy soft references.

Covers:
  * users.plan_id           -> plans.id (SET NULL) + index ix_users_plan_id
  * chat_sessions.user_id   -> users.id (SET NULL)
  * exam_sessions.user_id   -> users.id (SET NULL)
  * ai_audit_logs.user_id   -> users.id (SET NULL)

Notes:
  * ``users.plan_code`` intentionally allows the virtual starter value ``"trial"``
    (which has no row in ``plans``), so the database FK attaches to ``users.plan_id``
    instead while backfilling ``plan_id`` from matching ``plans.code`` rows.
  * ``learning_events.user_id`` is an append-only NOT NULL telemetry ledger audited
    by ``backend/scripts/check_orphan_refs.py`` without altering nullability here.
  * Before attaching each FK, dangling nullable references are safely nulled out
    (never deleting user rows, conversations, exams, or audit logs).

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e6f7a8b9c0d1"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None


def _table_names(bind) -> set[str]:
    return set(sa.inspect(bind).get_table_names())


def _has_fk(bind, table: str, name: str) -> bool:
    return any(fk.get("name") == name for fk in sa.inspect(bind).get_foreign_keys(table))


def _has_index(bind, table: str, name: str) -> bool:
    return any(ix.get("name") == name for ix in sa.inspect(bind).get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    tables = _table_names(bind)

    if "users" in tables and "plans" in tables:
        op.execute(
            sa.text(
                "UPDATE users SET plan_id = NULL "
                "WHERE plan_id IS NOT NULL AND plan_id NOT IN (SELECT id FROM plans)"
            )
        )
        op.execute(
            sa.text(
                "UPDATE users SET plan_id = ("
                "  SELECT plans.id FROM plans WHERE plans.code = users.plan_code LIMIT 1"
                ") WHERE plan_id IS NULL AND plan_code IN (SELECT code FROM plans)"
            )
        )
        add_fk = not _has_fk(bind, "users", "fk_users_plan_id_plans")
        add_ix = not _has_index(bind, "users", "ix_users_plan_id")
        if add_fk or add_ix:
            with op.batch_alter_table("users") as batch_op:
                if add_ix:
                    batch_op.create_index("ix_users_plan_id", ["plan_id"], unique=False)
                if add_fk:
                    batch_op.create_foreign_key(
                        "fk_users_plan_id_plans",
                        "plans",
                        ["plan_id"],
                        ["id"],
                        ondelete="SET NULL",
                    )

    for table, fk_name in (
        ("chat_sessions", "fk_chat_sessions_user_id_users"),
        ("exam_sessions", "fk_exam_sessions_user_id_users"),
        ("ai_audit_logs", "fk_ai_audit_logs_user_id_users"),
    ):
        if table in tables and "users" in tables:
            op.execute(
                sa.text(
                    f"UPDATE {table} SET user_id = NULL "
                    f"WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)"
                )
            )
            if not _has_fk(bind, table, fk_name):
                with op.batch_alter_table(table) as batch_op:
                    batch_op.create_foreign_key(
                        fk_name,
                        "users",
                        ["user_id"],
                        ["id"],
                        ondelete="SET NULL",
                    )


def downgrade() -> None:
    bind = op.get_bind()
    tables = _table_names(bind)

    for table, fk_name in (
        ("ai_audit_logs", "fk_ai_audit_logs_user_id_users"),
        ("exam_sessions", "fk_exam_sessions_user_id_users"),
        ("chat_sessions", "fk_chat_sessions_user_id_users"),
    ):
        if table in tables and _has_fk(bind, table, fk_name):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_constraint(fk_name, type_="foreignkey")

    if "users" in tables:
        drop_fk = _has_fk(bind, "users", "fk_users_plan_id_plans")
        drop_ix = _has_index(bind, "users", "ix_users_plan_id")
        if drop_fk or drop_ix:
            with op.batch_alter_table("users") as batch_op:
                if drop_fk:
                    batch_op.drop_constraint("fk_users_plan_id_plans", type_="foreignkey")
                if drop_ix:
                    batch_op.drop_index("ix_users_plan_id")
