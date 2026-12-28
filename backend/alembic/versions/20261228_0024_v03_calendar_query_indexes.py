"""MVP v0.3: Calendar date-range query indexes for half-open session overlap lookups.

Revision ID: 20261228_0024
Revises: 20261227_0023
Create Date: 2026-12-28 13:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261228_0024"
down_revision: str | None = "20261227_0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Supports half-open interval overlap predicates (starts_at < :ends_at AND ends_at > :starts_at)
    # when the lower bound (ends_at > :starts_at) is more selective than starts_at < :ends_at.
    op.create_index(
        "ix_studio_bookings_tenant_ends_starts",
        "studio_bookings",
        ["tenant_id", "ends_at", "starts_at"],
    )
    # Partial covering index for joining current service-booking sessions by tenant & studio_booking_id.
    op.create_index(
        "ix_studio_svc_sessions_tenant_current_booking",
        "studio_service_booking_sessions",
        ["tenant_id", "studio_booking_id", "service_booking_id"],
        postgresql_where=sa.text("is_current = true"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_studio_svc_sessions_tenant_current_booking",
        table_name="studio_service_booking_sessions",
    )
    op.drop_index(
        "ix_studio_bookings_tenant_ends_starts",
        table_name="studio_bookings",
    )
