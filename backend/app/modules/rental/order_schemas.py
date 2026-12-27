from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.rental.models import (
    FinancialSettlementStatus,
    RentalOrderItemStatus,
    RentalOrderStatus,
)


class CreateDraftOrderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    customer_id: UUID = Field(alias="customerId")
    order_code: str = Field(alias="orderCode", min_length=1, max_length=80)
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_range(self) -> "CreateDraftOrderRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class UpdateDraftOrderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    starts_at: AwareDatetime | None = Field(default=None, alias="startsAt")
    ends_at: AwareDatetime | None = Field(default=None, alias="endsAt")
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_partial_range(self) -> "UpdateDraftOrderRequest":
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class AddDraftOrderItemRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    asset_id: UUID = Field(alias="assetId")
    starts_at: AwareDatetime | None = Field(default=None, alias="startsAt")
    ends_at: AwareDatetime | None = Field(default=None, alias="endsAt")
    unit_price_snapshot_amount: Decimal | None = Field(
        default=None,
        alias="unitPriceSnapshotAmount",
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    price_snapshot_currency: str = Field(
        default="VND",
        alias="priceSnapshotCurrency",
        min_length=3,
        max_length=3,
    )

    @model_validator(mode="after")
    def validate_item_range(self) -> "AddDraftOrderItemRequest":
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class UpdateDraftOrderItemRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    asset_id: UUID | None = Field(default=None, alias="assetId")
    starts_at: AwareDatetime | None = Field(default=None, alias="startsAt")
    ends_at: AwareDatetime | None = Field(default=None, alias="endsAt")
    status: RentalOrderItemStatus | None = None
    unit_price_snapshot_amount: Decimal | None = Field(
        default=None,
        alias="unitPriceSnapshotAmount",
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    price_snapshot_currency: str | None = Field(
        default=None,
        alias="priceSnapshotCurrency",
        min_length=3,
        max_length=3,
    )


class ConfirmOrderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    idempotency_key: str | None = Field(
        default=None, alias="idempotencyKey", min_length=1, max_length=128
    )


class ConfirmationEligibilityResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    order_id: UUID = Field(serialization_alias="orderId")
    production_policy_approved: bool = Field(serialization_alias="productionPolicyApproved")
    sandbox_confirmation_enabled: bool = Field(serialization_alias="sandboxConfirmationEnabled")
    has_valid_accepted_quote: bool = Field(serialization_alias="hasValidAcceptedQuote")
    accepted_quote_id: UUID | None = Field(default=None, serialization_alias="acceptedQuoteId")
    eligible_for_sandbox_confirmation: bool = Field(
        serialization_alias="eligibleForSandboxConfirmation"
    )
    blockers: list[str] = Field(default_factory=list)


class RentalOrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    asset_id: UUID = Field(serialization_alias="assetId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    status: RentalOrderItemStatus
    unit_price_snapshot_amount: Decimal | None = Field(
        serialization_alias="unitPriceSnapshotAmount"
    )
    price_snapshot_currency: str = Field(serialization_alias="priceSnapshotCurrency")


class RentalOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    customer_id: UUID = Field(serialization_alias="customerId")
    order_code: str = Field(serialization_alias="orderCode")
    status: RentalOrderStatus
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    notes: str | None
    policy_version_id: UUID | None = Field(default=None, serialization_alias="policyVersionId")
    policy_snapshot_json: dict[str, object] | None = Field(
        default=None, serialization_alias="policySnapshot"
    )
    confirmed_quote_id: UUID | None = Field(default=None, serialization_alias="confirmedQuoteId")
    financial_settlement_status: FinancialSettlementStatus = Field(
        default=FinancialSettlementStatus.PENDING_SETTLEMENT,
        serialization_alias="financialSettlementStatus",
    )
    version: int
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    items: list[RentalOrderItemResponse] = Field(default_factory=list)
