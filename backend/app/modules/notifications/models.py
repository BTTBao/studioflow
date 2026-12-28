from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationEventType(StrEnum):
    STUDIO_BOOKING_CONFIRMED = "studio_booking_confirmed"
    STUDIO_BOOKING_RESCHEDULED = "studio_booking_rescheduled"
    STUDIO_BOOKING_CANCELLED = "studio_booking_cancelled"
    PHOTO_PRODUCTION_READY_FOR_DELIVERY = "photo_production_ready_for_delivery"
    PHOTO_ALBUM_ACCESS_LINK_ISSUED = "photo_album_access_link_issued"
    PHOTO_ALBUM_ACCESS_EXPIRING = "photo_album_access_expiring"
    PHOTO_DELIVERY_COMPLETED = "photo_delivery_completed"
    RENTAL_RETURN_OVERDUE = "rental_return_overdue"
    PUBLIC_BOOKING_INQUIRY_RECEIVED = "public_booking_inquiry_received"
    PUBLIC_RENTAL_INQUIRY_RECEIVED = "public_rental_inquiry_received"


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    MOCK_EMAIL = "mock_email"
    SMTP_EMAIL = "smtp_email"


class OutboxEventStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED_RETRYABLE = "failed_retryable"
    DEAD_LETTER = "dead_letter"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class NotificationTemplate(Base):
    __tablename__ = "notification_templates"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "event_type",
            "channel",
            name="uq_notif_templates_tenant_evt_channel",
        ),
        CheckConstraint(
            "channel IN ('in_app', 'mock_email', 'smtp_email')",
            name="ck_notif_templates_channel",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_template: Mapped[str] = mapped_column(String(200), nullable=False)
    body_template: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TenantNotificationPreference(Base):
    __tablename__ = "tenant_notification_preferences"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "event_type",
            name="uq_tenant_notif_prefs_tenant_evt",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    in_app_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    email_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class NotificationOutboxEvent(Base):
    """Transactional outbox record coupled to source domain mutations."""

    __tablename__ = "notification_outbox_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_notif_outbox_tenant_id"),
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_notif_outbox_tenant_dedupe"),
        CheckConstraint(
            "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
            "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
            "'photo_album_access_link_issued', 'photo_album_access_expiring', "
            "'photo_delivery_completed', 'rental_return_overdue', "
            "'public_booking_inquiry_received', 'public_rental_inquiry_received')",
            name="ck_notif_outbox_event_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'processed', 'failed_retryable', 'dead_letter')",
            name="ck_notif_outbox_status",
        ),
        CheckConstraint(
            "attempt_count >= 0 AND max_attempts >= 1",
            name="ck_notif_outbox_attempts",
        ),
        Index(
            "ix_notif_outbox_tenant_status_next",
            "tenant_id",
            "status",
            "next_attempt_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    recipient_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    recipient_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=OutboxEventStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default=text("5")
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class NotificationDelivery(Base):
    """Per-channel delivery record & in-app notification center item."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_notif_deliveries_tenant_idem",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "outbox_event_id"],
            ["notification_outbox_events.tenant_id", "notification_outbox_events.id"],
            name="fk_notif_deliveries_tenant_outbox",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "channel IN ('in_app', 'mock_email', 'smtp_email')",
            name="ck_notif_deliveries_channel",
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'dead_letter')",
            name="ck_notif_deliveries_status",
        ),
        Index(
            "ix_notif_deliveries_tenant_channel_read",
            "tenant_id",
            "channel",
            "is_read",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    outbox_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    recipient_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=DeliveryStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(180), nullable=False)
    attempt_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    sanitized_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
