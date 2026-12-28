from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.public_site.inquiry_schemas import MatchingCustomerCandidateView


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", from_attributes=True)


RentalInquiryStatusLiteral = Literal[
    "new",
    "contacting",
    "converted",
    "rejected",
    "cancelled",
]


# ---------------------------------------------------------------------------
# Anonymous Public Rental Inquiry Submission & Receipt (PII-free receipt!)
# ---------------------------------------------------------------------------


class PublicRentalInquiryItemInput(_CamelModel):
    costume_slug: str = Field(min_length=2, max_length=80, alias="costumeSlug")
    preferred_size_label: str | None = Field(
        default=None, max_length=50, alias="preferredSizeLabel"
    )
    preferred_color: str | None = Field(
        default=None, max_length=80, alias="preferredColor"
    )
    quantity: int = Field(default=1, ge=1, le=5)


class CreatePublicRentalInquiryRequest(_CamelModel):
    items: list[PublicRentalInquiryItemInput] = Field(min_length=1, max_length=10)
    requested_start_date: date = Field(alias="requestedStartDate")
    requested_end_date: date = Field(alias="requestedEndDate")
    customer_name: str = Field(min_length=2, max_length=160, alias="customerName")
    customer_phone: str = Field(min_length=8, max_length=40, alias="customerPhone")
    customer_email: str | None = Field(default=None, max_length=254, alias="customerEmail")
    customer_notes: str | None = Field(default=None, max_length=1500, alias="customerNotes")
    privacy_consent_accepted: bool = Field(alias="privacyConsentAccepted")
    # Honeypot trap field (must remain empty for human visitors)
    website: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _validate_dates(self) -> CreatePublicRentalInquiryRequest:
        if self.requested_end_date < self.requested_start_date:
            raise ValueError("requestedEndDate must be on or after requestedStartDate.")
        return self


class PublicRentalInquiryReceiptItemView(_CamelModel):
    costume_slug: str = Field(alias="costumeSlug")
    product_name: str = Field(alias="productName")
    preferred_size_label: str | None = Field(default=None, alias="preferredSizeLabel")
    preferred_color: str | None = Field(default=None, alias="preferredColor")
    quantity: int


class PublicRentalInquiryReceiptResponse(_CamelModel):
    """Strictly PII-free confirmation returned to anonymous visitors."""

    inquiry_code: str = Field(alias="inquiryCode")
    status: str
    studio_display_name: str = Field(alias="studioDisplayName")
    items: list[PublicRentalInquiryReceiptItemView]
    requested_start_date: date = Field(alias="requestedStartDate")
    requested_end_date: date = Field(alias="requestedEndDate")
    created_at: datetime = Field(alias="createdAt")
    disclaimer: str


# ---------------------------------------------------------------------------
# Staff Rental Inquiry Inbox, Real Availability Inspection & Draft Conversion
# ---------------------------------------------------------------------------


class StaffRentalInquiryItemView(_CamelModel):
    id: UUID
    product_id: UUID = Field(alias="productId")
    public_slug_snapshot: str = Field(alias="publicSlugSnapshot")
    product_name_snapshot: str = Field(alias="productNameSnapshot")
    preferred_size_label: str | None = Field(default=None, alias="preferredSizeLabel")
    preferred_color: str | None = Field(default=None, alias="preferredColor")
    quantity: int


class CandidatePhysicalAssetView(_CamelModel):
    """Real physical RentalAsset candidate with live DressRent availability for staff review."""

    asset_id: UUID = Field(alias="assetId")
    product_id: UUID = Field(alias="productId")
    asset_code: str = Field(alias="assetCode")
    size_label: str | None = Field(default=None, alias="sizeLabel")
    color: str | None = None
    condition_grade: str = Field(alias="conditionGrade")
    lifecycle_status: str = Field(alias="lifecycleStatus")
    custody_status: str = Field(alias="custodyStatus")
    is_available_for_window: bool = Field(alias="isAvailableForWindow")
    unavailable_reason: str | None = Field(default=None, alias="unavailableReason")


class StaffRentalInquiryResponse(_CamelModel):
    id: UUID
    inquiry_code: str = Field(alias="inquiryCode")
    customer_name: str = Field(alias="customerName")
    customer_phone: str = Field(alias="customerPhone")
    customer_email: str | None = Field(default=None, alias="customerEmail")
    requested_start_date: date = Field(alias="requestedStartDate")
    requested_end_date: date = Field(alias="requestedEndDate")
    customer_notes: str | None = Field(default=None, alias="customerNotes")
    status: RentalInquiryStatusLiteral
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    assigned_staff_name: str | None = Field(default=None, alias="assignedStaffName")
    consultation_notes: str | None = Field(default=None, alias="consultationNotes")
    rejection_reason: str | None = Field(default=None, alias="rejectionReason")
    linked_customer_id: UUID | None = Field(default=None, alias="linkedCustomerId")
    linked_rental_order_id: UUID | None = Field(default=None, alias="linkedRentalOrderId")
    linked_rental_order_code: str | None = Field(default=None, alias="linkedRentalOrderCode")
    version: int
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    items: list[StaffRentalInquiryItemView] = Field(default_factory=list)
    matching_customers: list[MatchingCustomerCandidateView] = Field(
        default_factory=list, alias="matchingCustomers"
    )
    candidate_assets: list[CandidatePhysicalAssetView] = Field(
        default_factory=list, alias="candidateAssets"
    )


class StaffRentalInquiryListResponse(_CamelModel):
    items: list[StaffRentalInquiryResponse]
    total: int
    limit: int
    offset: int
    counts_by_status: dict[str, int] = Field(alias="countsByStatus")


class UpdateRentalInquiryRequest(_CamelModel):
    expected_version: int = Field(ge=1, alias="expectedVersion")
    status: Literal["new", "contacting", "rejected", "cancelled"] | None = None
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    consultation_notes: str | None = Field(
        default=None, max_length=2000, alias="consultationNotes"
    )
    rejection_reason: str | None = Field(
        default=None, max_length=300, alias="rejectionReason"
    )


class ConvertRentalInquiryToDraftOrderRequest(_CamelModel):
    expected_version: int = Field(ge=1, alias="expectedVersion")
    existing_customer_id: UUID | None = Field(default=None, alias="existingCustomerId")
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")
    asset_ids: list[UUID] = Field(default_factory=list, max_length=20, alias="assetIds")
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _validate_window(self) -> ConvertRentalInquiryToDraftOrderRequest:
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt.")
        return self


class ConvertRentalInquiryToDraftOrderResponse(_CamelModel):
    inquiry: StaffRentalInquiryResponse
    rental_order_id: UUID = Field(alias="rentalOrderId")
    order_code: str = Field(alias="orderCode")
    order_status: str = Field(alias="orderStatus")
    customer_id: UUID = Field(alias="customerId")
    created_new_customer: bool = Field(alias="createdNewCustomer")
    draft_item_count: int = Field(alias="draftItemCount")
