"""Phase 11 (T11.1–T11.2): 4-tier subscription plan metadata & independent SMS Wallet tables.

Revision ID: f8a9b0c1d2e3
Revises: f4a5b6c7d8e9
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f8a9b0c1d2e3"
down_revision = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def _column_exists(table: str, column: str) -> bool:
    if not _table_exists(table):
        return False
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _install_sms_ledger_triggers() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sms_ledger_no_update
            BEFORE UPDATE ON sms_ledger
            BEGIN
                SELECT RAISE(ABORT, 'sms_ledger is append-only: updates forbidden');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sms_ledger_no_delete
            BEFORE DELETE ON sms_ledger
            BEGIN
                SELECT RAISE(ABORT, 'sms_ledger is append-only: deletes forbidden');
            END;
            """
        )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_sms_ledger_immutable()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'sms_ledger is append-only: % forbidden', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute("DROP TRIGGER IF EXISTS trg_sms_ledger_no_mutation ON sms_ledger;")
        op.execute(
            """
            CREATE TRIGGER trg_sms_ledger_no_mutation
            BEFORE UPDATE OR DELETE ON sms_ledger
            FOR EACH ROW EXECUTE FUNCTION fn_sms_ledger_immutable();
            """
        )


def _drop_sms_ledger_triggers() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_sms_ledger_no_update;")
        op.execute("DROP TRIGGER IF EXISTS trg_sms_ledger_no_delete;")
    elif dialect == "postgresql":
        if _table_exists("sms_ledger"):
            op.execute("DROP TRIGGER IF EXISTS trg_sms_ledger_no_mutation ON sms_ledger;")
        op.execute("DROP FUNCTION IF EXISTS fn_sms_ledger_immutable();")


