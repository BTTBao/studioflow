from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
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


class RentalPolicyVersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    RETIRED = "retired"


class RentalPricingMode(StrEnum):
    PER_DAY = "per_day"
    PER_SESSION = "per_session"
    PER_HOUR = "per_hour"


class DurationRoundingRule(StrEnum):
    CEILING_24H_BLOCK = "ceiling_24h_block"
    CALENDAR_DATE_SPAN = "calendar_date_span"
    SESSION_BLOCK = "session_block"
    CEILING_HOUR = "ceiling_hour"


class ReservationDepositMode(StrEnum):
    NONE = "none"
    FIXED = "fixed"
    PERCENTAGE = "percentage"


class SecurityDepositMode(StrEnum):
    NONE = "none"
    FIXED = "fixed"
    PERCENTAGE_ASSET_VALUE = "percentage_asset_value"


class RentalPrepaymentMode(StrEnum):
    NONE = "none"
    FULL_AT_HANDOVER = "full_at_handover"
    PERCENTAGE = "percentage"


class CancellationHandlingMode(StrEnum):
    MANUAL_REVIEW = "manual_review"


class LateReturnHandlingMode(StrEnum):
    MANUAL_DECISION = "manual_decision"


class DamageHandlingMode(StrEnum):
    MANUAL_INSPECTION_CHARGE = "manual_inspection_charge"


class QuoteStatus(StrEnum):
    ACTIVE = "active"
    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"


class QuoteAcceptanceMethod(StrEnum):
    IN_STUDIO_SIGNATURE = "in_studio_signature"
    ZALO_CONFIRMED = "zalo_confirmed"
    SMS_OTP_RECORD = "sms_otp_record"
    EMAIL_CONFIRMATION = "email_confirmation"
    STAFF_WITNESSED_VERBAL = "staff_witnessed_verbal"


class FinancialSettlementStatus(StrEnum):
    """Operational return is tracked separately from financial settlement."""

    PENDING_SETTLEMENT = "pending_settlement"
    SETTLED = "settled"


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
        ForeignKeyConstraint(
            ["tenant_id", "policy_version_id"],
            ["rental_policy_versions.tenant_id", "rental_policy_versions.id"],
            name="fk_rental_orders_tenant_policy_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "confirmed_quote_id"],
            ["rental_order_quotes.tenant_id", "rental_order_quotes.id"],
            name="fk_rental_orders_tenant_confirmed_quote",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ends_at > starts_at", name="valid_range"),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'checked_out', "
            "'partially_returned', 'returned', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "financial_settlement_status IN ('pending_settlement', 'settled')",
            name="financial_settlement_status",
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
    policy_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    policy_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    confirmed_quote_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    financial_settlement_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=FinancialSettlementStatus.PENDING_SETTLEMENT.value,
        server_default=text("'pending_settlement'"),
    )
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


