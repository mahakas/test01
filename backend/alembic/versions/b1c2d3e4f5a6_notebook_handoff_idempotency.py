"""Enforce atomic idempotency for notebook tutor handoffs.

Revision ID: b1c2d3e4f5a6
Revises: a7b6c5d4e3f2
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: str | Sequence[str] | None = "a7b6c5d4e3f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notebook_blocks", sa.Column("handoff_conversation_id", sa.String(length=300), nullable=True))
    op.add_column("notebook_blocks", sa.Column("handoff_message_id", sa.String(length=300), nullable=True))

    # Preserve every existing block. For legacy duplicates, index only the
    # earliest-position/lowest-ID row as the canonical replay target; remaining rows retain their
    # metadata/content and NULL index columns, which do not collide in either
    # SQLite or PostgreSQL unique indexes.
    bind = op.get_bind()
    blocks = sa.table(
        "notebook_blocks",
        sa.column("id", sa.Integer()),
        sa.column("notebook_id", sa.Integer()),
        sa.column("position", sa.Integer()),
        sa.column("metadata_json", sa.JSON()),
        sa.column("handoff_conversation_id", sa.String(length=300)),
        sa.column("handoff_message_id", sa.String(length=300)),
    )
    rows = bind.execute(
        sa.select(blocks.c.id, blocks.c.notebook_id, blocks.c.metadata_json).order_by(
            blocks.c.notebook_id.asc(), blocks.c.position.asc(), blocks.c.id.asc()
        )
    ).mappings()
    seen: set[tuple[int, str, str]] = set()
    for row in rows:
        metadata = row["metadata_json"] or {}
        if not isinstance(metadata, dict):
            continue
        conversation_id = str(metadata.get("conversation_id") or "")[:300].strip()
        message_id = str(metadata.get("message_id") or "")[:300].strip()
        if not conversation_id or not message_id:
            continue
        identity = (row["notebook_id"], conversation_id, message_id)
        if identity in seen:
            continue
        seen.add(identity)
        bind.execute(
            sa.update(blocks)
            .where(blocks.c.id == row["id"])
            .values(
                handoff_conversation_id=conversation_id,
                handoff_message_id=message_id,
            )
        )

    op.create_index(
        "uq_notebook_blocks_handoff_identity",
        "notebook_blocks",
        ["notebook_id", "handoff_conversation_id", "handoff_message_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_notebook_blocks_handoff_identity", table_name="notebook_blocks")
    with op.batch_alter_table("notebook_blocks") as batch_op:
        batch_op.drop_column("handoff_message_id")
        batch_op.drop_column("handoff_conversation_id")
