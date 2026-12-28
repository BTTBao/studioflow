from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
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


class PublicSiteStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    UNPUBLISHED = "unpublished"


class PublicPortfolioAsset(Base):
    """Explicitly owner-authorized public portfolio image (isolated from private albums)."""

    __tablename__ = "public_portfolio_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_public_portfolio_assets_tenant_id"),
        CheckConstraint(
            "width > 0 AND width <= 4096 AND height > 0 AND height <= 4096",
            name="ck_public_portfolio_assets_dimensions",
        ),
        CheckConstraint("byte_size > 0", name="ck_public_portfolio_assets_size_pos"),
        CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/webp')",
            name="ck_public_portfolio_assets_mime",
        ),
        Index(
            "ix_public_portfolio_assets_tenant_pub_order",
            "tenant_id",
            "is_published",
            "display_order",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    caption: Mapped[str | None] = mapped_column(String(400), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    alt_text: Mapped[str] = mapped_column(String(240), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(32), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    thumb_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    is_published: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    uploaded_by_user_id: Mapped[UUID] = mapped_column(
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


class PublicStudioProfile(Base):
    """Per-tenant public studio website configuration with draft/published separation."""

    __tablename__ = "public_studio_profiles"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_public_studio_profiles_slug"),
        UniqueConstraint("published_slug", name="uq_public_studio_profiles_published_slug"),
        ForeignKeyConstraint(
            ["tenant_id", "draft_hero_asset_id"],
            ["public_portfolio_assets.tenant_id", "public_portfolio_assets.id"],
            name="fk_public_studio_profiles_draft_hero",
            ondelete="NO ACTION",
        ),
        CheckConstraint(
            "slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
            name="ck_public_studio_profiles_slug_format",
        ),
        CheckConstraint(
            "published_slug IS NULL OR published_slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
            name="ck_public_studio_profiles_pub_slug_format",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'unpublished')",
            name="ck_public_studio_profiles_status",
        ),
        CheckConstraint(
            "publication_version >= 0",
            name="ck_public_studio_profiles_pub_version_nonneg",
        ),
        Index("ix_public_studio_profiles_slug_status", "slug", "status"),
        Index("ix_public_studio_profiles_pub_slug_status", "published_slug", "status"),
    )

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    published_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    draft_display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    draft_tagline: Mapped[str | None] = mapped_column(String(220), nullable=True)
    draft_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_about_story: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    draft_contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    draft_business_address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    draft_opening_hours: Mapped[str | None] = mapped_column(String(180), nullable=True)
    draft_social_links: Mapped[dict[str, str]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    draft_hero_asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=PublicSiteStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    publication_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    published_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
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


class PublicServiceListing(Base):
    """Explicit owner website visibility overlay for published studio service packages."""

    __tablename__ = "public_service_listings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "package_id", name="uq_public_service_listings_tenant_pkg"),
        UniqueConstraint(
            "tenant_id", "public_slug", name="uq_public_service_listings_tenant_slug"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_public_service_listings_tenant_package",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "cover_asset_id"],
            ["public_portfolio_assets.tenant_id", "public_portfolio_assets.id"],
            name="fk_public_service_listings_tenant_cover",
            ondelete="NO ACTION",
        ),
        CheckConstraint(
            "public_slug ~ '^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$'",
            name="ck_public_service_listings_slug_format",
        ),
        Index(
            "ix_public_service_listings_tenant_pub_order",
            "tenant_id",
            "is_published",
            "display_order",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    public_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    is_published: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    show_reference_price: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    public_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    public_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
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


class BookingInquiryStatus(StrEnum):
    NEW = "new"
    CONTACTING = "contacting"
    CONVERTED = "converted"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class PublicBookingInquiry(Base):
    """Tenant-scoped online booking inquiry submitted from a published public studio website.

    An inquiry is NOT a confirmed booking, resource reservation, quote, or financial obligation.
    """

    __tablename__ = "public_booking_inquiries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_public_inquiries_tenant_id"),
        UniqueConstraint("tenant_id", "inquiry_code", name="uq_public_inquiries_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_public_inquiries_tenant_pkg",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            ["studio_service_package_versions.tenant_id", "studio_service_package_versions.id"],
            name="fk_public_inquiries_tenant_pkg_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_public_inquiries_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_public_inquiries_tenant_svc_booking",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('new', 'contacting', 'converted', 'rejected', 'cancelled')",
            name="ck_public_inquiries_status",
        ),
        CheckConstraint("version >= 1", name="ck_public_inquiries_version_pos"),
        CheckConstraint(
            "request_source IN ('public_website')",
            name="ck_public_inquiries_source",
        ),
        Index(
            "uq_public_inquiries_tenant_idem",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_public_inquiries_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_public_inquiries_tenant_dedupe_created",
            "tenant_id",
            "dedupe_hash",
            "created_at",
        ),
        Index(
            "ix_public_inquiries_tenant_phone",
            "tenant_id",
            "customer_phone_normalized",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    inquiry_code: Mapped[str] = mapped_column(String(40), nullable=False)
    public_service_listing_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    package_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    package_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_name_snapshot: Mapped[str | None] = mapped_column(String(180), nullable=True)

    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_phone_normalized: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    preferred_date: Mapped[date] = mapped_column(Date, nullable=False)
    preferred_time_slot: Mapped[str | None] = mapped_column(String(40), nullable=True)
    customer_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="public_website",
        server_default=text("'public_website'"),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=BookingInquiryStatus.NEW.value,
        server_default=text("'new'"),
    )
    assigned_staff_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    consultation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    linked_customer_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    linked_service_booking_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dedupe_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    conversion_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    conversion_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    privacy_consent_accepted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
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


class PublicCostumeListing(Base):
    """Explicit owner website visibility overlay for DressRent catalog products (not assets)."""

    __tablename__ = "public_costume_listings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pub_costume_listings_tenant_id"),
        UniqueConstraint(
            "tenant_id", "product_id", name="uq_pub_costume_listings_tenant_product"
        ),
        UniqueConstraint(
            "tenant_id", "public_slug", name="uq_pub_costume_listings_tenant_slug"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["rental_products.tenant_id", "rental_products.id"],
            name="fk_pub_costume_listings_tenant_product",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "cover_asset_id"],
            ["public_portfolio_assets.tenant_id", "public_portfolio_assets.id"],
            name="fk_pub_costume_listings_tenant_cover",
            ondelete="NO ACTION",
        ),
        CheckConstraint(
            "public_slug ~ '^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$'",
            name="ck_pub_costume_listings_slug_format",
        ),
        CheckConstraint(
            "reference_price_vnd IS NULL OR reference_price_vnd >= 0",
            name="ck_pub_costume_listings_price_nonneg",
        ),
        CheckConstraint(
            "reference_price_unit IN ('per_day', 'per_session', 'per_event')",
            name="ck_pub_costume_listings_price_unit",
        ),
        Index(
            "ix_pub_costume_listings_tenant_pub_order",
            "tenant_id",
            "is_published",
            "display_order",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    public_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    is_published: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    show_reference_price: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    reference_price_vnd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reference_price_unit: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="per_day",
        server_default=text("'per_day'"),
    )
    public_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    public_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    gallery_asset_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    search_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        server_default=text("''"),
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


class PublicRentalInquiry(Base):
    """Non-binding DressRent costume rental inquiry submitted from a public studio website."""

    __tablename__ = "public_rental_inquiries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pub_rental_inquiries_tenant_id"),
        UniqueConstraint(
            "tenant_id", "inquiry_code", name="uq_pub_rental_inquiries_tenant_code"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_pub_rental_inquiries_tenant_customer",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_rental_order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_pub_rental_inquiries_tenant_order",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "requested_end_date >= requested_start_date",
            name="ck_pub_rental_inquiries_date_range",
        ),
        CheckConstraint(
            "status IN ('new', 'contacting', 'converted', 'rejected', 'cancelled')",
            name="ck_pub_rental_inquiries_status",
        ),
        CheckConstraint("version >= 1", name="ck_pub_rental_inquiries_version_pos"),
        Index(
            "ix_pub_rental_inquiries_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_pub_rental_inquiries_tenant_dedupe",
            "tenant_id",
            "dedupe_hash",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    inquiry_code: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_phone_normalized: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    requested_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    requested_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=BookingInquiryStatus.NEW.value,
        server_default=text("'new'"),
    )
    assigned_staff_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    consultation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    linked_customer_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    linked_rental_order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dedupe_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    conversion_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    conversion_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    privacy_consent_accepted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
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


class PublicRentalInquiryItem(Base):
    """Selected public costume product & preferred size inside a rental inquiry."""

    __tablename__ = "public_rental_inquiry_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["public_rental_inquiries.tenant_id", "public_rental_inquiries.id"],
            name="fk_pub_rental_inquiry_items_tenant_inq",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "costume_listing_id"],
            ["public_costume_listings.tenant_id", "public_costume_listings.id"],
            name="fk_pub_rental_inquiry_items_tenant_listing",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["rental_products.tenant_id", "rental_products.id"],
            name="fk_pub_rental_inquiry_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity >= 1 AND quantity <= 5", name="ck_pub_rental_inquiry_items_qty"),
        Index("ix_pub_rental_inquiry_items_tenant_inq", "tenant_id", "inquiry_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    inquiry_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    costume_listing_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    public_slug_snapshot: Mapped[str] = mapped_column(String(80), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    preferred_size_label: Mapped[str | None] = mapped_column(String(50), nullable=True)
    preferred_color: Mapped[str | None] = mapped_column(String(80), nullable=True)
    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
