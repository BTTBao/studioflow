from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.tenancy.schemas import TenantBrandingResponse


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


class AuthorizeJourneyAlbumRequest(_CamelModel):
    allow_download: bool = Field(default=True, alias="allowDownload")
    expires_in_hours: int | None = Field(
        default=None, ge=1, le=2160, alias="expiresInHours"
    )


class JourneyAccessGrantResponse(_CamelModel):
    id: UUID
    service_booking_id: UUID = Field(alias="serviceBookingId")
    label: str | None = None
    status: Literal["active", "expired", "revoked"]
    expires_at: datetime = Field(alias="expiresAt")
    revoked_at: datetime | None = Field(default=None, alias="revokedAt")
    replaced_by_grant_id: UUID | None = Field(default=None, alias="replacedByGrantId")
    authorized_album_grant_id: UUID | None = Field(
        default=None, alias="authorizedAlbumGrantId"
    )
    album_access_authorized: bool = Field(default=False, alias="albumAccessAuthorized")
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
    linked_album_ready_to_authorize: bool = Field(
        default=False, alias="linkedAlbumReadyToAuthorize"
    )
    linked_album_title: str | None = Field(default=None, alias="linkedAlbumTitle")
    grants: list[JourneyAccessGrantResponse]


# ---------------------------------------------------------------------------
# Customer Portal Exchange & Session Schemas
# ---------------------------------------------------------------------------


class JourneySessionExchangeRequest(_CamelModel):
    access_token: str = Field(min_length=16, max_length=256, alias="accessToken")


class JourneySessionExchangeResponse(_CamelModel):
    journey_id: UUID = Field(alias="journeyId")
    expires_in: int = Field(alias="expiresIn")


# ---------------------------------------------------------------------------
# Strict Allowlisted Customer Journey Read Model Schemas (Branch B)
# ---------------------------------------------------------------------------

JourneyStageCode = Literal[
    "inquiry_received",
    "draft_booking",
    "confirmed_booking",
    "scheduled_session",
    "completed_session",
    "production_in_progress",
    "customer_review_available",
    "album_ready",
    "delivered",
    "cancelled",
]

AlbumAvailabilityState = Literal[
    "unavailable",
    "preparing",
    "access_revoked",
    "ready",
    "delivered",
]


class JourneyStudioContactView(_CamelModel):
    display_name: str = Field(alias="displayName")
    tagline: str | None = None
    public_slug: str | None = Field(default=None, alias="publicSlug")
    hero_image_url: str | None = Field(default=None, alias="heroImageUrl")
    phone: str | None = None
    email: str | None = None
    business_address: str | None = Field(default=None, alias="businessAddress")
    opening_hours: str | None = Field(default=None, alias="openingHours")
    social_links: dict[str, str] = Field(default_factory=dict, alias="socialLinks")


class JourneyCustomerGreetingView(_CamelModel):
    greeting_name: str = Field(alias="greetingName")


class JourneyPackageSnapshotView(_CamelModel):
    package_name: str = Field(alias="packageName")
    category: str | None = None
    customer_description: str | None = Field(default=None, alias="customerDescription")
    planned_duration_minutes: int | None = Field(default=None, alias="plannedDurationMinutes")
    required_sessions_count: int = Field(default=1, alias="requiredSessionsCount")
    included_edited_photos_count: int = Field(default=0, alias="includedEditedPhotosCount")
    included_delivered_photos_count: int = Field(default=0, alias="includedDeliveredPhotosCount")
    includes_makeup: bool = Field(default=False, alias="includesMakeup")
    includes_costume_rental: bool = Field(default=False, alias="includesCostumeRental")
    costume_allowance_count: int = Field(default=0, alias="costumeAllowanceCount")
    highlights: list[str] = Field(default_factory=list)


class JourneySessionView(_CamelModel):
    session_sequence: int = Field(alias="sessionSequence")
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    timezone: str
    status: Literal["draft", "confirmed", "completed", "cancelled"]
    location_name: str | None = Field(default=None, alias="locationName")
    location_address: str | None = Field(default=None, alias="locationAddress")
    was_rescheduled: bool = Field(default=False, alias="wasRescheduled")
    rescheduled_at: datetime | None = Field(default=None, alias="rescheduledAt")


class JourneyProductionView(_CamelModel):
    has_job: bool = Field(alias="hasJob")
    status: (
        Literal[
            "not_started",
            "in_progress",
            "ready_for_review",
            "ready_for_delivery",
            "delivered",
        ]
        | None
    ) = None
    updated_at: datetime | None = Field(default=None, alias="updatedAt")
    delivered_at: datetime | None = Field(default=None, alias="deliveredAt")


class JourneyMilestoneView(_CamelModel):
    key: JourneyStageCode
    state: Literal["completed", "current", "upcoming", "cancelled"]
    occurred_at: datetime | None = Field(default=None, alias="occurredAt")


class JourneyAlbumSummaryView(_CamelModel):
    album_id: UUID = Field(alias="albumId")
    title: str
    description: str | None = None
    published_at: datetime | None = Field(default=None, alias="publishedAt")
    photo_count: int = Field(alias="photoCount")
    favorite_count: int = Field(alias="favoriteCount")
    allow_download: bool = Field(alias="allowDownload")
    access_state: Literal["ready", "delivered"] = Field(alias="accessState")
    cover_thumbnail_url: str | None = Field(default=None, alias="coverThumbnailUrl")


class JourneyBookingView(_CamelModel):
    booking_code: str = Field(alias="bookingCode")
    status: Literal["draft", "confirmed", "in_production", "completed", "cancelled"]
    created_at: datetime = Field(alias="createdAt")
    confirmed_at: datetime | None = Field(default=None, alias="confirmedAt")
    cancelled_at: datetime | None = Field(default=None, alias="cancelledAt")
    completed_at: datetime | None = Field(default=None, alias="completedAt")
    has_inquiry_origin: bool = Field(default=False, alias="hasInquiryOrigin")
    inquiry_code: str | None = Field(default=None, alias="inquiryCode")
    inquiry_created_at: datetime | None = Field(default=None, alias="inquiryCreatedAt")
    preparation_instructions: str | None = Field(default=None, alias="preparationInstructions")


class CustomerJourneyOverviewResponse(_CamelModel):
    journey_id: UUID = Field(alias="journeyId")
    expires_at: datetime = Field(alias="expiresAt")
    branding: TenantBrandingResponse
    studio: JourneyStudioContactView
    customer: JourneyCustomerGreetingView
    booking: JourneyBookingView
    package_summary: JourneyPackageSnapshotView = Field(alias="packageSummary")
    sessions: list[JourneySessionView]
    production: JourneyProductionView
    journey_stage: JourneyStageCode = Field(alias="journeyStage")
    timeline: list[JourneyMilestoneView]
    album_availability: AlbumAvailabilityState = Field(alias="albumAvailability")
    albums: list[JourneyAlbumSummaryView]


class JourneyAlbumOpenSessionResponse(_CamelModel):
    album_id: UUID = Field(alias="albumId")
    expires_in: int = Field(alias="expiresIn")
    allow_download: bool = Field(alias="allowDownload")
