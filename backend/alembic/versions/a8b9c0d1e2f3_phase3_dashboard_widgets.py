"""Phase 3 (T3.1): dashboard widget registry & user layout tables.

Adds:
  * widget_definitions
  * role_default_widget_configs
  * user_dashboard_layouts

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a8b9c0d1e2f3"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())

    if "widget_definitions" not in existing:
        op.create_table(
            "widget_definitions",
            sa.Column("key", sa.String(length=64), nullable=False),
            sa.Column("title_fa", sa.String(length=120), nullable=False),
            sa.Column("title_en", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
            sa.Column("icon", sa.String(length=64), nullable=False, server_default="LayoutGrid"),
            sa.Column("category", sa.String(length=32), nullable=False, server_default="learning"),
            sa.Column("required_capability", sa.String(length=64), nullable=True),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("default_column", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("default_span", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("default_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("allowed_roles_json", sa.JSON(), nullable=False),
            sa.Column("allowed_plans_json", sa.JSON(), nullable=False),
            sa.Column("config_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("key"),
        )

    if "role_default_widget_configs" not in existing:
        op.create_table(
            "role_default_widget_configs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("role_code", sa.String(length=32), nullable=False),
            sa.Column("widget_key", sa.String(length=64), nullable=False),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("column_index", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["widget_key"],
                ["widget_definitions.key"],
                name="fk_role_default_widget_configs_widget_key",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("role_code", "widget_key", name="uq_role_default_widget_config"),
        )
        op.create_index(
            "ix_role_default_widget_configs_role_code",
            "role_default_widget_configs",
            ["role_code"],
        )
        op.create_index(
            "ix_role_default_widget_configs_widget_key",
            "role_default_widget_configs",
            ["widget_key"],
        )

    if "user_dashboard_layouts" not in existing:
        op.create_table(
            "user_dashboard_layouts",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("items_json", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name="fk_user_dashboard_layouts_user_id",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", name="uq_user_dashboard_layouts_user_id"),
        )
        op.create_index(
            "ix_user_dashboard_layouts_user_id",
            "user_dashboard_layouts",
            ["user_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "user_dashboard_layouts" in existing:
        op.drop_table("user_dashboard_layouts")
    if "role_default_widget_configs" in existing:
        op.drop_table("role_default_widget_configs")
    if "widget_definitions" in existing:
        op.drop_table("widget_definitions")
