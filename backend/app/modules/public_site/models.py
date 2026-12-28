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
