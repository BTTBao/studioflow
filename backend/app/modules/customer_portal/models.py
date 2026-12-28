from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class JourneyEventType(StrEnum):
    GRANT_ISSUED = "grant_issued"
    GRANT_REPLACED = "grant_replaced"
    GRANT_REVOKED = "grant_revoked"
    ALBUM_ACCESS_AUTHORIZED = "album_access_authorized"
    ALBUM_ACCESS_REVOKED = "album_access_revoked"
    SESSION_EXCHANGED = "session_exchanged"
    JOURNEY_VIEWED = "journey_viewed"
    ALBUM_BRIDGE_ISSUED = "album_bridge_issued"
    ACCESS_DENIED = "access_denied"


class JourneyActorType(StrEnum):
    STAFF = "staff"
    CUSTOMER = "customer"


class CustomerJourneyAccessGrant(Base):
    """Hashed, expiring, revocable booking-scoped customer journey access grant."""

    __tablename__ = "customer_journey_access_grants"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cust_journey_grants_tenant_id"),
        UniqueConstraint("token_hash", name="uq_cust_journey_grants_token_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_cust_journey_grants_tenant_booking",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "authorized_album_grant_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_cust_journey_grants_tenant_album_grant",
            ondelete="SET NULL",
        ),
        Index(
            "ix_cust_journey_grants_tenant_booking",
            "tenant_id",
            "service_booking_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    replaced_by_grant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customer_journey_access_grants.id", ondelete="SET NULL"),
        nullable=True,
    )
    authorized_album_grant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class CustomerJourneyAccessEvent(Base):
    """Append-only audit trail for journey grant lifecycle and customer access (zero PII)."""

    __tablename__ = "customer_journey_access_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_cust_journey_events_tenant_booking",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["customer_journey_access_grants.tenant_id", "customer_journey_access_grants.id"],
            name="fk_cust_journey_events_tenant_grant",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "event_type IN ('grant_issued', 'grant_replaced', 'grant_revoked', "
            "'album_access_authorized', 'album_access_revoked', "
            "'session_exchanged', 'journey_viewed', 'album_bridge_issued', 'access_denied')",
            name="ck_cust_journey_events_type",
        ),
        CheckConstraint(
            "actor_type IN ('staff', 'customer')",
            name="ck_cust_journey_events_actor",
        ),
        Index(
            "ix_cust_journey_events_tenant_booking",
            "tenant_id",
            "service_booking_id",
            "occurred_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    grant_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    client_ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
