"""Phase 14 (T14.4) ops indexes — analytics range scans on learning_events.created_at.

The roadmap risk note flags analytical queries over ``ai_audit_logs`` and
``learning_events``. ``ai_audit_logs`` already carries ``ix_ai_audit_logs_created_at``;
this adds the matching time index for ``learning_events`` (its composite indexes
only help when a user_id or event_type filter is also present). Monthly
partitioning / materialized views for very large tables are documented in
``docs/OPERATIONS_RUNBOOK.md``.

Revision ID: 0a1b2c3d4e5f
Revises: a0b1c2d3e4f5
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op

revision = "0a1b2c3d4e5f"
down_revision = "a0b1c2d3e4f5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_learning_events_created_at", "learning_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_learning_events_created_at", table_name="learning_events")
