from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.scheduling.models import StudioResourceType
from app.modules.studio_services.models import (
    ServicePackageCategory,
    ServicePackageItemType,
    ServicePackageStatus,
    ServicePackageVersionStatus,
)


class ServicePackageItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    item_type: ServicePackageItemType = Field(alias="itemType")
    resource_type: StudioResourceType | None = Field(default=None, alias="resourceType")
    rental_variant_id: UUID | None = Field(default=None, alias="rentalVariantId")
    label: str = Field(min_length=2, max_length=160)
    quantity: int = Field(default=1, ge=1, le=50)
    is_required: bool = Field(default=True, alias="isRequired")
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Item label must contain at least 2 non-whitespace characters.")
        return cleaned

    @model_validator(mode="after")
    def _validate_item_links(self) -> ServicePackageItemInput:
        if (
            self.item_type == ServicePackageItemType.RESOURCE_REQUIREMENT
            and self.resource_type is None
        ):
            raise ValueError("resourceType is required for resource_requirement items.")
        if (
            self.item_type != ServicePackageItemType.COSTUME_COMPONENT
            and self.rental_variant_id is not None
        ):
            raise ValueError("rentalVariantId is only permitted on costume_component items.")
        return self


class CreateServicePackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=180)
    category: ServicePackageCategory
    description: str | None = Field(default=None, max_length=2000)
    customer_description: str | None = Field(
        default=None, alias="customerDescription", max_length=2000
    )
    planned_duration_minutes: int = Field(alias="plannedDurationMinutes", ge=15, le=2880)
    required_sessions_count: int = Field(
        default=1, alias="requiredSessionsCount", ge=1, le=20
    )
    included_edited_photos_count: int = Field(
        alias="includedEditedPhotosCount", ge=0, le=5000
    )
    included_delivered_photos_count: int = Field(
        alias="includedDeliveredPhotosCount", ge=0, le=5000
    )
    includes_makeup: bool = Field(default=False, alias="includesMakeup")
    includes_costume_rental: bool = Field(default=False, alias="includesCostumeRental")
    costume_allowance_count: int = Field(
        default=0, alias="costumeAllowanceCount", ge=0, le=50
    )
    reference_price_vnd: int = Field(alias="referencePriceVnd", ge=0, le=10_000_000_000)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ServicePackageItemInput] = Field(default_factory=list, max_length=40)

    @field_validator("code", "name")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Value must contain at least 2 non-whitespace characters.")
        return cleaned

    @model_validator(mode="after")
    def _validate_deliverables_and_costumes(self) -> CreateServicePackageRequest:
        if self.included_delivered_photos_count < self.included_edited_photos_count:
            raise ValueError(
                "includedDeliveredPhotosCount must be >= includedEditedPhotosCount."
            )
        if not self.includes_costume_rental and self.costume_allowance_count > 0:
            raise ValueError(
                "costumeAllowanceCount must be 0 when includesCostumeRental is false."
            )
        return self


class UpdateServicePackageDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    name: str | None = Field(default=None, min_length=2, max_length=180)
    category: ServicePackageCategory | None = None
    description: str | None = Field(default=None, max_length=2000)
    customer_description: str | None = Field(
        default=None, alias="customerDescription", max_length=2000
    )
    planned_duration_minutes: int | None = Field(
        default=None, alias="plannedDurationMinutes", ge=15, le=2880
    )
    required_sessions_count: int | None = Field(
        default=None, alias="requiredSessionsCount", ge=1, le=20
    )
    included_edited_photos_count: int | None = Field(
        default=None, alias="includedEditedPhotosCount", ge=0, le=5000
    )
    included_delivered_photos_count: int | None = Field(
        default=None, alias="includedDeliveredPhotosCount", ge=0, le=5000
    )
    includes_makeup: bool | None = Field(default=None, alias="includesMakeup")
    includes_costume_rental: bool | None = Field(
        default=None, alias="includesCostumeRental"
    )
    costume_allowance_count: int | None = Field(
        default=None, alias="costumeAllowanceCount", ge=0, le=50
    )
    reference_price_vnd: int | None = Field(
        default=None, alias="referencePriceVnd", ge=0, le=10_000_000_000
    )
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ServicePackageItemInput] | None = Field(default=None, max_length=40)


class ServicePackageItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    item_type: ServicePackageItemType = Field(serialization_alias="itemType")
    resource_type: StudioResourceType | None = Field(
        default=None, serialization_alias="resourceType"
    )
    rental_variant_id: UUID | None = Field(
        default=None, serialization_alias="rentalVariantId"
    )
    label: str
    quantity: int
    is_required: bool = Field(serialization_alias="isRequired")
    notes: str | None = None


class ServicePackageVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    package_id: UUID = Field(serialization_alias="packageId")
    version_number: int = Field(serialization_alias="versionNumber")
    status: ServicePackageVersionStatus
    name_snapshot: str = Field(serialization_alias="nameSnapshot")
    category_snapshot: ServicePackageCategory = Field(serialization_alias="categorySnapshot")
    description: str | None = None
    customer_description: str | None = Field(
        default=None, serialization_alias="customerDescription"
    )
    planned_duration_minutes: int = Field(serialization_alias="plannedDurationMinutes")
    required_sessions_count: int = Field(serialization_alias="requiredSessionsCount")
    included_edited_photos_count: int = Field(
        serialization_alias="includedEditedPhotosCount"
    )
    included_delivered_photos_count: int = Field(
        serialization_alias="includedDeliveredPhotosCount"
    )
    includes_makeup: bool = Field(serialization_alias="includesMakeup")
    includes_costume_rental: bool = Field(serialization_alias="includesCostumeRental")
    costume_allowance_count: int = Field(serialization_alias="costumeAllowanceCount")
    reference_price_vnd: int = Field(serialization_alias="referencePriceVnd")
    currency: str
    notes: str | None = None
    published_by_user_id: UUID | None = Field(
        default=None, serialization_alias="publishedByUserId"
    )
    published_at: datetime | None = Field(default=None, serialization_alias="publishedAt")
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    items: list[ServicePackageItemResponse] = Field(default_factory=list)


class ServicePackageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    code: str
    name: str
    category: ServicePackageCategory
    description: str | None = None
    customer_description: str | None = Field(
        default=None, serialization_alias="customerDescription"
    )
    status: ServicePackageStatus
    active_version_id: UUID | None = Field(default=None, serialization_alias="activeVersionId")
    version: int
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    updated_by_user_id: UUID = Field(serialization_alias="updatedByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    versions: list[ServicePackageVersionResponse] = Field(default_factory=list)


class ServicePackagePreviewResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    package_id: UUID = Field(serialization_alias="packageId")
    package_code: str = Field(serialization_alias="packageCode")
    version_id: UUID = Field(serialization_alias="versionId")
    version_number: int = Field(serialization_alias="versionNumber")
    version_status: ServicePackageVersionStatus = Field(serialization_alias="versionStatus")
    name: str
    category: ServicePackageCategory
    customer_description: str | None = Field(
        default=None, serialization_alias="customerDescription"
    )
    planned_duration_minutes: int = Field(serialization_alias="plannedDurationMinutes")
    required_sessions_count: int = Field(serialization_alias="requiredSessionsCount")
    included_edited_photos_count: int = Field(
        serialization_alias="includedEditedPhotosCount"
    )
    included_delivered_photos_count: int = Field(
        serialization_alias="includedDeliveredPhotosCount"
    )
    includes_makeup: bool = Field(serialization_alias="includesMakeup")
    includes_costume_rental: bool = Field(serialization_alias="includesCostumeRental")
    costume_allowance_count: int = Field(serialization_alias="costumeAllowanceCount")
    reference_price_vnd: int = Field(serialization_alias="referencePriceVnd")
    currency: str
    price_disclaimer: str = Field(serialization_alias="priceDisclaimer")
    costume_reservation_notice: str = Field(serialization_alias="costumeReservationNotice")
    required_resource_types: list[str] = Field(
        default_factory=list, serialization_alias="requiredResourceTypes"
    )
    items: list[ServicePackageItemResponse] = Field(default_factory=list)
