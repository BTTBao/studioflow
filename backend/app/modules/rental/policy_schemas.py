from datetime import datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.rental.models import (
    CancellationHandlingMode,
    DamageHandlingMode,
    DurationRoundingRule,
    LateReturnHandlingMode,
    RentalPolicyVersionStatus,
    RentalPrepaymentMode,
    RentalPricingMode,
    ReservationDepositMode,
    SecurityDepositMode,
)


def _validate_policy_coherence(
    *,
    pricing_mode: RentalPricingMode,
    duration_rounding_rule: DurationRoundingRule,
    reservation_deposit_mode: ReservationDepositMode,
    reservation_deposit_fixed_vnd: int | None,
    reservation_deposit_percent: Decimal | None,
    security_deposit_mode: SecurityDepositMode,
    security_deposit_fixed_vnd: int | None,
    security_deposit_percent: Decimal | None,
    rental_prepayment_mode: RentalPrepaymentMode,
    rental_prepayment_percent: Decimal | None,
) -> None:
    if pricing_mode == RentalPricingMode.PER_DAY and duration_rounding_rule not in (
        DurationRoundingRule.CEILING_24H_BLOCK,
        DurationRoundingRule.CALENDAR_DATE_SPAN,
    ):
        raise ValueError(
            "per_day pricing requires ceiling_24h_block or calendar_date_span rounding."
        )
    if (
        pricing_mode == RentalPricingMode.PER_SESSION
        and duration_rounding_rule != DurationRoundingRule.SESSION_BLOCK
    ):
        raise ValueError("per_session pricing requires session_block rounding.")
    if (
        pricing_mode == RentalPricingMode.PER_HOUR
        and duration_rounding_rule != DurationRoundingRule.CEILING_HOUR
    ):
        raise ValueError("per_hour pricing requires ceiling_hour rounding.")

    if reservation_deposit_mode == ReservationDepositMode.FIXED and (
        reservation_deposit_fixed_vnd is None
    ):
        raise ValueError(
            "reservationDepositFixedVnd is required when reservationDepositMode=fixed."
        )
    if reservation_deposit_mode == ReservationDepositMode.PERCENTAGE and (
        reservation_deposit_percent is None
    ):
        raise ValueError(
            "reservationDepositPercent is required when reservationDepositMode=percentage."
        )

    if security_deposit_mode == SecurityDepositMode.FIXED and security_deposit_fixed_vnd is None:
        raise ValueError("securityDepositFixedVnd is required when securityDepositMode=fixed.")
    if (
        security_deposit_mode == SecurityDepositMode.PERCENTAGE_ASSET_VALUE
        and security_deposit_percent is None
    ):
        raise ValueError(
            "securityDepositPercent is required when "
            "securityDepositMode=percentage_asset_value."
        )

    if (
        rental_prepayment_mode == RentalPrepaymentMode.PERCENTAGE
        and rental_prepayment_percent is None
    ):
        raise ValueError(
            "rentalPrepaymentPercent is required when rentalPrepaymentMode=percentage."
        )


class CreateRentalPolicyDraftRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    pricing_mode: RentalPricingMode = Field(
        default=RentalPricingMode.PER_DAY, alias="pricingMode"
    )
    duration_rounding_rule: DurationRoundingRule = Field(
        default=DurationRoundingRule.CEILING_24H_BLOCK, alias="durationRoundingRule"
    )
    session_duration_hours: int = Field(default=4, alias="sessionDurationHours", ge=1, le=24)
    studio_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="studioTimezone", max_length=64)

    reservation_deposit_mode: ReservationDepositMode = Field(
        default=ReservationDepositMode.PERCENTAGE, alias="reservationDepositMode"
    )
    reservation_deposit_fixed_vnd: int | None = Field(
        default=None, alias="reservationDepositFixedVnd", ge=0
    )
    reservation_deposit_percent: Decimal | None = Field(
        default=Decimal("30.00"),
        alias="reservationDepositPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    security_deposit_mode: SecurityDepositMode = Field(
        default=SecurityDepositMode.FIXED, alias="securityDepositMode"
    )
    security_deposit_fixed_vnd: int | None = Field(
        default=500000, alias="securityDepositFixedVnd", ge=0
    )
    security_deposit_percent: Decimal | None = Field(
        default=None,
        alias="securityDepositPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    rental_prepayment_mode: RentalPrepaymentMode = Field(
        default=RentalPrepaymentMode.FULL_AT_HANDOVER, alias="rentalPrepaymentMode"
    )
    rental_prepayment_percent: Decimal | None = Field(
        default=None,
        alias="rentalPrepaymentPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    cancellation_handling_mode: CancellationHandlingMode = Field(
        default=CancellationHandlingMode.MANUAL_REVIEW, alias="cancellationHandlingMode"
    )
    cancellation_policy_summary: str = Field(
        default=(
            "Cancellations require an explicit reason and authorized studio review; "
            "deposits are never automatically forfeited."
        ),
        alias="cancellationPolicySummary",
        min_length=1,
        max_length=2000,
    )
    late_return_handling_mode: LateReturnHandlingMode = Field(
        default=LateReturnHandlingMode.MANUAL_DECISION, alias="lateReturnHandlingMode"
    )
    late_return_grace_minutes: int = Field(
        default=30, alias="lateReturnGraceMinutes", ge=0, le=1440
    )
    late_return_policy_summary: str = Field(
        default=(
            "Late returns trigger an operational warning and duration calculation; "
            "any fee requires manual authorized review."
        ),
        alias="lateReturnPolicySummary",
        min_length=1,
        max_length=2000,
    )
    damage_handling_mode: DamageHandlingMode = Field(
        default=DamageHandlingMode.MANUAL_INSPECTION_CHARGE, alias="damageHandlingMode"
    )
    damage_policy_summary: str = Field(
        default=(
            "Damage requires photo/inspection evidence and manual proposed charge review; "
            "security deposits are never automatically deducted."
        ),
        alias="damagePolicySummary",
        min_length=1,
        max_length=2000,
    )

    @field_validator("studio_timezone")
    @classmethod
    def check_timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except ZoneInfoNotFoundError:
            raise ValueError(f"Unknown IANA timezone: {v}") from None
        return v

    @model_validator(mode="after")
    def check_coherence(self) -> "CreateRentalPolicyDraftRequest":
        _validate_policy_coherence(
            pricing_mode=self.pricing_mode,
            duration_rounding_rule=self.duration_rounding_rule,
            reservation_deposit_mode=self.reservation_deposit_mode,
            reservation_deposit_fixed_vnd=self.reservation_deposit_fixed_vnd,
            reservation_deposit_percent=self.reservation_deposit_percent,
            security_deposit_mode=self.security_deposit_mode,
            security_deposit_fixed_vnd=self.security_deposit_fixed_vnd,
            security_deposit_percent=self.security_deposit_percent,
            rental_prepayment_mode=self.rental_prepayment_mode,
            rental_prepayment_percent=self.rental_prepayment_percent,
        )
        return self


class UpdateRentalPolicyDraftRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    pricing_mode: RentalPricingMode | None = Field(default=None, alias="pricingMode")
    duration_rounding_rule: DurationRoundingRule | None = Field(
        default=None, alias="durationRoundingRule"
    )
    session_duration_hours: int | None = Field(
        default=None, alias="sessionDurationHours", ge=1, le=24
    )
    studio_timezone: str | None = Field(default=None, alias="studioTimezone", max_length=64)

    reservation_deposit_mode: ReservationDepositMode | None = Field(
        default=None, alias="reservationDepositMode"
    )
    reservation_deposit_fixed_vnd: int | None = Field(
        default=None, alias="reservationDepositFixedVnd", ge=0
    )
    reservation_deposit_percent: Decimal | None = Field(
        default=None,
        alias="reservationDepositPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    security_deposit_mode: SecurityDepositMode | None = Field(
        default=None, alias="securityDepositMode"
    )
    security_deposit_fixed_vnd: int | None = Field(
        default=None, alias="securityDepositFixedVnd", ge=0
    )
    security_deposit_percent: Decimal | None = Field(
        default=None,
        alias="securityDepositPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    rental_prepayment_mode: RentalPrepaymentMode | None = Field(
        default=None, alias="rentalPrepaymentMode"
    )
    rental_prepayment_percent: Decimal | None = Field(
        default=None,
        alias="rentalPrepaymentPercent",
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
    )

    cancellation_handling_mode: CancellationHandlingMode | None = Field(
        default=None, alias="cancellationHandlingMode"
    )
    cancellation_policy_summary: str | None = Field(
        default=None, alias="cancellationPolicySummary", min_length=1, max_length=2000
    )
    late_return_handling_mode: LateReturnHandlingMode | None = Field(
        default=None, alias="lateReturnHandlingMode"
    )
    late_return_grace_minutes: int | None = Field(
        default=None, alias="lateReturnGraceMinutes", ge=0, le=1440
    )
    late_return_policy_summary: str | None = Field(
        default=None, alias="lateReturnPolicySummary", min_length=1, max_length=2000
    )
    damage_handling_mode: DamageHandlingMode | None = Field(
        default=None, alias="damageHandlingMode"
    )
    damage_policy_summary: str | None = Field(
        default=None, alias="damagePolicySummary", min_length=1, max_length=2000
    )

    @field_validator("studio_timezone")
    @classmethod
    def check_timezone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        try:
            ZoneInfo(v)
        except ZoneInfoNotFoundError:
            raise ValueError(f"Unknown IANA timezone: {v}") from None
        return v


class RentalPolicyVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    policy_id: UUID = Field(serialization_alias="policyId")
    version_number: int = Field(serialization_alias="versionNumber")
    status: RentalPolicyVersionStatus
    title: str
    pricing_mode: RentalPricingMode = Field(serialization_alias="pricingMode")
    duration_rounding_rule: DurationRoundingRule = Field(serialization_alias="durationRoundingRule")
    session_duration_hours: int = Field(serialization_alias="sessionDurationHours")
    studio_timezone: str = Field(serialization_alias="studioTimezone")
    reservation_deposit_mode: ReservationDepositMode = Field(
        serialization_alias="reservationDepositMode"
    )
    reservation_deposit_fixed_vnd: int | None = Field(
        serialization_alias="reservationDepositFixedVnd"
    )
    reservation_deposit_percent: Decimal | None = Field(
        serialization_alias="reservationDepositPercent"
    )
    security_deposit_mode: SecurityDepositMode = Field(serialization_alias="securityDepositMode")
    security_deposit_fixed_vnd: int | None = Field(serialization_alias="securityDepositFixedVnd")
    security_deposit_percent: Decimal | None = Field(serialization_alias="securityDepositPercent")
    rental_prepayment_mode: RentalPrepaymentMode = Field(
        serialization_alias="rentalPrepaymentMode"
    )
    rental_prepayment_percent: Decimal | None = Field(serialization_alias="rentalPrepaymentPercent")
    cancellation_handling_mode: CancellationHandlingMode = Field(
        serialization_alias="cancellationHandlingMode"
    )
    cancellation_policy_summary: str = Field(serialization_alias="cancellationPolicySummary")
    late_return_handling_mode: LateReturnHandlingMode = Field(
        serialization_alias="lateReturnHandlingMode"
    )
    late_return_grace_minutes: int = Field(serialization_alias="lateReturnGraceMinutes")
    late_return_policy_summary: str = Field(serialization_alias="lateReturnPolicySummary")
    damage_handling_mode: DamageHandlingMode = Field(serialization_alias="damageHandlingMode")
    damage_policy_summary: str = Field(serialization_alias="damagePolicySummary")
    published_at: datetime | None = Field(serialization_alias="publishedAt")
    retired_at: datetime | None = Field(serialization_alias="retiredAt")
    created_at: datetime = Field(serialization_alias="createdAt")


class CurrentRentalPolicyResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    has_published_policy: bool = Field(serialization_alias="hasPublishedPolicy")
    policy: RentalPolicyVersionResponse | None = None


class QuoteLineInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    label: str = Field(default="Rental Item", min_length=1, max_length=120)
    unit_rate_vnd: int = Field(alias="unitRateVnd", ge=0)
    asset_declared_value_vnd: int = Field(default=0, alias="assetDeclaredValueVnd", ge=0)
    quantity: int = Field(default=1, ge=1, le=100)


class QuotePreviewRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    draft_order_id: UUID | None = Field(default=None, alias="draftOrderId")
    policy_version_id: UUID | None = Field(default=None, alias="policyVersionId")
    starts_at: AwareDatetime | None = Field(default=None, alias="startsAt")
    ends_at: AwareDatetime | None = Field(default=None, alias="endsAt")
    items: list[QuoteLineInput] = Field(default_factory=list)


class QuotePaymentBreakdown(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    currency: str = "VND"
    rental_charge_vnd: int = Field(serialization_alias="rentalChargeVnd")
    reservation_deposit_vnd: int = Field(serialization_alias="reservationDepositVnd")
    rental_prepayment_vnd: int = Field(serialization_alias="rentalPrepaymentVnd")
    remaining_rental_balance_vnd: int = Field(serialization_alias="remainingRentalBalanceVnd")
    refundable_security_deposit_vnd: int = Field(serialization_alias="refundableSecurityDepositVnd")
    total_due_before_handover_vnd: int = Field(serialization_alias="totalDueBeforeHandoverVnd")


class QuotePreviewResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    policy_version_id: UUID = Field(serialization_alias="policyVersionId")
    policy_version_number: int = Field(serialization_alias="policyVersionNumber")
    policy_status: RentalPolicyVersionStatus = Field(serialization_alias="policyStatus")
    draft_order_id: UUID | None = Field(default=None, serialization_alias="draftOrderId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    pricing_mode: RentalPricingMode = Field(serialization_alias="pricingMode")
    duration_rounding_rule: DurationRoundingRule = Field(serialization_alias="durationRoundingRule")
    billable_units: int = Field(serialization_alias="billableUnits")
    breakdown: QuotePaymentBreakdown
    cancellation_policy_summary: str = Field(serialization_alias="cancellationPolicySummary")
    late_return_policy_summary: str = Field(serialization_alias="lateReturnPolicySummary")
    damage_policy_summary: str = Field(serialization_alias="damagePolicySummary")
    is_non_financial_preview: bool = Field(
        default=True, serialization_alias="isNonFinancialPreview"
    )
    financial_movement_created: bool = Field(
        default=False, serialization_alias="financialMovementCreated"
    )
    is_contract_accepted: bool = Field(default=False, serialization_alias="isContractAccepted")
