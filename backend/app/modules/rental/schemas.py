from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.rental.models import (
    AssetConditionGrade,
    AssetCustodyStatus,
    AssetLifecycleStatus,
    ReservationStatus,
)


class CreateAssetRequest(BaseModel):
    """Create a physical rental asset scoped to the server-derived TenantContext."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    asset_code: str = Field(alias="assetCode", min_length=1, max_length=100)
    variant_id: UUID | None = Field(default=None, alias="variantId")
    size_label: str | None = Field(default=None, alias="sizeLabel", max_length=50)
    condition_grade: AssetConditionGrade = Field(
        default=AssetConditionGrade.GOOD,
        alias="conditionGrade",
    )
    lifecycle_status: AssetLifecycleStatus = Field(
        default=AssetLifecycleStatus.AVAILABLE,
        alias="lifecycleStatus",
    )
    notes: str | None = Field(default=None, max_length=2000)


class UpdateAssetRequest(BaseModel):
    """Update physical asset metadata while preserving stable UUID identity and tenant."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    asset_code: str | None = Field(default=None, alias="assetCode", min_length=1, max_length=100)
    variant_id: UUID | None = Field(default=None, alias="variantId")
    size_label: str | None = Field(default=None, alias="sizeLabel", max_length=50)
    condition_grade: AssetConditionGrade | None = Field(default=None, alias="conditionGrade")
    lifecycle_status: AssetLifecycleStatus | None = Field(default=None, alias="lifecycleStatus")
    notes: str | None = Field(default=None, max_length=2000)


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    variant_id: UUID | None = Field(serialization_alias="variantId")
    asset_code: str = Field(serialization_alias="assetCode")
    size_label: str | None = Field(serialization_alias="sizeLabel")
    condition_grade: AssetConditionGrade = Field(serialization_alias="conditionGrade")
    lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="lifecycleStatus")
    custody_status: AssetCustodyStatus = Field(serialization_alias="custodyStatus")
    notes: str | None


class CreateTenantReservationRequest(BaseModel):
    """Production reservation request.

    tenantId is intentionally omitted and forbidden (extra='forbid'); tenant scope
    is derived exclusively from the server-side authenticated TenantContext.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    asset_id: UUID = Field(alias="assetId")
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")

    @model_validator(mode="after")
    def validate_time_range(self) -> "CreateTenantReservationRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class CreateReservationRequest(BaseModel):
    """Phase 0 spike request payload (test-only router)."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    tenant_id: UUID = Field(alias="tenantId")
    asset_id: UUID = Field(alias="assetId")
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")

    @model_validator(mode="after")
    def validate_time_range(self) -> "CreateReservationRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class ReservationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    asset_id: UUID = Field(serialization_alias="assetId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    status: ReservationStatus
