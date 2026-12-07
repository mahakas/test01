"""Phase 13: official catalog verification constraints and program source URLs.

Revision ID: a0b1c2d3e4f5
Revises: f9a0b1c2d3e4
Create Date: 2026-12-06 00:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a0b1c2d3e4f5"
down_revision = "f9a0b1c2d3e4"
branch_labels = None
depends_on = None

_PARTIAL_INDEX_NAME = "uq_catalog_textbook_year_national_code"
_PARTIAL_WHERE = sa.text("national_code IS NOT NULL AND academic_year_id IS NOT NULL")


def _column_names(conn, table_name: str) -> set[str]:
    inspector = sa.inspect(conn)
    if table_name not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def _index_names(conn, table_name: str) -> set[str]:
    inspector = sa.inspect(conn)
    if table_name not in inspector.get_table_names():
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    conn = op.get_bind()

    if "source_url" not in _column_names(conn, "program_availability"):
        with op.batch_alter_table("program_availability") as batch_op:
            batch_op.add_column(sa.Column("source_url", sa.String(length=1024), nullable=True))

    if _PARTIAL_INDEX_NAME not in _index_names(conn, "catalog_textbooks"):
        op.create_index(
            _PARTIAL_INDEX_NAME,
            "catalog_textbooks",
            ["academic_year_id", "national_code"],
            unique=True,
            sqlite_where=_PARTIAL_WHERE,
            postgresql_where=_PARTIAL_WHERE,
        )


def downgrade() -> None:
    conn = op.get_bind()

    if _PARTIAL_INDEX_NAME in _index_names(conn, "catalog_textbooks"):
        op.drop_index(_PARTIAL_INDEX_NAME, table_name="catalog_textbooks")

    if "source_url" in _column_names(conn, "program_availability"):
        with op.batch_alter_table("program_availability") as batch_op:
            batch_op.drop_column("source_url")
