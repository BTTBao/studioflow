"""Phase 4-A refresh session metadata columns for hardened cookie session management.

Revision ID: 20261227_0009
Revises: 20261227_0008
Create Date: 2026-12-27 03:20:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0009"
down_revision: str | Sequence[str] | None = "20261227_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refresh_sessions",
        sa.Column("user_agent", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "refresh_sessions",
        sa.Column("ip_address", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "refresh_sessions",
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("refresh_sessions", "last_used_at")
    op.drop_column("refresh_sessions", "ip_address")
    op.drop_column("refresh_sessions", "user_agent")
