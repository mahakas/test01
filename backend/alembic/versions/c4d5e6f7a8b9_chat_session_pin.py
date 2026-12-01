"""Pinned chat sessions: per-chat pin for the sidebar's recent list.

Adds ``chat_sessions.pinned`` so a student can keep a conversation at the top of
the rail. Pinning is per-chat (not per-user-list) and never changes
``updated_at``, so a pin does not rewrite "last activity".

Revision ID: c4d5e6f7a8b9
Revises: a7b8c9d0e1f2
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c4d5e6f7a8b9"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_sessions",
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("chat_sessions", "pinned")