def upgrade() -> None:
    # T11.1 — Additive metadata columns on `plans` for the 4 official Blueprint tiers + legacy mapping.
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    if _table_exists("plans"):
        with op.batch_alter_table("plans") as batch:
            if not _column_exists("plans", "tier"):
                batch.add_column(
                    sa.Column("tier", sa.String(length=24), nullable=False, server_default="legacy")
                )
            if not _column_exists("plans", "monthly_ai_credits"):
                batch.add_column(
                    sa.Column(
                        "monthly_ai_credits", sa.BigInteger(), nullable=False, server_default="0"
                    )
                )
            if not _column_exists("plans", "monthly_sms_quota"):
                batch.add_column(
                    sa.Column(
                        "monthly_sms_quota", sa.Integer(), nullable=False, server_default="0"
                    )
                )
            if not _column_exists("plans", "legacy_alias_of"):
                batch.add_column(
                    sa.Column("legacy_alias_of", sa.String(length=32), nullable=True)
                )
            if not _column_exists("plans", "is_legacy"):
                batch.add_column(
                    sa.Column(
                        "is_legacy", sa.Boolean(), nullable=False, server_default=sa.false()
                    )
                )
            if not _column_exists("plans", "badge_fa"):
                batch.add_column(sa.Column("badge_fa", sa.String(length=64), nullable=True))
            if not _column_exists("plans", "features_json"):
                batch.add_column(
                    sa.Column("features_json", json_type, nullable=False, server_default="[]")
                )

    # T11.2 — Independent SMS Wallet tables.
    if not _table_exists("sms_wallets"):
        op.create_table(
            "sms_wallets",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("owner_type", sa.String(length=24), nullable=False),
            sa.Column("owner_id", sa.String(length=64), nullable=False),
            sa.Column("title_fa", sa.String(length=120), nullable=False),
            sa.Column("bucket", sa.String(length=24), nullable=False, server_default="general"),
            sa.Column("balance_units", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("reserved_units", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("balance_toman", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column(
                "low_balance_threshold_units",
                sa.Integer(),
                nullable=False,
                server_default="500",
            ),
            sa.Column(
                "critical_reserve_units",
                sa.Integer(),
                nullable=False,
                server_default="100",
            ),
            sa.Column("low_balance_alert_sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "lifetime_credited_units", sa.BigInteger(), nullable=False, server_default="0"
            ),
            sa.Column(
                "lifetime_debited_units", sa.BigInteger(), nullable=False, server_default="0"
            ),
            sa.Column("lifetime_cost_toman", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("owner_type", "owner_id", name="uq_sms_wallets_owner"),
        )
        op.create_index("ix_sms_wallets_owner_type", "sms_wallets", ["owner_type"])
        op.create_index("ix_sms_wallets_owner_id", "sms_wallets", ["owner_id"])
        op.create_index("ix_sms_wallets_bucket", "sms_wallets", ["bucket"])

    if not _table_exists("sms_ledger"):
        op.create_table(
            "sms_ledger",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "wallet_id",
                sa.Integer(),
                sa.ForeignKey("sms_wallets.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("entry_type", sa.String(length=24), nullable=False),
            sa.Column("category", sa.String(length=24), nullable=False, server_default="general"),
            sa.Column("delta_units", sa.BigInteger(), nullable=False),
            sa.Column("balance_after_units", sa.BigInteger(), nullable=False),
            sa.Column("delta_toman", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("balance_after_toman", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("idempotency_key", sa.String(length=160), nullable=False),
            sa.Column("reference_type", sa.String(length=40), nullable=True),
            sa.Column("reference_id", sa.String(length=128), nullable=True),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("actor", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_sms_ledger_wallet_id", "sms_ledger", ["wallet_id"])
        op.create_index("ix_sms_ledger_entry_type", "sms_ledger", ["entry_type"])
        op.create_index("ix_sms_ledger_category", "sms_ledger", ["category"])
        op.create_index(
            "ix_sms_ledger_idempotency_key", "sms_ledger", ["idempotency_key"], unique=True
        )
        op.create_index("ix_sms_ledger_reference_id", "sms_ledger", ["reference_id"])
        op.create_index("ix_sms_ledger_created_at", "sms_ledger", ["created_at"])

    if not _table_exists("sms_delivery_logs"):
        op.create_table(
            "sms_delivery_logs",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "wallet_id",
                sa.Integer(),
                sa.ForeignKey("sms_wallets.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("recipient_masked", sa.String(length=32), nullable=False),
            sa.Column("recipient_hash", sa.String(length=64), nullable=False),
            sa.Column("category", sa.String(length=24), nullable=False),
            sa.Column("purpose", sa.String(length=48), nullable=True),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("provider_message_id", sa.String(length=128), nullable=True),
            sa.Column("segment_count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("unit_cost_toman", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_cost_toman", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("error_detail", sa.String(length=255), nullable=True),
            sa.Column("ledger_reserve_id", sa.String(length=36), nullable=True),
            sa.Column("ledger_refund_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_sms_delivery_logs_wallet_id", "sms_delivery_logs", ["wallet_id"])
        op.create_index("ix_sms_delivery_logs_user_id", "sms_delivery_logs", ["user_id"])
        op.create_index(
            "ix_sms_delivery_logs_recipient_hash", "sms_delivery_logs", ["recipient_hash"]
        )
        op.create_index("ix_sms_delivery_logs_category", "sms_delivery_logs", ["category"])
        op.create_index("ix_sms_delivery_logs_provider", "sms_delivery_logs", ["provider"])
        op.create_index("ix_sms_delivery_logs_status", "sms_delivery_logs", ["status"])
        op.create_index("ix_sms_delivery_logs_created_at", "sms_delivery_logs", ["created_at"])

    if not _table_exists("sms_tariff_rules"):
        op.create_table(
            "sms_tariff_rules",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("category", sa.String(length=24), nullable=False),
            sa.Column(
                "cost_per_segment_toman", sa.Integer(), nullable=False, server_default="250"
            ),
            sa.Column("max_chars_fa_single", sa.Integer(), nullable=False, server_default="70"),
            sa.Column("max_chars_fa_multi", sa.Integer(), nullable=False, server_default="67"),
            sa.Column("max_chars_en_single", sa.Integer(), nullable=False, server_default="160"),
            sa.Column("max_chars_en_multi", sa.Integer(), nullable=False, server_default="153"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("note", sa.String(length=255), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("provider", "category", name="uq_sms_tariff_provider_category"),
        )
        op.create_index("ix_sms_tariff_rules_provider", "sms_tariff_rules", ["provider"])
        op.create_index("ix_sms_tariff_rules_category", "sms_tariff_rules", ["category"])

    _install_sms_ledger_triggers()


def downgrade() -> None:
    _drop_sms_ledger_triggers()
    if _table_exists("sms_tariff_rules"):
        op.drop_table("sms_tariff_rules")
    if _table_exists("sms_delivery_logs"):
        op.drop_table("sms_delivery_logs")
    if _table_exists("sms_ledger"):
        op.drop_table("sms_ledger")
    if _table_exists("sms_wallets"):
        op.drop_table("sms_wallets")

    if _table_exists("plans"):
        with op.batch_alter_table("plans") as batch:
            for col in (
                "features_json",
                "badge_fa",
                "is_legacy",
                "legacy_alias_of",
                "monthly_sms_quota",
                "monthly_ai_credits",
                "tier",
            ):
                if _column_exists("plans", col):
                    batch.drop_column(col)
