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
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ReservationStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
