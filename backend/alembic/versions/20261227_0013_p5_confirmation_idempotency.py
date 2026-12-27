"""Phase 5-B command idempotency store, confirmed_quote_id, and financial_settlement_status.

Revision ID: 20261227_0013
Revises: 20261227_0012
Create Date: 2026-12-27 04:35:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0013"
down_revision: str | Sequence[str] | None = "20261227_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rental_command_idempotency",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("command_name", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_status_code", sa.Integer(), nullable=False),
        sa.Column(
            "response_body_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_rental_cmd_idempotency_tenant_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_rental_cmd_idempotency_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_command_idempotency"),
        sa.UniqueConstraint(
            "tenant_id",
            "command_name",
            "idempotency_key",
            name="uq_rental_command_idempotency_key",
        ),
    )
    op.create_index(
        "ix_rental_command_idempotency_tenant_created",
        "rental_command_idempotency",
        ["tenant_id", "created_at"],
    )

    op.add_column(
        "rental_orders",
        sa.Column("confirmed_quote_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "rental_orders",
        sa.Column(
            "financial_settlement_status",
            sa.String(length=30),
            nullable=False,
            server_default=sa.text("'pending_settlement'"),
        ),
    )
    op.create_foreign_key(
        "fk_rental_orders_tenant_confirmed_quote",
        "rental_orders",
        "rental_order_quotes",
        ["tenant_id", "confirmed_quote_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_rental_orders_financial_settlement_status",
        "rental_orders",
        "financial_settlement_status IN ('pending_settlement', 'settled')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_rental_orders_financial_settlement_status",
        "rental_orders",
        type_="check",
    )
    op.drop_constraint(
        "fk_rental_orders_tenant_confirmed_quote",
        "rental_orders",
        type_="foreignkey",
    )
    op.drop_column("rental_orders", "financial_settlement_status")
    op.drop_column("rental_orders", "confirmed_quote_id")

    op.drop_index(
        "ix_rental_command_idempotency_tenant_created",
        table_name="rental_command_idempotency",
    )
    op.drop_table("rental_command_idempotency")
