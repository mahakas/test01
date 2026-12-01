"""Phase 07: durable KB ingestion jobs (lease, heartbeat, retry, idempotency).

Adds the durable-job columns to ``kb_ingestion_jobs`` without touching any
existing column or row: the old contract (statuses queued/running/completed/
failed/cancelled, progress counters, timestamps) is preserved verbatim — the
new columns are nullable or carry safe server defaults, so the existing
BackgroundTasks-driven rows keep working unchanged.

- job_type / attempt_count / max_attempts — bounded retry bookkeeping
- heartbeat_at / claimed_by — exclusive claim + stale-worker detection
- current_stage — real worker progress stage for the admin UI
- idempotency_key — duplicate enqueue/delivery is a no-op while a job with the
  same key is still active (queued/running/retrying)
- safe_error_code / result_reference — machine-readable, secret-free
- Index (status, created_at) — the worker claim query

Revision ID: d9e0f1a2b3c4
Revises: b5c6d7e8f9a0
Create Date: 2026-11-24

Both SQLite and PostgreSQL are supported (add_column only, no server-side
ALTER TYPE, no NOT NULL without server default).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d9e0f1a2b3c4"
down_revision = "b5c6d7e8f9a0"
branch_labels = None
depends_on = None

_NEW_COLUMNS = (
    sa.Column("job_type", sa.String(32), server_default="book_ingest", nullable=False),
    sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
    sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("claimed_by", sa.String(120), nullable=True),
    sa.Column("current_stage", sa.String(120), nullable=True),
    sa.Column("idempotency_key", sa.String(128), nullable=True),
    sa.Column("safe_error_code", sa.String(64), nullable=True),
    sa.Column("result_reference", sa.String(255), nullable=True),
)


def upgrade() -> None:
    for column in _NEW_COLUMNS:
        op.add_column("kb_ingestion_jobs", column)
    op.create_index(
        "ix_kb_ingestion_jobs_claim", "kb_ingestion_jobs", ["status", "created_at"]
    )
    op.create_index(
        "ix_kb_ingestion_jobs_idempotency", "kb_ingestion_jobs", ["idempotency_key"]
    )


def downgrade() -> None:
    op.drop_index("ix_kb_ingestion_jobs_idempotency", table_name="kb_ingestion_jobs")
    op.drop_index("ix_kb_ingestion_jobs_claim", table_name="kb_ingestion_jobs")
    for column in reversed(_NEW_COLUMNS):
        op.drop_column("kb_ingestion_jobs", column.name)
