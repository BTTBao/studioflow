from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.scheduling.models import (
    StudioAssignmentStatus,
    StudioBookingStatus,
    StudioResourceType,
    StudioUnavailabilityReason,
    StudioUnavailabilityStatus,
)


def _validate_tz_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime values must be timezone-aware (include explicit offset or Z).")
    return dt


def _validate_iana_timezone(tz_name: str) -> str:
    cleaned = tz_name.strip()
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: {cleaned}") from exc
    return cleaned


class CreateStudioResourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    resource_type: StudioResourceType = Field(alias="resourceType")
    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=160)
    location_id: UUID | None = Field(default=None, alias="locationId")
    room_id: UUID | None = Field(default=None, alias="roomId")
    staff_user_id: UUID | None = Field(default=None, alias="staffUserId")
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("code", "name")
    @classmethod
    def _clean(cls, v: str) -> str:
        c = v.strip()
        if len(c) < 2:
            raise ValueError("Must contain at least 2 non-whitespace characters.")
        return c


class UpdateStudioResourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str | None = Field(default=None, min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = Field(default=None, alias="isActive")
    staff_user_id: UUID | None = Field(default=None, alias="staffUserId")


class StudioResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    location_id: UUID | None = Field(default=None, serialization_alias="locationId")
    room_id: UUID | None = Field(default=None, serialization_alias="roomId")
    staff_user_id: UUID | None = Field(default=None, serialization_alias="staffUserId")
    resource_type: StudioResourceType = Field(serialization_alias="resourceType")
    code: str
    name: str
    notes: str | None = None
    is_active: bool = Field(serialization_alias="isActive")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CreateResourceUnavailabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    reason_type: StudioUnavailabilityReason = Field(alias="reasonType")
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _tz_aware(cls, dt: datetime) -> datetime:
        return _validate_tz_aware(dt)

    @model_validator(mode="after")
    def _check_range(self) -> "CreateResourceUnavailabilityRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt.")
        return self


class AffectedBookingSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    booking_id: UUID = Field(serialization_alias="bookingId")
    booking_code: str = Field(serialization_alias="bookingCode")
    session_type: str = Field(serialization_alias="sessionType")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")


class StudioUnavailabilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    resource_id: UUID = Field(serialization_alias="resourceId")
    reason_type: StudioUnavailabilityReason = Field(serialization_alias="reasonType")
    status: StudioUnavailabilityStatus
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    notes: str | None = None
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    affected_bookings: list[AffectedBookingSummary] = Field(
        default_factory=list,
        serialization_alias="affectedBookings",
    )


class BookingAssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    resource_id: UUID = Field(alias="resourceId")
    role_label: str | None = Field(default=None, alias="roleLabel", max_length=80)


class CreateStudioBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    customer_id: UUID = Field(alias="customerId")
    booking_code: str = Field(alias="bookingCode", min_length=2, max_length=80)
    session_type: str = Field(alias="sessionType", min_length=2, max_length=120)
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    studio_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="studioTimezone")
    notes: str | None = Field(default=None, max_length=2000)
    assignments: list[BookingAssignmentInput] = Field(default_factory=list, max_length=20)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _tz_aware(cls, dt: datetime) -> datetime:
        return _validate_tz_aware(dt)

    @field_validator("studio_timezone")
    @classmethod
    def _tz_iana(cls, tz: str) -> str:
        return _validate_iana_timezone(tz)

    @model_validator(mode="after")
    def _check_range(self) -> "CreateStudioBookingRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt.")
        return self


class UpdateStudioBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    session_type: str | None = Field(
        default=None,
        alias="sessionType",
        min_length=2,
        max_length=120,
    )
    starts_at: datetime | None = Field(default=None, alias="startsAt")
    ends_at: datetime | None = Field(default=None, alias="endsAt")
    studio_timezone: str | None = Field(default=None, alias="studioTimezone")
    notes: str | None = Field(default=None, max_length=2000)
    assignments: list[BookingAssignmentInput] | None = Field(default=None, max_length=20)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _tz_aware(cls, dt: datetime | None) -> datetime | None:
        return _validate_tz_aware(dt) if dt is not None else None

    @field_validator("studio_timezone")
    @classmethod
    def _tz_iana(cls, tz: str | None) -> str | None:
        return _validate_iana_timezone(tz) if tz is not None else None


class ConfirmStudioBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)


class CancelStudioBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str) -> str:
        c = v.strip()
        if len(c) < 3:
            raise ValueError("Cancellation reason must contain at least 3 characters.")
        return c


class CompleteStudioBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)


class StudioBookingAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    resource_id: UUID = Field(serialization_alias="resourceId")
    resource_code: str = Field(default="", serialization_alias="resourceCode")
    resource_name: str = Field(default="", serialization_alias="resourceName")
    resource_type: str = Field(default="", serialization_alias="resourceType")
    role_label: str | None = Field(default=None, serialization_alias="roleLabel")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    status: StudioAssignmentStatus


class StudioBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    customer_id: UUID = Field(serialization_alias="customerId")
    customer_name: str = Field(default="", serialization_alias="customerName")
    booking_code: str = Field(serialization_alias="bookingCode")
    session_type: str = Field(serialization_alias="sessionType")
    status: StudioBookingStatus
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    studio_timezone: str = Field(serialization_alias="studioTimezone")
    notes: str | None = None
    cancellation_reason: str | None = Field(default=None, serialization_alias="cancellationReason")
    version: int
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    updated_by_user_id: UUID = Field(serialization_alias="updatedByUserId")
    confirmed_by_user_id: UUID | None = Field(default=None, serialization_alias="confirmedByUserId")
    confirmed_at: datetime | None = Field(default=None, serialization_alias="confirmedAt")
    cancelled_by_user_id: UUID | None = Field(default=None, serialization_alias="cancelledByUserId")
    cancelled_at: datetime | None = Field(default=None, serialization_alias="cancelledAt")
    completed_by_user_id: UUID | None = Field(default=None, serialization_alias="completedByUserId")
    completed_at: datetime | None = Field(default=None, serialization_alias="completedAt")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    assignments: list[StudioBookingAssignmentResponse] = Field(default_factory=list)


class StudioAvailabilitySlotResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kind: str  # "confirmed_booking" | "unavailability"
    reference_id: UUID = Field(serialization_alias="referenceId")
    label: str
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    conflict_booking_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="conflictBookingIds",
    )


class StudioResourceAvailabilityResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    resource: StudioResourceResponse
    slots: list[StudioAvailabilitySlotResponse] = Field(default_factory=list)
    has_conflicts: bool = Field(default=False, serialization_alias="hasConflicts")


class StudioAvailabilityCalendarResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    default_timezone: str = Field(default="Asia/Ho_Chi_Minh", serialization_alias="defaultTimezone")
    resources: list[StudioResourceAvailabilityResponse] = Field(default_factory=list)

