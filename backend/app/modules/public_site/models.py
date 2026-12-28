from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class PublicStudioProfile(Base):
    """Per-tenant public studio website configuration with draft/published separation."""

    __tablename__ = "public_studio_profiles"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_public_studio_profiles_slug"),
        CheckConstraint(
            "slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
            name="ck_public_studio_profiles_slug_format",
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
    )

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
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
