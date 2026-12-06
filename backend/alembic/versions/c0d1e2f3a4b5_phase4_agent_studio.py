"""Phase 4 (T4.3): Agent Studio tables (agent_definitions, agent_tool_bindings, agent_execution_traces).

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c0d1e2f3a4b5"
down_revision = "b9c0d1e2f3a4"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return name in inspector.get_table_names()


def upgrade() -> None:
    if not _table_exists("agent_definitions"):
        op.create_table(
            "agent_definitions",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("title_fa", sa.String(length=120), nullable=False),
            sa.Column("title_en", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("role_summary_fa", sa.Text(), nullable=False, server_default=""),
            sa.Column("category", sa.String(length=32), nullable=False, server_default="instruction"),
            sa.Column("system_prompt", sa.Text(), nullable=False),
            sa.Column("linked_skill_slug", sa.String(length=64), nullable=True),
            sa.Column("routed_feature_key", sa.String(length=64), nullable=False, server_default="chat"),
            sa.Column("model_override", sa.String(length=255), nullable=True),
            sa.Column("fallback_model", sa.String(length=255), nullable=True),
            sa.Column("temperature", sa.Float(), nullable=False, server_default="0.2"),
            sa.Column("max_steps", sa.Integer(), nullable=False, server_default="4"),
            sa.Column("max_tokens_budget", sa.Integer(), nullable=False, server_default="4096"),
            sa.Column("allowed_roles_json", sa.JSON(), nullable=False),
            sa.Column("handoff_targets_json", sa.JSON(), nullable=False),
            sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("updated_by", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_agent_definitions_linked_skill_slug",
            "agent_definitions",
            ["linked_skill_slug"],
        )

    if not _table_exists("agent_tool_bindings"):
        op.create_table(
            "agent_tool_bindings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "agent_key",
                sa.String(length=64),
                sa.ForeignKey("agent_definitions.key", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("tool_key", sa.String(length=64), nullable=False),
            sa.Column("title_fa", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_read_only", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("requires_confirmation", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("max_calls_per_turn", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("config_json", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("agent_key", "tool_key", name="uq_agent_tool_binding"),
        )
        op.create_index(
            "ix_agent_tool_bindings_agent_key",
            "agent_tool_bindings",
            ["agent_key"],
        )
        op.create_index(
            "ix_agent_tool_bindings_tool_key",
            "agent_tool_bindings",
            ["tool_key"],
        )

    if not _table_exists("agent_execution_traces"):
        op.create_table(
            "agent_execution_traces",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "agent_key",
                sa.String(length=64),
                sa.ForeignKey("agent_definitions.key", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("agent_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(
                "execution_mode",
                sa.String(length=24),
                nullable=False,
                server_default="sandbox_dry_run",
            ),
            sa.Column(
                "trigger_source",
                sa.String(length=32),
                nullable=False,
                server_default="admin_sandbox",
            ),
            sa.Column("actor", sa.String(length=128), nullable=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("session_id", sa.String(length=64), nullable=True),
            sa.Column("routed_to_agent_key", sa.String(length=64), nullable=True),
            sa.Column("input_preview", sa.Text(), nullable=False, server_default=""),
            sa.Column("output_preview", sa.Text(), nullable=True),
            sa.Column("steps_json", sa.JSON(), nullable=False),
            sa.Column("tools_used_json", sa.JSON(), nullable=False),
            sa.Column("step_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_steps_limit", sa.Integer(), nullable=False, server_default="4"),
            sa.Column("tokens_in", sa.Integer(), nullable=False, default=0, server_default="0"),
            sa.Column("tokens_out", sa.Integer(), nullable=False, default=0, server_default="0"),
            sa.Column("token_budget_limit", sa.Integer(), nullable=False, server_default="4096"),
            sa.Column("provider_name", sa.String(length=120), nullable=True),
            sa.Column("model_name", sa.String(length=255), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="success"),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_agent_execution_traces_agent_key",
            "agent_execution_traces",
            ["agent_key"],
        )
        op.create_index(
            "ix_agent_execution_traces_user_id",
            "agent_execution_traces",
            ["user_id"],
        )
        op.create_index(
            "ix_agent_execution_traces_session_id",
            "agent_execution_traces",
            ["session_id"],
        )
        op.create_index(
            "ix_agent_execution_traces_status",
            "agent_execution_traces",
            ["status"],
        )
        op.create_index(
            "ix_agent_execution_traces_created_at",
            "agent_execution_traces",
            ["created_at"],
        )


def downgrade() -> None:
    if _table_exists("agent_execution_traces"):
        op.drop_table("agent_execution_traces")
    if _table_exists("agent_tool_bindings"):
        op.drop_table("agent_tool_bindings")
    if _table_exists("agent_definitions"):
        op.drop_table("agent_definitions")
