from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", from_attributes=True)


# ---------------------------------------------------------------------------
# Staff Journey Access Management Schemas
# ---------------------------------------------------------------------------


class CreateJourneyAccessGrantRequest(_CamelModel):
    label: str | None = Field(default=None, max_length=120)
    expires_in_days: int = Field(default=30, ge=1, le=90, alias="expiresInDays")
    replace_active: bool = Field(default=False, alias="replaceActive")


class ReplaceJourneyAccessGrantRequest(_CamelModel):
    label: str | None = Field(default=None, max_length=120)
    expires_in_days: int = Field(default=30, ge=1, le=90, alias="expiresInDays")


class UpdateCustomerPreparationRequest(_CamelModel):
    customer_preparation_notes: str | None = Field(
        default=None,
        max_length=2000,
        alias="customerPreparationNotes",
    )


class JourneyAccessGrantResponse(_CamelModel):
    id: UUID
    service_booking_id: UUID = Field(alias="serviceBookingId")
    label: str | None = None
    status: Literal["active", "expired", "revoked"]
    expires_at: datetime = Field(alias="expiresAt")
    revoked_at: datetime | None = Field(default=None, alias="revokedAt")
    replaced_by_grant_id: UUID | None = Field(default=None, alias="replacedByGrantId")
    created_at: datetime = Field(alias="createdAt")
    last_accessed_at: datetime | None = Field(default=None, alias="lastAccessedAt")


class CreatedJourneyAccessGrantResponse(_CamelModel):
    grant: JourneyAccessGrantResponse
    access_token: str = Field(alias="accessToken")
    portal_path: str = Field(alias="portalPath")


class BookingJourneyAccessOverviewResponse(_CamelModel):
    service_booking_id: UUID = Field(alias="serviceBookingId")
    booking_code: str = Field(alias="bookingCode")
    customer_preparation_notes: str | None = Field(
        default=None, alias="customerPreparationNotes"
    )
    grants: list[JourneyAccessGrantResponse]


# ---------------------------------------------------------------------------
# Customer Portal Exchange & Session Schemas
# ---------------------------------------------------------------------------


class JourneySessionExchangeRequest(_CamelModel):
    access_token: str = Field(min_length=16, max_length=256, alias="accessToken")


class JourneySessionExchangeResponse(_CamelModel):
    journey_id: UUID = Field(alias="journeyId")
    expires_in: int = Field(alias="expiresIn")
