from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.modules.finance.ledger_schemas import FinancialJournalEntryResponse
from app.modules.finance.models import (
    AllocationSourceCategory,
    ManualReceiptCategory,
    PaymentMethod,
    PaymentVerificationStatus,
    ProposedChargeStatus,
    ProposedChargeType,
    RefundRequestStatus,
)


class RecordManualReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    category: ManualReceiptCategory
    amount_vnd: StrictInt = Field(alias="amountVnd", gt=0)
    payment_method: PaymentMethod = Field(alias="paymentMethod")
    evidence_reference: str | None = Field(default=None, alias="evidenceReference", max_length=500)
    notes: str | None = Field(default=None, max_length=500)


class ManualReceiptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    journal_entry_id: UUID = Field(serialization_alias="journalEntryId")
    category: ManualReceiptCategory
    amount_vnd: int = Field(serialization_alias="amountVnd")
    payment_method: PaymentMethod = Field(serialization_alias="paymentMethod")
    evidence_reference: str | None = Field(default=None, serialization_alias="evidenceReference")
    verification_status: PaymentVerificationStatus = Field(serialization_alias="verificationStatus")
    idempotency_key: str = Field(serialization_alias="idempotencyKey")
    notes: str | None = None
    recorded_by_user_id: UUID = Field(serialization_alias="recordedByUserId")
    recorded_at: datetime = Field(serialization_alias="recordedAt")
    is_reversed: bool = Field(default=False, serialization_alias="isReversed")


class CreateRefundRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    deposit_category: ManualReceiptCategory = Field(alias="depositCategory")
    amount_vnd: StrictInt = Field(alias="amountVnd", gt=0)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 non-whitespace characters.")
        return cleaned


class DecideRefundRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    decision_notes: str = Field(alias="decisionNotes", min_length=3, max_length=500)

    @field_validator("decision_notes")
    @classmethod
    def _clean_notes(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Decision notes must contain at least 3 non-whitespace characters.")
        return cleaned


class RecordRefundDisbursementInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    payment_method: PaymentMethod = Field(alias="paymentMethod")
    evidence_reference: str | None = Field(default=None, alias="evidenceReference", max_length=500)


class RefundRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    deposit_category: ManualReceiptCategory = Field(serialization_alias="depositCategory")
    amount_vnd: int = Field(serialization_alias="amountVnd")
    status: RefundRequestStatus
    reason: str
    requested_by_user_id: UUID = Field(serialization_alias="requestedByUserId")
    requested_at: datetime = Field(serialization_alias="requestedAt")
    decided_by_user_id: UUID | None = Field(default=None, serialization_alias="decidedByUserId")
    decided_at: datetime | None = Field(default=None, serialization_alias="decidedAt")
    decision_notes: str | None = Field(default=None, serialization_alias="decisionNotes")
    recorded_by_user_id: UUID | None = Field(default=None, serialization_alias="recordedByUserId")
    recorded_at: datetime | None = Field(default=None, serialization_alias="recordedAt")
    payment_method: PaymentMethod | None = Field(default=None, serialization_alias="paymentMethod")
    evidence_reference: str | None = Field(default=None, serialization_alias="evidenceReference")
    journal_entry_id: UUID | None = Field(default=None, serialization_alias="journalEntryId")


class ProposeChargeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    incident_id: UUID | None = Field(default=None, alias="incidentId")
    charge_type: ProposedChargeType = Field(alias="chargeType")
    amount_vnd: StrictInt = Field(alias="amountVnd", gt=0)
    description: str = Field(min_length=3, max_length=500)
    evidence_reference: str | None = Field(default=None, alias="evidenceReference", max_length=500)

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Description must contain at least 3 non-whitespace characters.")
        return cleaned


class DecideProposedChargeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    approve: bool
    decision_notes: str = Field(alias="decisionNotes", min_length=3, max_length=500)

    @field_validator("decision_notes")
    @classmethod
    def _clean_notes(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Decision notes must contain at least 3 non-whitespace characters.")
        return cleaned


class ProposedChargeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID = Field(serialization_alias="orderId")
    incident_id: UUID | None = Field(default=None, serialization_alias="incidentId")
    charge_type: ProposedChargeType = Field(serialization_alias="chargeType")
    amount_vnd: int = Field(serialization_alias="amountVnd")
    status: ProposedChargeStatus
    description: str
    evidence_reference: str | None = Field(default=None, serialization_alias="evidenceReference")
    proposed_by_user_id: UUID = Field(serialization_alias="proposedByUserId")
    proposed_at: datetime = Field(serialization_alias="proposedAt")
    decided_by_user_id: UUID | None = Field(default=None, serialization_alias="decidedByUserId")
    decided_at: datetime | None = Field(default=None, serialization_alias="decidedAt")
    decision_notes: str | None = Field(default=None, serialization_alias="decisionNotes")
    journal_entry_id: UUID | None = Field(default=None, serialization_alias="journalEntryId")


class AllocateLiabilityToOrderInput(BaseModel):
    """Explicit allocation of a reservation deposit or rental prepayment against order AR."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    source_category: AllocationSourceCategory = Field(alias="sourceCategory")
    amount_vnd: StrictInt = Field(alias="amountVnd", gt=0)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 non-whitespace characters.")
        return cleaned


class OrderFinancialSummaryResponse(BaseModel):
    """Explicit separated financial summary (no single ambiguous balance field)."""

    model_config = ConfigDict(populate_by_name=True)

    order_id: UUID = Field(serialization_alias="orderId")
    order_code: str = Field(serialization_alias="orderCode")
    order_operational_status: str = Field(serialization_alias="orderOperationalStatus")
    financial_settlement_status: str = Field(serialization_alias="financialSettlementStatus")
    currency: str = "VND"
    sandbox_finance_enabled: bool = Field(serialization_alias="sandboxFinanceEnabled")
    external_payment_verification_supported: bool = Field(
        default=False,
        serialization_alias="externalPaymentVerificationSupported",
    )

    # Due amounts (from confirmed immutable quote + approved manual charges)
    rental_charge_due_vnd: int = Field(serialization_alias="rentalChargeDueVnd")
    reservation_deposit_due_vnd: int = Field(serialization_alias="reservationDepositDueVnd")
    rental_prepayment_due_vnd: int = Field(serialization_alias="rentalPrepaymentDueVnd")
    security_deposit_due_vnd: int = Field(serialization_alias="securityDepositDueVnd")
    approved_damage_charges_vnd: int = Field(serialization_alias="approvedDamageChargesVnd")
    approved_late_charges_vnd: int = Field(serialization_alias="approvedLateChargesVnd")

    # Recorded receipts (manually_recorded_unverified; excludes reversed entries)
    reservation_deposit_received_vnd: int = Field(
        serialization_alias="reservationDepositReceivedVnd"
    )
    rental_prepayment_received_vnd: int = Field(serialization_alias="rentalPrepaymentReceivedVnd")
    security_deposit_received_vnd: int = Field(serialization_alias="securityDepositReceivedVnd")
    total_recorded_received_vnd: int = Field(serialization_alias="totalRecordedReceivedVnd")

    # Recorded refunds (excludes reversed entries)
    reservation_deposit_refunded_vnd: int = Field(
        serialization_alias="reservationDepositRefundedVnd"
    )
    rental_prepayment_refunded_vnd: int = Field(serialization_alias="rentalPrepaymentRefundedVnd")
    security_deposit_refunded_vnd: int = Field(serialization_alias="securityDepositRefundedVnd")
    total_recorded_refunded_vnd: int = Field(serialization_alias="totalRecordedRefundedVnd")

    # Explicit liability allocations applied against AR (never silent deposit-to-revenue)
    reservation_deposit_allocated_vnd: int = Field(
        serialization_alias="reservationDepositAllocatedVnd"
    )
    rental_prepayment_applied_vnd: int = Field(
        serialization_alias="rentalPrepaymentAppliedVnd"
    )
    total_allocated_to_ar_vnd: int = Field(serialization_alias="totalAllocatedToArVnd")

    # Remaining refundable / unapplied liabilities (strictly separated from rental revenue)
    reservation_deposit_refundable_vnd: int = Field(
        serialization_alias="reservationDepositRefundableVnd"
    )
    rental_prepayment_refundable_vnd: int = Field(
        serialization_alias="rentalPrepaymentRefundableVnd"
    )
    security_deposit_refundable_vnd: int = Field(
        serialization_alias="securityDepositRefundableVnd"
    )
    total_refundable_vnd: int = Field(serialization_alias="totalRefundableVnd")

    # Outstanding rental & approved charge obligations
    outstanding_rental_obligation_vnd: int = Field(
        serialization_alias="outstandingRentalObligationVnd"
    )

    # Pending workflow blockers
    pending_refund_requests_count: int = Field(serialization_alias="pendingRefundRequestsCount")
    pending_proposed_charges_count: int = Field(serialization_alias="pendingProposedChargesCount")
    open_incidents_count: int = Field(serialization_alias="openIncidentsCount")
    can_settle: bool = Field(serialization_alias="canSettle")
    settlement_blockers: list[str] = Field(
        default_factory=list,
        serialization_alias="settlementBlockers",
    )

    # Detailed lists
    receipts: list[ManualReceiptResponse] = Field(default_factory=list)
    refund_requests: list[RefundRequestResponse] = Field(
        default_factory=list,
        serialization_alias="refundRequests",
    )
    proposed_charges: list[ProposedChargeResponse] = Field(
        default_factory=list,
        serialization_alias="proposedCharges",
    )
    movements: list[FinancialJournalEntryResponse] = Field(default_factory=list)
