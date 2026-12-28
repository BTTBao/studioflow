"""MVP v0.3: Server-side customer search normalization columns, trigger, and pg_trgm indexes.

Revision ID: 20261228_0025
Revises: 20261228_0024
Create Date: 2026-12-28 13:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261228_0025"
down_revision: str | None = "20261228_0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VN_FROM = (
    "àáạảãâầấậẩẫăằắặẳẵ"
    "èéẹẻẽêềếệểễ"
    "ìíịỉĩ"
    "òóọỏõôồốộổỗơờớợởỡ"
    "ùúụủũưừứựửữ"
    "ỳýỵỷỹ"
    "đ"
    "ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴ"
    "ÈÉẸẺẼÊỀẾỆỂỄ"
    "ÌÍỊỈĨ"
    "ÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠ"
    "ÙÚỤỦŨƯỪỨỰỬỮ"
    "ỲÝỴỶỸ"
    "Đ"
)
_VN_TO = (
    "aaaaaaaaaaaaaaaaa"
    "eeeeeeeeeee"
    "iiiii"
    "ooooooooooooooooo"
    "uuuuuuuuuuu"
    "yyyyy"
    "d"
    "aaaaaaaaaaaaaaaaa"
    "eeeeeeeeeee"
    "iiiii"
    "ooooooooooooooooo"
    "uuuuuuuuuuu"
    "yyyyy"
    "d"
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.add_column(
        "customers",
        sa.Column(
            "search_text",
            sa.Text(),
            nullable=False,
            server_default=sa.text("''"),
        ),
    )
    op.add_column(
        "customers",
        sa.Column(
            "phone_normalized",
            sa.String(length=50),
            nullable=False,
            server_default=sa.text("''"),
        ),
    )

    # Deterministic Vietnamese diacritic-folding & phone digit normalization functions
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION sf_normalize_vn_text(raw_text TEXT)
        RETURNS TEXT
        LANGUAGE SQL
        IMMUTABLE
        AS $$
            SELECT trim(
                regexp_replace(
                    lower(translate(COALESCE(raw_text, ''), '{_VN_FROM}', '{_VN_TO}')),
                    '\\s+',
                    ' ',
                    'g'
                )
            );
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sf_normalize_phone(raw_phone TEXT)
        RETURNS TEXT
        LANGUAGE SQL
        IMMUTABLE
        AS $$
            SELECT regexp_replace(COALESCE(raw_phone, ''), '[^0-9]', '', 'g');
        $$;
        """
    )

    # Backfill existing customers
    op.execute(
        """
        UPDATE customers
        SET
            search_text = sf_normalize_vn_text(
                COALESCE(full_name, '') || ' ' || COALESCE(email, '')
            ),
            phone_normalized = sf_normalize_phone(phone);
        """
    )

    # Keep normalized columns synchronized on all INSERT / UPDATE paths (ORM or SQL)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sf_customers_sync_search_fields()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.search_text := sf_normalize_vn_text(
                COALESCE(NEW.full_name, '') || ' ' || COALESCE(NEW.email, '')
            );
            NEW.phone_normalized := sf_normalize_phone(NEW.phone);
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_customers_sync_search_fields
        BEFORE INSERT OR UPDATE OF full_name, email, phone
        ON customers
        FOR EACH ROW
        EXECUTE FUNCTION sf_customers_sync_search_fields();
        """
    )

    # GIN trigram indexes accelerate substring ILIKE/LIKE '%term%' across large tenants (1k-100k+)
    op.execute(
        """
        CREATE INDEX ix_customers_search_text_trgm
        ON customers USING gin (search_text gin_trgm_ops);
        """
    )
    op.execute(
        """
        CREATE INDEX ix_customers_phone_norm_trgm
        ON customers USING gin (phone_normalized gin_trgm_ops);
        """
    )
    # Deterministic tie-breaker index supporting stable pagination
    op.create_index(
        "ix_customers_tenant_name_id",
        "customers",
        ["tenant_id", "full_name", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_customers_tenant_name_id", table_name="customers")
    op.execute("DROP INDEX IF EXISTS ix_customers_phone_norm_trgm")
    op.execute("DROP INDEX IF EXISTS ix_customers_search_text_trgm")
    op.execute("DROP TRIGGER IF EXISTS trg_customers_sync_search_fields ON customers")
    op.execute("DROP FUNCTION IF EXISTS sf_customers_sync_search_fields()")
    op.execute("DROP FUNCTION IF EXISTS sf_normalize_phone(TEXT)")
    op.execute("DROP FUNCTION IF EXISTS sf_normalize_vn_text(TEXT)")
    op.drop_column("customers", "phone_normalized")
    op.drop_column("customers", "search_text")
