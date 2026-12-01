"""Drop redundant single-column indexes on the learning-events ledger.

The ORM declares composite indexes beginning with ``user_id`` and
``event_type``. Those indexes also serve lookups on either leading column;
the two older single-column indexes only added write/storage overhead and
caused PostgreSQL schema drift against the model metadata.

Revision ID: d2e3f4a5b6c7
Revises: c2d3e4f5a6b7
Create Date: 2026-11-30
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "d2e3f4a5b6c7"
down_revision = "c2d3e4f5a6b7"
branch_labels = None
depends_on = None

_TABLE = "learning_events"
_REDUNDANT_INDEXES = (
    "ix_learning_events_user_id",
    "ix_learning_events_event_type",
)


def _index_names() -> set[str]:
    return {
        str(index["name"])
        for index in sa.inspect(op.get_bind()).get_indexes(_TABLE)
        if index.get("name")
    }


def upgrade() -> None:
    existing = _index_names()
    for name in _REDUNDANT_INDEXES:
        if name in existing:
            op.drop_index(name, table_name=_TABLE)


def downgrade() -> None:
    existing = _index_names()
    if _REDUNDANT_INDEXES[0] not in existing:
        op.create_index(_REDUNDANT_INDEXES[0], _TABLE, ["user_id"])
    if _REDUNDANT_INDEXES[1] not in existing:
        op.create_index(_REDUNDANT_INDEXES[1], _TABLE, ["event_type"])
