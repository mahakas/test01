"""Phase 7 (T7.1–T7.3): AI Credit ledger, wallets, model pricing catalog & conversion rules.

Revision ID: b0c1d2e3f4a5
Revises: a9b0c1d2e3f4
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "b0c1d2e3f4a5"
down_revision = "a9b0c1d2e3f4"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def _install_append_only_triggers() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_ai_credit_ledger_no_update
            BEFORE UPDATE ON ai_credit_ledger
            BEGIN
                SELECT RAISE(ABORT, 'ai_credit_ledger is append-only: updates forbidden');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_ai_credit_ledger_no_delete
            BEFORE DELETE ON ai_credit_ledger
            BEGIN
                SELECT RAISE(ABORT, 'ai_credit_ledger is append-only: deletes forbidden');
            END;
            """
        )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_ai_credit_ledger_immutable()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'ai_credit_ledger is append-only: % forbidden', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            "DROP TRIGGER IF EXISTS trg_ai_credit_ledger_no_mutation ON ai_credit_ledger;"
        )
        op.execute(
            """
            CREATE TRIGGER trg_ai_credit_ledger_no_mutation
            BEFORE UPDATE OR DELETE ON ai_credit_ledger
            FOR EACH ROW EXECUTE FUNCTION fn_ai_credit_ledger_immutable();
            """
        )


def _drop_append_only_triggers() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_ai_credit_ledger_no_update;")
        op.execute("DROP TRIGGER IF EXISTS trg_ai_credit_ledger_no_delete;")
    elif dialect == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS trg_ai_credit_ledger_no_mutation ON ai_credit_ledger;"
        )
        op.execute("DROP FUNCTION IF EXISTS fn_ai_credit_ledger_immutable();")


def upgrade() -> None:
    if not _table_exists("model_pricing_catalog"):
        op.create_table(
            "model_pricing_catalog",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("model_key", sa.String(length=128), nullable=False),
            sa.Column(
                "provider_type",
                sa.String(length=40),
                nullable=False,
                server_default="*",
            ),
            sa.Column("display_name", sa.String(length=160), nullable=False),
            sa.Column("input_usd_per_1m", sa.Float(), nullable=False, server_default="0"),
            sa.Column("output_usd_per_1m", sa.Float(), nullable=False, server_default="0"),
            sa.Column("audio_usd_per_min", sa.Float(), nullable=False, server_default="0"),
            sa.Column("image_usd_per_unit", sa.Float(), nullable=False, server_default="0"),
            sa.Column("usd_to_toman_rate", sa.Integer(), nullable=False, server_default="70000"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("notes", sa.String(length=255), nullable=True),
            sa.Column("updated_by", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_model_pricing_catalog_model_key",
            "model_pricing_catalog",
            ["model_key"],
            unique=True,
        )

    if not _table_exists("credit_conversion_rules"):
        op.create_table(
            "credit_conversion_rules",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("rule_code", sa.String(length=64), nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("credits_per_usd", sa.Float(), nullable=False, server_default="1000"),
            sa.Column("margin_multiplier", sa.Float(), nullable=False, server_default="1.25"),
            sa.Column("toman_per_credit", sa.Float(), nullable=False, server_default="90"),
            sa.Column(
                "legacy_tokens_per_credit",
                sa.Float(),
                nullable=False,
                server_default="10",
            ),
            sa.Column("min_charge_credits", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("updated_by", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_credit_conversion_rules_rule_code",
            "credit_conversion_rules",
            ["rule_code"],
            unique=True,
        )

    if not _table_exists("ai_credit_wallets"):
        op.create_table(
            "ai_credit_wallets",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("balance_credits", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("reserved_credits", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("lifetime_credited", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("lifetime_debited", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("legacy_migrated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_ai_credit_wallets_user_id",
            "ai_credit_wallets",
            ["user_id"],
            unique=True,
        )

    if not _table_exists("ai_credit_ledger"):
        op.create_table(
            "ai_credit_ledger",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "wallet_id",
                sa.Integer(),
                sa.ForeignKey("ai_credit_wallets.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("entry_type", sa.String(length=24), nullable=False),
            sa.Column("delta_credits", sa.BigInteger(), nullable=False),
            sa.Column("balance_after", sa.BigInteger(), nullable=False),
            sa.Column("idempotency_key", sa.String(length=160), nullable=False),
            sa.Column("reference_type", sa.String(length=40), nullable=True),
            sa.Column("reference_id", sa.String(length=128), nullable=True),
            sa.Column("feature_key", sa.String(length=64), nullable=True),
            sa.Column("model_name", sa.String(length=128), nullable=True),
            sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("audio_seconds", sa.Float(), nullable=False, server_default="0"),
            sa.Column("image_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("cost_toman", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("actor", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_ai_credit_ledger_user_id", "ai_credit_ledger", ["user_id"])
        op.create_index("ix_ai_credit_ledger_wallet_id", "ai_credit_ledger", ["wallet_id"])
        op.create_index("ix_ai_credit_ledger_entry_type", "ai_credit_ledger", ["entry_type"])
        op.create_index(
            "ix_ai_credit_ledger_idempotency_key",
            "ai_credit_ledger",
            ["idempotency_key"],
            unique=True,
        )
        op.create_index("ix_ai_credit_ledger_reference_id", "ai_credit_ledger", ["reference_id"])
        op.create_index("ix_ai_credit_ledger_feature_key", "ai_credit_ledger", ["feature_key"])
        op.create_index("ix_ai_credit_ledger_created_at", "ai_credit_ledger", ["created_at"])

    _install_append_only_triggers()


def downgrade() -> None:
    _drop_append_only_triggers()
    if _table_exists("ai_credit_ledger"):
        op.drop_table("ai_credit_ledger")
    if _table_exists("ai_credit_wallets"):
        op.drop_table("ai_credit_wallets")
    if _table_exists("credit_conversion_rules"):
        op.drop_table("credit_conversion_rules")
    if _table_exists("model_pricing_catalog"):
        op.drop_table("model_pricing_catalog")
