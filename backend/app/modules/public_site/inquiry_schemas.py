from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class CreatePublicBookingInquiryRequest(_CamelModel):
    """Anonymous visitor booking inquiry payload (minimized PII, validated strictly)."""

    service_slug: str | None = Field(default=None, alias="serviceSlug", max_length=80)
    customer_name: str = Field(alias="customerName", min_length=2, max_length=120)
    customer_phone: str = Field(alias="customerPhone", min_length=6, max_length=40)
    customer_email: str | None = Field(default=None, alias="customerEmail", max_length=254)
    preferred_date: date = Field(alias="preferredDate")
    preferred_time_slot: str | None = Field(
        default=None, alias="preferredTimeSlot", max_length=40
    )
    customer_message: str | None = Field(default=None, alias="customerMessage", max_length=1500)
    privacy_consent_accepted: bool = Field(alias="privacyConsentAccepted")
    # Optional bot-trap honeypot field (must remain empty for human visitors)
    website: str | None = Field(default=None, max_length=200)


class PublicBookingInquiryReceiptResponse(_CamelModel):
    """PII-free public confirmation receipt returned to the anonymous visitor."""

    inquiry_code: str = Field(alias="inquiryCode")
    status: str
    studio_display_name: str = Field(alias="studioDisplayName")
    service_name: str | None = Field(default=None, alias="serviceName")
    preferred_date: date = Field(alias="preferredDate")
    preferred_time_slot: str | None = Field(default=None, alias="preferredTimeSlot")
    created_at: datetime = Field(alias="createdAt")
    disclaimer: str


class MatchingCustomerCandidateView(_CamelModel):
    """Existing tenant customer matched by phone or email for explicit staff reuse."""

    id: UUID
    full_name: str = Field(alias="fullName")
    phone: str
    email: str | None = None


class StaffBookingInquiryResponse(_CamelModel):
    id: UUID
    inquiry_code: str = Field(alias="inquiryCode")
    status: str
    request_source: str = Field(alias="requestSource")
    public_service_listing_id: UUID | None = Field(default=None, alias="publicServiceListingId")
    package_id: UUID | None = Field(default=None, alias="packageId")
    package_version_id: UUID | None = Field(default=None, alias="packageVersionId")
    service_name_snapshot: str | None = Field(default=None, alias="serviceNameSnapshot")
    customer_name: str = Field(alias="customerName")
    customer_phone: str = Field(alias="customerPhone")
    customer_email: str | None = Field(default=None, alias="customerEmail")
    preferred_date: date = Field(alias="preferredDate")
    preferred_time_slot: str | None = Field(default=None, alias="preferredTimeSlot")
    customer_message: str | None = Field(default=None, alias="customerMessage")
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    assigned_staff_name: str | None = Field(default=None, alias="assignedStaffName")
    consultation_notes: str | None = Field(default=None, alias="consultationNotes")
    rejection_reason: str | None = Field(default=None, alias="rejectionReason")
    linked_customer_id: UUID | None = Field(default=None, alias="linkedCustomerId")
    linked_service_booking_id: UUID | None = Field(default=None, alias="linkedServiceBookingId")
    linked_booking_code: str | None = Field(default=None, alias="linkedBookingCode")
    version: int
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    matching_customers: list[MatchingCustomerCandidateView] = Field(
        default_factory=list, alias="matchingCustomers"
    )


class StaffBookingInquiryListResponse(_CamelModel):
    items: list[StaffBookingInquiryResponse]
    total: int
    limit: int
    offset: int
    counts_by_status: dict[str, int] = Field(default_factory=dict, alias="countsByStatus")


class UpdateBookingInquiryRequest(_CamelModel):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    status: Literal["new", "contacting", "rejected", "cancelled"] | None = None
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    consultation_notes: str | None = Field(
        default=None, alias="consultationNotes", max_length=4000
    )
    rejection_reason: str | None = Field(default=None, alias="rejectionReason", max_length=300)


class ConvertInquiryToDraftBookingRequest(_CamelModel):
    """Explicit staff conversion command — creates ONLY a draft service booking."""

    expected_version: int = Field(alias="expectedVersion", ge=1)
    existing_customer_id: UUID | None = Field(default=None, alias="existingCustomerId")
    package_version_id: UUID | None = Field(default=None, alias="packageVersionId")
    booking_code: str | None = Field(default=None, alias="bookingCode", min_length=2, max_length=48)
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    studio_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="studioTimezone", max_length=64)
    notes: str | None = Field(default=None, max_length=2000)


class ConvertInquiryToDraftBookingResponse(_CamelModel):
    inquiry: StaffBookingInquiryResponse
    service_booking_id: UUID = Field(alias="serviceBookingId")
    booking_code: str = Field(alias="bookingCode")
    booking_status: str = Field(alias="bookingStatus")
    customer_id: UUID = Field(alias="customerId")
    created_new_customer: bool = Field(alias="createdNewCustomer")
