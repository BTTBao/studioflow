from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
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


class ReservationStatus(StrEnum):
    ACTIVE = "active"
    RELEASED = "released"


class AssetConditionGrade(StrEnum):
    NEW = "new"
    EXCELLENT = "excellent"
    GOOD = "good"
    FAIR = "fair"
    DAMAGED = "damaged"


class AssetLifecycleStatus(StrEnum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    CHECKED_OUT = "checked_out"
    CLEANING = "cleaning"
    MAINTENANCE = "maintenance"
    DAMAGED = "damaged"
    LOST = "lost"
    RETIRED = "retired"


class AssetCustodyStatus(StrEnum):
    IN_STUDIO = "in_studio"
    WITH_CUSTOMER = "with_customer"
    IN_LAUNDRY = "in_laundry"
    IN_REPAIR = "in_repair"
    LOST = "lost"


class RentalOrderStatus(StrEnum):
    """Order lifecycle states (intentionally omits pending_hold; no partial handover)."""

    DRAFT = "draft"
    CONFIRMED = "confirmed"
    CHECKED_OUT = "checked_out"
    PARTIALLY_RETURNED = "partially_returned"
    RETURNED = "returned"
    CANCELLED = "cancelled"


class RentalOrderItemStatus(StrEnum):
    DRAFT = "draft"
    RESERVED = "reserved"
    CHECKED_OUT = "checked_out"
    RETURNED = "returned"
    CANCELLED = "cancelled"


class CustodyEventType(StrEnum):
    HANDOVER = "handover"
    RETURN_ON_TIME = "return_on_time"
    RETURN_EARLY = "return_early"
    RETURN_LATE = "return_late"
    SEND_TO_CLEANING = "send_to_cleaning"
    CLEANING_COMPLETED = "cleaning_completed"
    SEND_TO_MAINTENANCE = "send_to_maintenance"
    MARK_AVAILABLE = "mark_available"
    MARK_DAMAGED = "mark_damaged"
    MARK_LOST = "mark_lost"


class OperationalBlockType(StrEnum):
    CLEANING = "cleaning"
    MAINTENANCE = "maintenance"


class OperationalBlockStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class IncidentType(StrEnum):
    LATE_RETURN = "late_return"
    DAMAGE = "damage"
    LOST_ASSET = "lost_asset"
    MAINTENANCE_CONFLICT = "maintenance_conflict"


class IncidentStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class IncidentSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)


class RentalAsset(Base):
    """Individual physical asset with stable UUID identity (distinct from catalog product)."""

    __tablename__ = "rental_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "asset_code", name="uq_rental_assets_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_rental_assets_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_rental_assets_tenant_variant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "condition_grade IN ('new', 'excellent', 'good', 'fair', 'damaged')",
            name="condition_grade",
        ),
        CheckConstraint(
            "lifecycle_status IN ('available', 'reserved', 'checked_out', 'cleaning', "
            "'maintenance', 'damaged', 'lost', 'retired')",
            name="lifecycle_status",
        ),
        CheckConstraint(
            "custody_status IN ('in_studio', 'with_customer', 'in_laundry', 'in_repair', 'lost')",
            name="custody_status",
        ),
        Index("ix_rental_assets_tenant_lifecycle", "tenant_id", "lifecycle_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    asset_code: Mapped[str] = mapped_column(String(100), nullable=False)
    size_label: Mapped[str | None] = mapped_column(String(50), nullable=True)
    condition_grade: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AssetConditionGrade.GOOD.value,
        server_default=text("'good'"),
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AssetLifecycleStatus.AVAILABLE.value,
        server_default=text("'available'"),
    )
    custody_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AssetCustodyStatus.IN_STUDIO.value,
        server_default=text("'in_studio'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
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


class AssetReservation(Base):
    __tablename__ = "asset_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_asset_reservations_tenant_id_id"),
        CheckConstraint("ends_at > starts_at", name="valid_range"),
        CheckConstraint(
            "status IN ('active', 'released')",
            name="status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_reservations_tenant_asset",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_item_id"],
            ["rental_order_items.tenant_id", "rental_order_items.id"],
            name="fk_asset_reservations_tenant_order_item",
            ondelete="SET NULL",
        ),
        Index(
            "ix_asset_reservations_availability",
            "tenant_id",
            "asset_id",
            "starts_at",
            "ends_at",
        ),
        ExcludeConstraint(
            (column("tenant_id"), "="),
            (column("asset_id"), "="),
            (func.tstzrange(column("starts_at"), column("ends_at"), "[)"), "&&"),
            name="excl_asset_reservations_no_overlap",
            using="gist",
            where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_item_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ReservationStatus.ACTIVE.value,
        server_default=text("'active'"),
    )


