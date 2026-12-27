from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.rental.models import QuoteAcceptanceMethod, QuoteStatus


class GenerateOrderQuoteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    policy_version_id: UUID | None = Field(default=None, alias="policyVersionId")
    expires_in_hours: int = Field(default=48, alias="expiresInHours", ge=1, le=720)
    asset_declared_values_vnd: dict[str, int] = Field(
        default_factory=dict,
        alias="assetDeclaredValuesVnd",
    )


class AcceptOrderQuoteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    accepted_by_customer_name: str = Field(
        alias="acceptedByCustomerName", min_length=1, max_length=255
    )
    acceptance_method: QuoteAcceptanceMethod = Field(alias="acceptanceMethod")
    evidence_reference: str = Field(alias="evidenceReference", min_length=1, max_length=500)
    expected_policy_version_id: UUID | None = Field(
        default=None, alias="expectedPolicyVersionId"
    )
    expected_quote_hash: str | None = Field(
        default=None, alias="expectedQuoteHash", min_length=16, max_length=64
    )


class QuoteAcceptanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    quote_id: UUID = Field(serialization_alias="quoteId")
    accepted_policy_version_id: UUID = Field(serialization_alias="acceptedPolicyVersionId")
    accepted_by_customer_name: str = Field(serialization_alias="acceptedByCustomerName")
    acceptance_method: QuoteAcceptanceMethod = Field(serialization_alias="acceptanceMethod")
    evidence_reference: str = Field(serialization_alias="evidenceReference")
    recorded_by_user_id: UUID = Field(serialization_alias="recordedByUserId")
    accepted_at: datetime = Field(serialization_alias="acceptedAt")
    payment_received_claimed: bool = Field(serialization_alias="paymentReceivedClaimed")


class OrderQuoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    policy_version_id: UUID = Field(serialization_alias="policyVersionId")
    quote_version: int = Field(serialization_alias="quoteVersion")
    order_version_snapshot: int = Field(serialization_alias="orderVersionSnapshot")
    quote_hash: str = Field(serialization_alias="quoteHash")
    status: QuoteStatus
    expires_at: datetime = Field(serialization_alias="expiresAt")
    billable_units: int = Field(serialization_alias="billableUnits")
    rental_charge_vnd: int = Field(serialization_alias="rentalChargeVnd")
    reservation_deposit_vnd: int = Field(serialization_alias="reservationDepositVnd")
    rental_prepayment_vnd: int = Field(serialization_alias="rentalPrepaymentVnd")
    remaining_rental_balance_vnd: int = Field(serialization_alias="remainingRentalBalanceVnd")
    refundable_security_deposit_vnd: int = Field(serialization_alias="refundableSecurityDepositVnd")
    total_due_before_handover_vnd: int = Field(serialization_alias="totalDueBeforeHandoverVnd")
    quote_snapshot_json: dict[str, object] = Field(serialization_alias="quoteSnapshot")
    created_at: datetime = Field(serialization_alias="createdAt")
    acceptance: QuoteAcceptanceResponse | None = None
    is_reservation: bool = Field(default=False, serialization_alias="isReservation")
    is_proof_of_payment: bool = Field(default=False, serialization_alias="isProofOfPayment")
