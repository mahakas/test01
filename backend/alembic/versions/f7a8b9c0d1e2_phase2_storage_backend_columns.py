"""Phase 2 (T2.2): add nullable storage_backend / storage_key columns to file tables.

Adds optional object-storage metadata with full backward-compatibility: legacy rows
keep ``storage_backend IS NULL`` and fall back to their existing local file path.

Tables:
  * books
  * user_files
  * source_figures
  * audio_cache
  * podcast_episodes

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "f7a8b9c0d1e2"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None

_TABLES: tuple[str, ...] = (
    "books",
    "user_files",
    "source_figures",
    "audio_cache",
    "podcast_episodes",
)


def _existing_columns(bind, table: str) -> set[str]:
    return {col["name"] for col in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in _TABLES:
        if table not in tables:
            continue
        cols = _existing_columns(bind, table)
        add_backend = "storage_backend" not in cols
        add_key = "storage_key" not in cols
        if add_backend or add_key:
            with op.batch_alter_table(table) as batch_op:
                if add_backend:
                    batch_op.add_column(sa.Column("storage_backend", sa.String(length=16), nullable=True))
                if add_key:
                    batch_op.add_column(sa.Column("storage_key", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in reversed(_TABLES):
        if table not in tables:
            continue
        cols = _existing_columns(bind, table)
        drop_backend = "storage_backend" in cols
        drop_key = "storage_key" in cols
        if drop_backend or drop_key:
            with op.batch_alter_table(table) as batch_op:
                if drop_key:
                    batch_op.drop_column("storage_key")
                if drop_backend:
                    batch_op.drop_column("storage_backend")
