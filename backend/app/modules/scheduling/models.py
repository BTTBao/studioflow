from datetime import datetime
from enum import StrEnum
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
    column,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StudioResourceType(StrEnum):
    STUDIO_ROOM = "studio_room"
    PHOTOGRAPHER = "photographer"
    MAKEUP_ARTIST = "makeup_artist"
    EQUIPMENT = "equipment"
    OTHER = "other"


class StudioBookingStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class StudioAssignmentStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    RELEASED = "released"
    COMPLETED = "completed"


class StudioUnavailabilityReason(StrEnum):
    LEAVE = "leave"
    MAINTENANCE = "maintenance"
    STUDIO_CLOSURE = "studio_closure"
    OTHER = "other"


class StudioUnavailabilityStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class StudioLocation(Base):
    __tablename__ = "studio_locations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_locations_tenant_id_id"),
        UniqueConstraint("tenant_id", "name", name="uq_studio_locations_tenant_name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str | None] = mapped_column(String(400), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Ho_Chi_Minh",
        server_default=text("'Asia/Ho_Chi_Minh'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StudioRoom(Base):
    __tablename__ = "studio_rooms"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_rooms_tenant_id_id"),
        UniqueConstraint("tenant_id", "room_code", name="uq_studio_rooms_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_rooms_tenant_location",
            ondelete="RESTRICT",
        ),
        CheckConstraint("capacity >= 1", name="ck_studio_rooms_capacity"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    location_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    room_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    capacity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=4,
        server_default=text("4"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StudioResource(Base):
    """Generic schedulable resource (room, photographer, makeup artist, equipment)."""

    __tablename__ = "studio_resources"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_resources_tenant_id_id"),
        UniqueConstraint("tenant_id", "code", name="uq_studio_resources_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_resources_tenant_location",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "room_id"],
            ["studio_rooms.tenant_id", "studio_rooms.id"],
            name="fk_studio_resources_tenant_room",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "resource_type IN ('studio_room', 'photographer', 'makeup_artist', "
            "'equipment', 'other')",
            name="ck_studio_resources_type",
        ),
        Index("ix_studio_resources_tenant_type", "tenant_id", "resource_type", "is_active"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    location_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    room_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    staff_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StudioBooking(Base):
    """Tenant-scoped studio session booking (draft -> confirmed -> completed / cancelled)."""

    __tablename__ = "studio_bookings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_bookings_tenant_id_id"),
        UniqueConstraint("tenant_id", "booking_code", name="uq_studio_bookings_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_studio_bookings_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_bookings_tenant_location",
            ondelete="SET NULL",
        ),
        CheckConstraint("ends_at > starts_at", name="ck_studio_bookings_valid_range"),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'completed', 'cancelled')",
            name="ck_studio_bookings_status",
        ),
        CheckConstraint("version >= 1", name="ck_studio_bookings_positive_version"),
        Index(
            "ix_studio_bookings_tenant_window",
            "tenant_id",
            "starts_at",
            "ends_at",
            "status",
        ),
        Index(
            "ix_studio_bookings_tenant_ends_starts",
            "tenant_id",
            "ends_at",
            "starts_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    location_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    booking_code: Mapped[str] = mapped_column(String(80), nullable=False)
    session_type: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=StudioBookingStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    studio_timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Ho_Chi_Minh",
        server_default=text("'Asia/Ho_Chi_Minh'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    updated_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    confirmed_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StudioBookingResourceAssignment(Base):
    """Canonical resource reservation table enforcing non-overlapping active intervals via GiST."""

    __tablename__ = "studio_booking_resource_assignments"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "booking_id",
            "resource_id",
            name="uq_studio_assign_booking_resource",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["studio_bookings.tenant_id", "studio_bookings.id"],
            name="fk_studio_assign_tenant_booking",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["studio_resources.tenant_id", "studio_resources.id"],
            name="fk_studio_assign_tenant_resource",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ends_at > starts_at", name="ck_studio_assign_valid_range"),
        CheckConstraint(
            "status IN ('draft', 'active', 'released', 'completed')",
            name="ck_studio_assign_status",
        ),
        Index(
            "ix_studio_assign_availability",
            "tenant_id",
            "resource_id",
            "starts_at",
            "ends_at",
        ),
        ExcludeConstraint(
            (column("tenant_id"), "="),
            (column("resource_id"), "="),
            (func.tstzrange(column("starts_at"), column("ends_at"), "[)"), "&&"),
            name="excl_studio_assignments_no_overlap",
            using="gist",
            where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=StudioAssignmentStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StudioResourceUnavailability(Base):
    """Leave, maintenance, or studio closure block; surfaces affected bookings without deleting."""

    __tablename__ = "studio_resource_unavailability"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["studio_resources.tenant_id", "studio_resources.id"],
            name="fk_studio_unavail_tenant_resource",
            ondelete="CASCADE",
        ),
        CheckConstraint("ends_at > starts_at", name="ck_studio_unavail_valid_range"),
        CheckConstraint(
            "reason_type IN ('leave', 'maintenance', 'studio_closure', 'other')",
            name="ck_studio_unavail_reason_type",
        ),
        CheckConstraint(
            "status IN ('active', 'cancelled')",
            name="ck_studio_unavail_status",
        ),
        Index(
            "ix_studio_unavail_tenant_resource_window",
            "tenant_id",
            "resource_id",
            "starts_at",
            "ends_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reason_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=StudioUnavailabilityStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
