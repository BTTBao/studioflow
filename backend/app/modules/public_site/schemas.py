from __future__ import annotations

from datetime import datetime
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
    published_slug: str | None = Field(default=None, alias="publishedSlug")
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


class OwnerPortfolioAssetResponse(_CamelModel):
    """Owner management view of an uploaded public portfolio image (never leaks storage keys)."""

    id: UUID
    title: str | None = None
    caption: str | None = None
    category: str | None = None
    alt_text: str = Field(alias="altText")
    mime_type: str = Field(alias="mimeType")
    width: int
    height: int
    byte_size: int = Field(alias="byteSize")
    is_published: bool = Field(alias="isPublished")
    display_order: int = Field(alias="displayOrder")
    preview_url: str = Field(alias="previewUrl")
    thumbnail_url: str = Field(alias="thumbnailUrl")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class UpdatePortfolioAssetRequest(_CamelModel):
    title: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=400)
    category: str | None = Field(default=None, max_length=64)
    alt_text: str | None = Field(default=None, alias="altText", max_length=240)
    is_published: bool | None = Field(default=None, alias="isPublished")
    display_order: int | None = Field(default=None, alias="displayOrder", ge=0, le=9999)


class PublicPortfolioItemView(_CamelModel):
    """Strict allowlist customer-facing portfolio photo view (zero storage keys or internal IDs)."""

    id: UUID
    title: str | None = None
    caption: str | None = None
    category: str | None = None
    alt_text: str = Field(alias="altText")
    width: int
    height: int
    image_url: str = Field(alias="imageUrl")
    thumbnail_url: str = Field(alias="thumbnailUrl")
    display_order: int = Field(alias="displayOrder")


class PublicServiceDeliverablesView(_CamelModel):
    """Strict allowlist of customer-facing deliverables (excludes internal resources & notes)."""

    edited_photos_count: int = Field(alias="editedPhotosCount")
    delivered_photos_count: int = Field(alias="deliveredPhotosCount")
    includes_makeup: bool = Field(alias="includesMakeup")
    includes_costume_rental: bool = Field(alias="includesCostumeRental")
    costume_allowance_count: int = Field(alias="costumeAllowanceCount")
    highlights: list[str] = Field(default_factory=list)


class PublicServicePackageView(_CamelModel):
    """Strict allowlist customer-facing service package view."""

    slug: str
    name: str
    category: str
    description: str | None = None
    image_url: str | None = Field(default=None, alias="imageUrl")
    reference_price_vnd: int | None = Field(default=None, alias="referencePriceVnd")
    currency: str | None = None
    estimated_duration_minutes: int = Field(alias="estimatedDurationMinutes")
    sessions_count: int = Field(alias="sessionsCount")
    deliverables: PublicServiceDeliverablesView


class OwnerPublicServiceListingResponse(_CamelModel):
    """Owner website-visibility configuration row paired with an existing service package."""

    package_id: UUID = Field(alias="packageId")
    package_code: str = Field(alias="packageCode")
    package_name: str = Field(alias="packageName")
    package_status: str = Field(alias="packageStatus")
    category: str
    has_published_version: bool = Field(alias="hasPublishedVersion")
    can_publish_to_website: bool = Field(alias="canPublishToWebsite")
    published_version_number: int | None = Field(default=None, alias="publishedVersionNumber")
    reference_price_vnd: int | None = Field(default=None, alias="referencePriceVnd")
    estimated_duration_minutes: int | None = Field(
        default=None, alias="estimatedDurationMinutes"
    )
    public_slug: str = Field(alias="publicSlug")
    is_published: bool = Field(alias="isPublished")
    show_reference_price: bool = Field(alias="showReferencePrice")
    public_title: str | None = Field(default=None, alias="publicTitle")
    public_description: str | None = Field(default=None, alias="publicDescription")
    cover_asset_id: UUID | None = Field(default=None, alias="coverAssetId")
    display_order: int = Field(alias="displayOrder")


class UpsertPublicServiceListingRequest(_CamelModel):
    public_slug: str | None = Field(default=None, alias="publicSlug", min_length=2, max_length=80)
    is_published: bool = Field(alias="isPublished")
    show_reference_price: bool = Field(default=False, alias="showReferencePrice")
    public_title: str | None = Field(default=None, alias="publicTitle", max_length=160)
    public_description: str | None = Field(default=None, alias="publicDescription", max_length=4000)
    cover_asset_id: UUID | None = Field(default=None, alias="coverAssetId")
    display_order: int = Field(default=0, alias="displayOrder", ge=0, le=9999)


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
    portfolio: list[PublicPortfolioItemView] = Field(default_factory=list)
    services: list[PublicServicePackageView] = Field(default_factory=list)
    has_public_costumes: bool = Field(default=False, alias="hasPublicCostumes")
    public_costume_count: int = Field(default=0, alias="publicCostumeCount")
