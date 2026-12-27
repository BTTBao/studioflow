from __future__ import annotations

from datetime import datetime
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
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ServicePackageStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class ServicePackageCategory(StrEnum):
    WEDDING_STUDIO = "wedding_studio"
    BRIDAL_PORTRAIT = "bridal_portrait"
    PRE_WEDDING = "pre_wedding"
    FAMILY = "family"
    EDITORIAL = "editorial"
    LOOKBOOK = "lookbook"
    COMMERCIAL = "commercial"
    OTHER = "other"


class ServicePackageVersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class ServicePackageItemType(StrEnum):
    RESOURCE_REQUIREMENT = "resource_requirement"
    DELIVERABLE = "deliverable"
    MAKEUP_SERVICE = "makeup_service"
    COSTUME_COMPONENT = "costume_component"
    ADDON = "addon"


class StudioServicePackage(Base):
    """Tenant-scoped template catalog entry for studio photography & styling services.

    Packages are reusable templates, NOT reservations or billing obligations.
    """

    __tablename__ = "studio_service_packages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_service_packages_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_studio_service_packages_tenant_code"),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_studio_service_packages_status",
        ),
        CheckConstraint(
            "category IN ('wedding_studio', 'bridal_portrait', 'pre_wedding', 'family', "
            "'editorial', 'lookbook', 'commercial', 'other')",
            name="ck_studio_service_packages_category",
        ),
        CheckConstraint("version >= 1", name="ck_studio_service_packages_version_pos"),
        Index("ix_studio_service_packages_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ServicePackageStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    active_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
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


class StudioServicePackageVersion(Base):
    """Versioned snapshot of a studio service package.

    Once published, snapshot fields are immutable at both service and PostgreSQL trigger layers.
    Reference prices in exact integer VND are strictly informational until financial approval.
    """

    __tablename__ = "studio_service_package_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_pkg_versions_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "package_id",
            "version_number",
            name="uq_studio_pkg_versions_tenant_pkg_num",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_studio_pkg_versions_tenant_package",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'superseded', 'archived')",
            name="ck_studio_pkg_versions_status",
        ),
        CheckConstraint("version_number >= 1", name="ck_studio_pkg_versions_num_pos"),
        CheckConstraint(
            "planned_duration_minutes > 0 AND planned_duration_minutes <= 2880",
            name="ck_studio_pkg_versions_duration",
        ),
        CheckConstraint(
            "required_sessions_count >= 1 AND required_sessions_count <= 20",
            name="ck_studio_pkg_versions_sessions",
        ),
        CheckConstraint(
            "included_edited_photos_count >= 0 AND included_delivered_photos_count >= 0",
            name="ck_studio_pkg_versions_photos_nonneg",
        ),
        CheckConstraint(
            "costume_allowance_count >= 0",
            name="ck_studio_pkg_versions_costume_nonneg",
        ),
        CheckConstraint("reference_price_vnd >= 0", name="ck_studio_pkg_versions_price_nonneg"),
        CheckConstraint("currency = 'VND'", name="ck_studio_pkg_versions_currency"),
        Index(
            "ix_studio_pkg_versions_tenant_pkg_status",
            "tenant_id",
            "package_id",
            "status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ServicePackageVersionStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    name_snapshot: Mapped[str] = mapped_column(String(180), nullable=False)
    category_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    planned_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    required_sessions_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    included_edited_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    included_delivered_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    includes_makeup: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    includes_costume_rental: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    costume_allowance_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    reference_price_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="VND",
        server_default=text("'VND'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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


class StudioServicePackageItem(Base):
    """Structured resource requirements, deliverables, makeup, or costume template items."""

    __tablename__ = "studio_service_package_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            [
                "studio_service_package_versions.tenant_id",
                "studio_service_package_versions.id",
            ],
            name="fk_studio_pkg_items_tenant_version",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "rental_variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_studio_pkg_items_tenant_variant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "item_type IN ('resource_requirement', 'deliverable', 'makeup_service', "
            "'costume_component', 'addon')",
            name="ck_studio_pkg_items_type",
        ),
        CheckConstraint(
            "resource_type IS NULL OR resource_type IN "
            "('studio_room', 'photographer', 'makeup_artist', 'equipment', 'other')",
            name="ck_studio_pkg_items_resource_type",
        ),
        CheckConstraint("quantity >= 1", name="ck_studio_pkg_items_qty_pos"),
        Index("ix_studio_pkg_items_tenant_version", "tenant_id", "package_version_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    package_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rental_variant_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
