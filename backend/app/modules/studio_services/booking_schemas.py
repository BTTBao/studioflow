from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.scheduling.schemas import BookingAssignmentInput, StudioBookingResponse
from app.modules.studio_services.models import (
    OperationalCompletionStatus,
    ServiceBookingStatus,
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


class ServiceSessionScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    studio_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="studioTimezone")
    notes: str | None = Field(default=None, max_length=1000)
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
    def _check_range(self) -> ServiceSessionScheduleInput:
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt.")
        return self


class CreateServiceBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    booking_code: str = Field(alias="bookingCode", min_length=2, max_length=80)
    customer_id: UUID = Field(alias="customerId")
    package_version_id: UUID = Field(alias="packageVersionId")
    linked_rental_order_id: UUID | None = Field(default=None, alias="linkedRentalOrderId")
    notes: str | None = Field(default=None, max_length=2000)
    sessions: list[ServiceSessionScheduleInput] = Field(min_length=1, max_length=20)

    @field_validator("booking_code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("bookingCode must contain at least 2 non-whitespace characters.")
        return cleaned


class ConfirmServiceBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)


class RescheduleServiceBookingSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    session_link_id: UUID = Field(alias="sessionLinkId")
    reason: str = Field(min_length=3, max_length=500)
    new_starts_at: datetime = Field(alias="newStartsAt")
    new_ends_at: datetime = Field(alias="newEndsAt")
    studio_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="studioTimezone")
    assignments: list[BookingAssignmentInput] = Field(min_length=1, max_length=20)

    @field_validator("new_starts_at", "new_ends_at")
    @classmethod
    def _tz_aware(cls, dt: datetime) -> datetime:
        return _validate_tz_aware(dt)

    @field_validator("studio_timezone")
    @classmethod
    def _tz_iana(cls, tz: str) -> str:
        return _validate_iana_timezone(tz)

    @model_validator(mode="after")
    def _check_range(self) -> RescheduleServiceBookingSessionRequest:
        if self.new_ends_at <= self.new_starts_at:
            raise ValueError("newEndsAt must be strictly greater than newStartsAt.")
        return self


class CancelServiceBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Cancellation reason must contain at least 3 characters.")
        return cleaned


class CompleteServiceSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)


class LinkedRentalStatusResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    rental_order_id: UUID | None = Field(default=None, serialization_alias="rentalOrderId")
    rental_order_code: str | None = Field(default=None, serialization_alias="rentalOrderCode")
    rental_order_status: str | None = Field(default=None, serialization_alias="rentalOrderStatus")
    includes_costume_in_package: bool = Field(serialization_alias="includesCostumeInPackage")
    costume_secured: bool = Field(serialization_alias="costumeSecured")
    notice: str


class ServiceBookingSessionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    session_sequence: int = Field(serialization_alias="sessionSequence")
    is_current: bool = Field(serialization_alias="isCurrent")
    rescheduled_from_session_id: UUID | None = Field(
        default=None, serialization_alias="rescheduledFromSessionId"
    )
    studio_booking: StudioBookingResponse = Field(serialization_alias="studioBooking")


class ServiceBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    booking_code: str = Field(serialization_alias="bookingCode")
    customer_id: UUID = Field(serialization_alias="customerId")
    customer_name: str = Field(default="", serialization_alias="customerName")
    package_id: UUID = Field(serialization_alias="packageId")
    package_version_id: UUID = Field(serialization_alias="packageVersionId")
    package_snapshot: dict[str, Any] = Field(
        default_factory=dict, serialization_alias="packageSnapshot"
    )
    status: ServiceBookingStatus
    operational_completion_status: OperationalCompletionStatus = Field(
        serialization_alias="operationalCompletionStatus"
    )
    financial_settlement_status: str = Field(serialization_alias="financialSettlementStatus")
    version: int
    notes: str | None = None
    cancellation_reason: str | None = Field(default=None, serialization_alias="cancellationReason")
    linked_rental: LinkedRentalStatusResponse | None = Field(
        default=None, serialization_alias="linkedRental"
    )
    confirmed_at: datetime | None = Field(default=None, serialization_alias="confirmedAt")
    cancelled_at: datetime | None = Field(default=None, serialization_alias="cancelledAt")
    completed_at: datetime | None = Field(default=None, serialization_alias="completedAt")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    sessions: list[ServiceBookingSessionResponse] = Field(default_factory=list)
