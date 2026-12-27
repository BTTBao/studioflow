from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.photo_delivery.models import (
    PhotoAlbumStatus,
    PhotoDeliveryEventType,
    PhotoEventActorType,
)
from app.modules.tenancy.schemas import TenantBrandingResponse


class CreatePhotoAlbumRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    customer_id: UUID = Field(alias="customerId")
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    allow_full_res_download: bool = Field(default=True, alias="allowFullResDownload")

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Album title must contain at least 2 non-whitespace characters.")
        return cleaned


class UpdatePhotoAlbumRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    allow_full_res_download: bool | None = Field(default=None, alias="allowFullResDownload")
    cover_asset_id: UUID | None = Field(default=None, alias="coverAssetId")

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Album title must contain at least 2 non-whitespace characters.")
        return cleaned


class UpdatePhotoAssetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    is_customer_visible: bool | None = Field(default=None, alias="isCustomerVisible")
    allow_download: bool | None = Field(default=None, alias="allowDownload")
    sort_order: int | None = Field(default=None, alias="sortOrder", ge=0, le=100_000)


class PhotoAssetResponse(BaseModel):
    """Staff-facing photo metadata (NEVER exposes raw internal storage keys)."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    album_id: UUID = Field(serialization_alias="albumId")
    display_filename: str = Field(serialization_alias="displayFilename")
    detected_mime_type: str = Field(serialization_alias="detectedMimeType")
    width: int
    height: int
    byte_size: int = Field(serialization_alias="byteSize")
    sha256_checksum: str = Field(serialization_alias="sha256Checksum")
    is_customer_visible: bool = Field(serialization_alias="isCustomerVisible")
    allow_download: bool = Field(serialization_alias="allowDownload")
    sort_order: int = Field(serialization_alias="sortOrder")
    uploaded_by_user_id: UUID = Field(serialization_alias="uploadedByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")


class PhotoAlbumAccessTokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    album_id: UUID = Field(serialization_alias="albumId")
    label: str | None = None
    allow_download: bool = Field(serialization_alias="allowDownload")
    expires_at: datetime = Field(serialization_alias="expiresAt")
    revoked_at: datetime | None = Field(default=None, serialization_alias="revokedAt")
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    last_accessed_at: datetime | None = Field(default=None, serialization_alias="lastAccessedAt")
    is_active: bool = Field(default=True, serialization_alias="isActive")


class CreateAccessLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    label: str | None = Field(default=None, max_length=120)
    expires_in_hours: int = Field(default=168, alias="expiresInHours", ge=1, le=2160)
    allow_download: bool = Field(default=True, alias="allowDownload")


class CreatedAccessLinkResponse(BaseModel):
    """Returned ONCE on link creation; raw accessToken is never persisted or returned again."""

    model_config = ConfigDict(populate_by_name=True)

    grant: PhotoAlbumAccessTokenResponse
    access_token: str = Field(serialization_alias="accessToken")
    portal_path: str = Field(serialization_alias="portalPath")


class PhotoDeliveryEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    album_id: UUID = Field(serialization_alias="albumId")
    asset_id: UUID | None = Field(default=None, serialization_alias="assetId")
    access_token_id: UUID | None = Field(default=None, serialization_alias="accessTokenId")
    event_type: PhotoDeliveryEventType = Field(serialization_alias="eventType")
    actor_type: PhotoEventActorType = Field(serialization_alias="actorType")
    actor_user_id: UUID | None = Field(default=None, serialization_alias="actorUserId")
    details: str | None = None
    occurred_at: datetime = Field(serialization_alias="occurredAt")


class PhotoAlbumResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    customer_id: UUID = Field(serialization_alias="customerId")
    customer_name: str = Field(default="", serialization_alias="customerName")
    title: str
    description: str | None = None
    status: PhotoAlbumStatus
    allow_full_res_download: bool = Field(serialization_alias="allowFullResDownload")
    cover_asset_id: UUID | None = Field(default=None, serialization_alias="coverAssetId")
    published_by_user_id: UUID | None = Field(
        default=None, serialization_alias="publishedByUserId"
    )
    published_at: datetime | None = Field(default=None, serialization_alias="publishedAt")
    archived_at: datetime | None = Field(default=None, serialization_alias="archivedAt")
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    asset_count: int = Field(default=0, serialization_alias="assetCount")
    active_grant_count: int = Field(default=0, serialization_alias="activeGrantCount")
    assets: list[PhotoAssetResponse] = Field(default_factory=list)
    access_grants: list[PhotoAlbumAccessTokenResponse] = Field(
        default_factory=list,
        serialization_alias="accessGrants",
    )
    recent_events: list[PhotoDeliveryEventResponse] = Field(
        default_factory=list,
        serialization_alias="recentEvents",
    )


class PortalSessionExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    access_token: str = Field(alias="accessToken", min_length=16, max_length=256)


class PortalSessionExchangeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    album_id: UUID = Field(serialization_alias="albumId")
    expires_in: int = Field(serialization_alias="expiresIn")
    allow_download: bool = Field(serialization_alias="allowDownload")


class PortalPhotoAssetResponse(BaseModel):
    """Customer-facing photo metadata (zero internal storage paths or staff IDs)."""

    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    display_filename: str = Field(serialization_alias="displayFilename")
    detected_mime_type: str = Field(serialization_alias="detectedMimeType")
    width: int
    height: int
    byte_size: int = Field(serialization_alias="byteSize")
    can_download: bool = Field(serialization_alias="canDownload")
    is_favorite: bool = Field(default=False, serialization_alias="isFavorite")
    thumbnail_url: str = Field(serialization_alias="thumbnailUrl")
    preview_url: str = Field(serialization_alias="previewUrl")
    download_url: str | None = Field(default=None, serialization_alias="downloadUrl")


class PortalZipLimitsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    max_files: int = Field(serialization_alias="maxFiles")
    max_source_bytes: int = Field(serialization_alias="maxSourceBytes")
    max_archive_bytes: int = Field(serialization_alias="maxArchiveBytes")


class PortalAlbumViewResponse(BaseModel):
    """Branded customer-facing album gallery payload."""

    model_config = ConfigDict(populate_by_name=True)

    album_id: UUID = Field(serialization_alias="albumId")
    title: str
    description: str | None = None
    published_at: datetime | None = Field(default=None, serialization_alias="publishedAt")
    allow_download: bool = Field(serialization_alias="allowDownload")
    cover_asset_id: UUID | None = Field(default=None, serialization_alias="coverAssetId")
    favorite_count: int = Field(default=0, serialization_alias="favoriteCount")
    zip_limits: PortalZipLimitsResponse | None = Field(
        default=None, serialization_alias="zipLimits"
    )
    branding: TenantBrandingResponse
    assets: list[PortalPhotoAssetResponse] = Field(default_factory=list)


class PortalFavoritesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    album_id: UUID = Field(serialization_alias="albumId")
    favorite_count: int = Field(serialization_alias="favoriteCount")
    asset_ids: list[UUID] = Field(default_factory=list, serialization_alias="assetIds")


class PortalZipExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    mode: Literal["selected", "favorites", "all"]
    asset_ids: list[UUID] | None = Field(default=None, alias="assetIds")


class PortalDownloadDescriptorResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mode: str
    url: str
    expires_in_seconds: int | None = Field(
        default=None, serialization_alias="expiresInSeconds"
    )
    immediate_revocation_guaranteed: bool = Field(
        serialization_alias="immediateRevocationGuaranteed"
    )