class RentalPolicy(Base):
    """Tenant-scoped rental policy container owning immutable published versions."""

    __tablename__ = "rental_policies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_policies_tenant_id_id"),
        UniqueConstraint("tenant_id", "code", name="uq_rental_policies_tenant_code"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="default",
        server_default=text("'default'"),
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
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


class RentalPolicyVersion(Base):
    """Versioned tenant rental policy; published versions are strictly immutable."""

    __tablename__ = "rental_policy_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_policy_versions_tenant_id_id"),
        UniqueConstraint(
            "tenant_id",
            "policy_id",
            "version_number",
            name="uq_rental_policy_versions_number",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["rental_policies.tenant_id", "rental_policies.id"],
            name="fk_rental_policy_versions_tenant_policy",
            ondelete="CASCADE",
        ),
        CheckConstraint("version_number >= 1", name="positive_version_number"),
        CheckConstraint("status IN ('draft', 'published', 'retired')", name="status"),
        CheckConstraint(
            "pricing_mode IN ('per_day', 'per_session', 'per_hour')",
            name="pricing_mode",
        ),
        CheckConstraint(
            "duration_rounding_rule IN ('ceiling_24h_block', 'calendar_date_span', "
            "'session_block', 'ceiling_hour')",
            name="duration_rounding_rule",
        ),
        CheckConstraint(
            "session_duration_hours >= 1 AND session_duration_hours <= 24",
            name="session_duration_hours",
        ),
        CheckConstraint(
            "reservation_deposit_mode IN ('none', 'fixed', 'percentage')",
            name="reservation_deposit_mode",
        ),
        CheckConstraint(
            "reservation_deposit_fixed_vnd IS NULL OR reservation_deposit_fixed_vnd >= 0",
            name="reservation_deposit_fixed_non_neg",
        ),
        CheckConstraint(
            "reservation_deposit_percent IS NULL OR "
            "(reservation_deposit_percent >= 0 AND reservation_deposit_percent <= 100)",
            name="reservation_deposit_percent_range",
        ),
        CheckConstraint(
            "security_deposit_mode IN ('none', 'fixed', 'percentage_asset_value')",
            name="security_deposit_mode",
        ),
        CheckConstraint(
            "security_deposit_fixed_vnd IS NULL OR security_deposit_fixed_vnd >= 0",
            name="security_deposit_fixed_non_neg",
        ),
        CheckConstraint(
            "security_deposit_percent IS NULL OR "
            "(security_deposit_percent >= 0 AND security_deposit_percent <= 100)",
            name="security_deposit_percent_range",
        ),
        CheckConstraint(
            "rental_prepayment_mode IN ('none', 'full_at_handover', 'percentage')",
            name="rental_prepayment_mode",
        ),
        CheckConstraint(
            "rental_prepayment_percent IS NULL OR "
            "(rental_prepayment_percent >= 0 AND rental_prepayment_percent <= 100)",
            name="rental_prepayment_percent_range",
        ),
        CheckConstraint(
            "cancellation_handling_mode IN ('manual_review')",
            name="cancellation_handling_mode",
        ),
        CheckConstraint(
            "late_return_handling_mode IN ('manual_decision')",
            name="late_return_handling_mode",
        ),
        CheckConstraint(
            "late_return_grace_minutes >= 0 AND late_return_grace_minutes <= 1440",
            name="late_return_grace_minutes",
        ),
        CheckConstraint(
            "damage_handling_mode IN ('manual_inspection_charge')",
            name="damage_handling_mode",
        ),
        Index(
            "uq_rental_policy_versions_one_published_per_tenant",
            "tenant_id",
            unique=True,
            postgresql_where=text("status = 'published'"),
        ),
        Index("ix_rental_policy_versions_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    policy_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RentalPolicyVersionStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)

    # A. Rental pricing & explicit duration rounding
    pricing_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_rounding_rule: Mapped[str] = mapped_column(String(30), nullable=False)
    session_duration_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, server_default=text("4")
    )
    studio_timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Ho_Chi_Minh",
        server_default=text("'Asia/Ho_Chi_Minh'"),
    )

    # B. Reservation deposit (đặt cọc giữ lịch)
    reservation_deposit_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    reservation_deposit_fixed_vnd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reservation_deposit_percent: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )

    # C. Refundable security deposit (ký cược / thế chân) — separate from rental revenue
    security_deposit_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    security_deposit_fixed_vnd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    security_deposit_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    # D. Rental prepayment (tiền thuê trả trước) — separate from reservation & security deposits
    rental_prepayment_mode: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=RentalPrepaymentMode.FULL_AT_HANDOVER.value,
        server_default=text("'full_at_handover'"),
    )
    rental_prepayment_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    # E. Cancellation / Late return / Damage (MVP manual-only guardrails)
    cancellation_handling_mode: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=CancellationHandlingMode.MANUAL_REVIEW.value,
        server_default=text("'manual_review'"),
    )
    cancellation_policy_summary: Mapped[str] = mapped_column(Text, nullable=False)
    late_return_handling_mode: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=LateReturnHandlingMode.MANUAL_DECISION.value,
        server_default=text("'manual_decision'"),
    )
    late_return_grace_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default=text("30")
    )
    late_return_policy_summary: Mapped[str] = mapped_column(Text, nullable=False)
    damage_handling_mode: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=DamageHandlingMode.MANUAL_INSPECTION_CHARGE.value,
        server_default=text("'manual_inspection_charge'"),
    )
    damage_policy_summary: Mapped[str] = mapped_column(Text, nullable=False)

    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    published_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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


