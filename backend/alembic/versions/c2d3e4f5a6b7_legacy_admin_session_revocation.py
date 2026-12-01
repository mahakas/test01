"""Persist revocation state for local legacy admin tokens.

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: str | Sequence[str] | None = "b1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "legacy_admin_sessions",
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("nonce"),
    )
    op.create_index(
        "ix_legacy_admin_sessions_expires_at",
        "legacy_admin_sessions",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_legacy_admin_sessions_revoked_at",
        "legacy_admin_sessions",
        ["revoked_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_legacy_admin_sessions_revoked_at", table_name="legacy_admin_sessions")
    op.drop_index("ix_legacy_admin_sessions_expires_at", table_name="legacy_admin_sessions")
    op.drop_table("legacy_admin_sessions")
