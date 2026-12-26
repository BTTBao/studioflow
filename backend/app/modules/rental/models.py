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


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)


class RentalAsset(Base):
    __tablename__ = "rental_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "asset_code", name="uq_rental_assets_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_rental_assets_tenant_id_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    asset_code: Mapped[str] = mapped_column(String(100), nullable=False)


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
