from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.rental.models import ReservationStatus


class CreateReservationRequest(BaseModel):
    """Phase 0 spike request payload.

    WARNING: tenantId is supplied directly for Phase 0 spike testing only.
    This is NOT a production authentication or tenant-resolution design.
    """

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
