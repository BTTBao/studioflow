from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class PublicBrandingView(_CamelModel):
    studio_name: str = Field(alias="studioName")
    logo_url: str | None = Field(default=None, alias="logoUrl")
    primary_color: str = Field(alias="primaryColor")
    accent_color: str = Field(alias="accentColor")
    surface_color: str = Field(alias="surfaceColor")
    primary_foreground_color: str = Field(alias="primaryForegroundColor")
    accent_foreground_color: str = Field(alias="accentForegroundColor")
    surface_foreground_color: str = Field(alias="surfaceForegroundColor")


class PublicContactView(_CamelModel):
    phone: str | None = None
    email: str | None = None
    business_address: str | None = Field(default=None, alias="businessAddress")
    opening_hours: str | None = Field(default=None, alias="openingHours")
    social_links: dict[str, str] = Field(default_factory=dict, alias="socialLinks")


class PublicProfileContent(_CamelModel):
    display_name: str = Field(alias="displayName")
    tagline: str | None = None
    description: str | None = None
    about_story: str | None = Field(default=None, alias="aboutStory")
    contact_phone: str | None = Field(default=None, alias="contactPhone")
    contact_email: str | None = Field(default=None, alias="contactEmail")
    business_address: str | None = Field(default=None, alias="businessAddress")
    opening_hours: str | None = Field(default=None, alias="openingHours")
    social_links: dict[str, str] = Field(default_factory=dict, alias="socialLinks")
    hero_asset_id: UUID | None = Field(default=None, alias="heroAssetId")


class UpdatePublicStudioProfileRequest(_CamelModel):
    slug: str = Field(min_length=3, max_length=63)
    display_name: str = Field(alias="displayName", min_length=1, max_length=120)
    tagline: str | None = Field(default=None, max_length=220)
    description: str | None = Field(default=None, max_length=4000)
    about_story: str | None = Field(default=None, alias="aboutStory", max_length=8000)
    contact_phone: str | None = Field(default=None, alias="contactPhone", max_length=40)
    contact_email: str | None = Field(default=None, alias="contactEmail", max_length=254)
    business_address: str | None = Field(default=None, alias="businessAddress", max_length=300)
    opening_hours: str | None = Field(default=None, alias="openingHours", max_length=180)
    social_links: dict[str, str | None] = Field(default_factory=dict, alias="socialLinks")
    hero_asset_id: UUID | None = Field(default=None, alias="heroAssetId")


class OwnerPublicStudioProfileResponse(_CamelModel):
    configured: bool
    slug: str
    public_url_path: str = Field(alias="publicUrlPath")
    status: str
    publication_version: int = Field(alias="publicationVersion")
    has_unpublished_changes: bool = Field(alias="hasUnpublishedChanges")
    draft: PublicProfileContent
    published_snapshot: PublicProfileContent | None = Field(
        default=None, alias="publishedSnapshot"
    )
    branding: PublicBrandingView
    published_at: datetime | None = Field(default=None, alias="publishedAt")
    updated_at: datetime | None = Field(default=None, alias="updatedAt")


class PublicStudioSiteResponse(_CamelModel):
    """Strict allowlist customer-facing response for GET /api/v1/public/studios/{slug}."""

    slug: str
    is_preview: bool = Field(default=False, alias="isPreview")
    display_name: str = Field(alias="displayName")
    tagline: str | None = None
    description: str | None = None
    about_story: str | None = Field(default=None, alias="aboutStory")
    contact: PublicContactView
    branding: PublicBrandingView
    hero_image_url: str | None = Field(default=None, alias="heroImageUrl")
    publication_version: int = Field(alias="publicationVersion")
    published_at: datetime | None = Field(default=None, alias="publishedAt")
    portfolio: list[dict[str, Any]] = Field(default_factory=list)
    services: list[dict[str, Any]] = Field(default_factory=list)
