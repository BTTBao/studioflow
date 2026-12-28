from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", from_attributes=True)


ReferencePriceUnit = Literal["per_day", "per_session", "per_event"]


# ---------------------------------------------------------------------------
# Owner Costume Website Listing Schemas
# ---------------------------------------------------------------------------


class UpsertPublicCostumeListingRequest(_CamelModel):
    public_slug: str = Field(min_length=2, max_length=80, alias="publicSlug")
    is_published: bool = Field(default=False, alias="isPublished")
    show_reference_price: bool = Field(default=False, alias="showReferencePrice")
    reference_price_vnd: int | None = Field(
        default=None, ge=0, le=500_000_000, alias="referencePriceVnd"
    )
    reference_price_unit: ReferencePriceUnit = Field(
        default="per_day", alias="referencePriceUnit"
    )
    public_title: str | None = Field(default=None, max_length=160, alias="publicTitle")
    public_description: str | None = Field(
        default=None, max_length=3000, alias="publicDescription"
    )
    cover_asset_id: UUID | None = Field(default=None, alias="coverAssetId")
    gallery_asset_ids: list[UUID] = Field(
        default_factory=list, max_length=10, alias="galleryAssetIds"
    )
    display_order: int = Field(default=0, ge=0, le=10000, alias="displayOrder")


class OwnerCostumeSizeOptionView(_CamelModel):
    variant_id: UUID = Field(alias="variantId")
    size_label: str = Field(alias="sizeLabel")
    color: str


class OwnerPublicCostumeListingResponse(_CamelModel):
    product_id: UUID = Field(alias="productId")
    product_sku: str = Field(alias="productSku")
    product_name: str = Field(alias="productName")
    product_is_active: bool = Field(alias="productIsActive")
    category_name: str | None = Field(default=None, alias="categoryName")
    category_slug: str | None = Field(default=None, alias="categorySlug")
    available_sizes: list[OwnerCostumeSizeOptionView] = Field(
        default_factory=list, alias="availableSizes"
    )
    listing_id: UUID | None = Field(default=None, alias="listingId")
    public_slug: str | None = Field(default=None, alias="publicSlug")
    is_published: bool = Field(default=False, alias="isPublished")
    show_reference_price: bool = Field(default=False, alias="showReferencePrice")
    reference_price_vnd: int | None = Field(default=None, alias="referencePriceVnd")
    reference_price_unit: ReferencePriceUnit = Field(
        default="per_day", alias="referencePriceUnit"
    )
    public_title: str | None = Field(default=None, alias="publicTitle")
    public_description: str | None = Field(default=None, alias="publicDescription")
    cover_asset_id: UUID | None = Field(default=None, alias="coverAssetId")
    gallery_asset_ids: list[UUID] = Field(default_factory=list, alias="galleryAssetIds")
    display_order: int = Field(default=0, alias="displayOrder")
    updated_at: datetime | None = Field(default=None, alias="updatedAt")


# ---------------------------------------------------------------------------
# Strict Allowlisted Public Customer-Facing Costume Catalog Schemas
# (Product/Variant level ONLY — zero physical asset serials, custody,
#  incidents, maintenance, reservations, costs, or storage keys!)
# ---------------------------------------------------------------------------


class PublicCostumeSizeOptionView(_CamelModel):
    size_label: str = Field(alias="sizeLabel")
    color: str


class PublicCostumeCategoryView(_CamelModel):
    slug: str
    name: str
    item_count: int = Field(alias="itemCount")


class PublicCostumeListingView(_CamelModel):
    public_slug: str = Field(alias="publicSlug")
    title: str
    category_name: str | None = Field(default=None, alias="categoryName")
    category_slug: str | None = Field(default=None, alias="categorySlug")
    description: str | None = None
    available_sizes: list[PublicCostumeSizeOptionView] = Field(
        default_factory=list, alias="availableSizes"
    )
    reference_price_vnd: int | None = Field(default=None, alias="referencePriceVnd")
    reference_price_unit: ReferencePriceUnit = Field(
        default="per_day", alias="referencePriceUnit"
    )
    show_reference_price: bool = Field(default=False, alias="showReferencePrice")
    cover_image_url: str | None = Field(default=None, alias="coverImageUrl")
    gallery_image_urls: list[str] = Field(default_factory=list, alias="galleryImageUrls")
    display_order: int = Field(default=0, alias="displayOrder")


class PublicCostumeCatalogResponse(_CamelModel):
    studio_slug: str = Field(alias="studioSlug")
    studio_display_name: str = Field(alias="studioDisplayName")
    items: list[PublicCostumeListingView]
    total: int
    limit: int
    offset: int
    categories: list[PublicCostumeCategoryView]