class RentalOrderQuote(Base):
    """Immutable quote snapshot bound to a draft order version and published policy version.

    A quote is NEVER a reservation and NEVER proof of payment.
    """

    __tablename__ = "rental_order_quotes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rental_order_quotes_tenant_id_id"),
        UniqueConstraint(
            "tenant_id",
            "order_id",
            "quote_version",
            name="uq_rental_order_quotes_order_version",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_order_quotes_tenant_order",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "policy_version_id"],
            ["rental_policy_versions.tenant_id", "rental_policy_versions.id"],
            name="fk_rental_order_quotes_tenant_policy_version",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quote_version >= 1", name="positive_quote_version"),
        CheckConstraint("order_version_snapshot >= 1", name="positive_order_version_snapshot"),
        CheckConstraint(
            "status IN ('active', 'accepted', 'superseded', 'expired')",
            name="status",
        ),
        CheckConstraint("billable_units >= 1", name="positive_billable_units"),
        CheckConstraint("rental_charge_vnd >= 0", name="non_neg_rental_charge"),
        CheckConstraint("reservation_deposit_vnd >= 0", name="non_neg_res_deposit"),
        CheckConstraint("rental_prepayment_vnd >= 0", name="non_neg_prepayment"),
        CheckConstraint("remaining_rental_balance_vnd >= 0", name="non_neg_rem_balance"),
        CheckConstraint("refundable_security_deposit_vnd >= 0", name="non_neg_sec_deposit"),
        CheckConstraint("total_due_before_handover_vnd >= 0", name="non_neg_total_due"),
        Index("ix_rental_order_quotes_tenant_order", "tenant_id", "order_id", "quote_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    policy_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    quote_version: Mapped[int] = mapped_column(Integer, nullable=False)
    order_version_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    quote_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=QuoteStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    billable_units: Mapped[int] = mapped_column(Integer, nullable=False)
    rental_charge_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reservation_deposit_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rental_prepayment_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remaining_rental_balance_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refundable_security_deposit_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_due_before_handover_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quote_snapshot_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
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


class RentalQuoteAcceptance(Base):
    """Immutable customer terms acceptance evidence (NEVER proof of payment)."""

    __tablename__ = "rental_quote_acceptances"
    __table_args__ = (
        UniqueConstraint("tenant_id", "quote_id", name="uq_rental_quote_acceptances_quote"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_quote_acceptances_tenant_order",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["rental_order_quotes.tenant_id", "rental_order_quotes.id"],
            name="fk_quote_acceptances_tenant_quote",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "accepted_policy_version_id"],
            ["rental_policy_versions.tenant_id", "rental_policy_versions.id"],
            name="fk_quote_acceptances_tenant_policy_version",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "acceptance_method IN ('in_studio_signature', 'zalo_confirmed', "
            "'sms_otp_record', 'email_confirmation', 'staff_witnessed_verbal')",
            name="acceptance_method",
        ),
        CheckConstraint("payment_received_claimed = false", name="no_payment_claimed"),
        Index("ix_rental_quote_acceptances_tenant_order", "tenant_id", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    quote_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    accepted_policy_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    accepted_by_customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    acceptance_method: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    payment_received_claimed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )


class RentalCommandIdempotency(Base):
    """Stores idempotent command results scoped per tenant and command name."""

    __tablename__ = "rental_command_idempotency"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "command_name",
            "idempotency_key",
            name="uq_rental_command_idempotency_key",
        ),
        Index("ix_rental_command_idempotency_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    command_name: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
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