class RentalOrder(Base):
    __tablename__ = "rental_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_orders_tenant_id_id"),
        UniqueConstraint("tenant_id", "order_code", name="uq_rental_orders_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_rental_orders_tenant_customer",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ends_at > starts_at", name="valid_range"),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'checked_out', "
            "'partially_returned', 'returned', 'cancelled')",
            name="status",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
        Index("ix_rental_orders_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_code: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=RentalOrderStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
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


class RentalOrderItem(Base):
    __tablename__ = "rental_order_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_order_items_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_order_items_tenant_order",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_rental_order_items_tenant_asset",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ends_at > starts_at", name="valid_range"),
        CheckConstraint(
            "status IN ('draft', 'reserved', 'checked_out', 'returned', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "unit_price_snapshot_amount IS NULL OR unit_price_snapshot_amount >= 0",
            name="non_negative_price_snapshot",
        ),
        Index(
            "uq_rental_order_items_active_asset_per_order",
            "tenant_id",
            "order_id",
            "asset_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        Index("ix_rental_order_items_tenant_order", "tenant_id", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RentalOrderItemStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    unit_price_snapshot_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
    )
    price_snapshot_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="VND",
        server_default=text("'VND'"),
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


class AssetCustodyEvent(Base):
    """Immutable audit trail of physical asset custody transitions."""

    __tablename__ = "asset_custody_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_custody_events_tenant_asset",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_asset_custody_events_tenant_order",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_asset_custody_events_tenant_reservation",
            ondelete="SET NULL",
        ),
        Index("ix_asset_custody_events_tenant_asset", "tenant_id", "asset_id", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reservation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_custody_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_custody_status: Mapped[str] = mapped_column(String(20), nullable=False)
    from_lifecycle_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_lifecycle_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AssetOperationalBlock(Base):
    """Canonical owner of cleaning buffers and maintenance unavailability blocks.

    Maintenance blocks are NEVER rejected by future rental reservations; overlapping
    commitments are surfaced explicitly via incidents and conflict queries.
    """

    __tablename__ = "asset_operational_blocks"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="valid_range"),
        CheckConstraint("block_type IN ('cleaning', 'maintenance')", name="block_type"),
        CheckConstraint("status IN ('active', 'completed', 'cancelled')", name="status"),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_blocks_tenant_asset",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_asset_blocks_tenant_source_reservation",
            ondelete="SET NULL",
        ),
        Index(
            "uq_asset_blocks_active_cleaning_source",
            "tenant_id",
            "source_reservation_id",
            unique=True,
            postgresql_where=text(
                "block_type = 'cleaning' AND status = 'active' "
                "AND source_reservation_id IS NOT NULL"
            ),
        ),
        Index("ix_asset_blocks_tenant_asset", "tenant_id", "asset_id", "starts_at", "ends_at"),
        ExcludeConstraint(
            (column("tenant_id"), "="),
            (column("asset_id"), "="),
            (func.tstzrange(column("starts_at"), column("ends_at"), "[)"), "&&"),
            name="excl_asset_blocks_no_overlapping_cleaning",
            using="gist",
            where=text("block_type = 'cleaning' AND status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_reservation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    block_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OperationalBlockStatus.ACTIVE.value,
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


class RentalIncident(Base):
    """Operational incident record (late return, damage, lost asset, maintenance conflict)."""

    __tablename__ = "rental_incidents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_incidents_tenant_id_id"),
        CheckConstraint(
            "incident_type IN ('late_return', 'damage', 'lost_asset', 'maintenance_conflict')",
            name="incident_type",
        ),
        CheckConstraint("status IN ('open', 'resolved')", name="status"),
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="severity"),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_rental_incidents_tenant_asset",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_incidents_tenant_order",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_rental_incidents_tenant_reservation",
            ondelete="SET NULL",
        ),
        Index("ix_rental_incidents_tenant_asset_status", "tenant_id", "asset_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reservation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    incident_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=IncidentStatus.OPEN.value,
        server_default=text("'open'"),
    )
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=IncidentSeverity.MEDIUM.value,
        server_default=text("'medium'"),
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reported_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    resolved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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


class RentalIncidentAffectedReservation(Base):
    """Links an operational incident to every impacted future rental reservation."""

    __tablename__ = "rental_incident_affected_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["rental_incidents.tenant_id", "rental_incidents.id"],
            name="fk_incident_affected_res_incident",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_incident_affected_res_reservation",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    incident_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    reservation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
