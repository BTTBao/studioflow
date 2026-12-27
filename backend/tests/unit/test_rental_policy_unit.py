from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.rental.models import (
    DurationRoundingRule,
    RentalPolicyVersion,
    RentalPrepaymentMode,
    RentalPricingMode,
    ReservationDepositMode,
    SecurityDepositMode,
)
from app.modules.rental.policy_schemas import CreateRentalPolicyDraftRequest, QuoteLineInput
from app.modules.rental.policy_service import (
    calculate_billable_units,
    calculate_policy_quote_breakdown,
)


def test_explicit_duration_rounding_rules() -> None:
    start = datetime(2027, 4, 1, 2, 0, tzinfo=UTC)  # 09:00 Asia/Ho_Chi_Minh

    # 25 hours -> 2 days under ceiling_24h_block
    assert (
        calculate_billable_units(
            starts_at=start,
            ends_at=start + timedelta(hours=25),
            duration_rounding_rule=DurationRoundingRule.CEILING_24H_BLOCK,
        )
        == 2
    )

    # 10 hours crossing midnight local time -> 2 days under calendar_date_span, 1 under 24h block
    late_evening = datetime(2027, 4, 1, 14, 0, tzinfo=UTC)  # 21:00+07
    next_morning = datetime(2027, 4, 2, 0, 0, tzinfo=UTC)  # 07:00+07
    assert (
        calculate_billable_units(
            starts_at=late_evening,
            ends_at=next_morning,
            duration_rounding_rule=DurationRoundingRule.CEILING_24H_BLOCK,
        )
        == 1
    )
    assert (
        calculate_billable_units(
            starts_at=late_evening,
            ends_at=next_morning,
            duration_rounding_rule=DurationRoundingRule.CALENDAR_DATE_SPAN,
            studio_timezone="Asia/Ho_Chi_Minh",
        )
        == 2
    )

    # 5 hours with 4-hour sessions -> 2 sessions
    assert (
        calculate_billable_units(
            starts_at=start,
            ends_at=start + timedelta(hours=5),
            duration_rounding_rule=DurationRoundingRule.SESSION_BLOCK,
            session_duration_hours=4,
        )
        == 2
    )

    # 90 minutes -> 2 billable hours under ceiling_hour
    assert (
        calculate_billable_units(
            starts_at=start,
            ends_at=start + timedelta(minutes=90),
            duration_rounding_rule=DurationRoundingRule.CEILING_HOUR,
        )
        == 2
    )


def test_exact_vnd_arithmetic_and_three_financial_concepts_separated() -> None:
    policy = RentalPolicyVersion(
        id=uuid4(),
        tenant_id=uuid4(),
        policy_id=uuid4(),
        version_number=1,
        status="published",
        title="Couture VND Policy",
        pricing_mode=RentalPricingMode.PER_DAY.value,
        duration_rounding_rule=DurationRoundingRule.CEILING_24H_BLOCK.value,
        session_duration_hours=4,
        studio_timezone="Asia/Ho_Chi_Minh",
        reservation_deposit_mode=ReservationDepositMode.PERCENTAGE.value,
        reservation_deposit_percent=Decimal("33.33"),
        security_deposit_mode=SecurityDepositMode.PERCENTAGE_ASSET_VALUE.value,
        security_deposit_percent=Decimal("25.00"),
        rental_prepayment_mode=RentalPrepaymentMode.FULL_AT_HANDOVER.value,
        cancellation_handling_mode="manual_review",
        cancellation_policy_summary="Manual review",
        late_return_handling_mode="manual_decision",
        late_return_grace_minutes=30,
        late_return_policy_summary="Manual decision",
        damage_handling_mode="manual_inspection_charge",
        damage_policy_summary="Manual inspection",
        created_by_user_id=uuid4(),
    )

    items = [
        QuoteLineInput(
            label="Silk Gown",
            unitRateVnd=1_000_000,
            assetDeclaredValueVnd=6_000_000,
            quantity=1,
        )
    ]
    breakdown = calculate_policy_quote_breakdown(policy=policy, billable_units=3, items=items)

    # Rental charge = 3 * 1,000,000 = 3,000,000 VND
    # Reservation deposit = round(3,000,000 * 33.33%) = 999,900 VND
    # Rental prepayment = remaining rental charge = 2,000,100 VND
    # Refundable security deposit = 25% of 6,000,000 = 1,500,000 VND (separate from rental revenue!)
    assert breakdown.rental_charge_vnd == 3_000_000
    assert breakdown.reservation_deposit_vnd == 999_900
    assert breakdown.rental_prepayment_vnd == 2_000_100
    assert breakdown.remaining_rental_balance_vnd == 0
    assert breakdown.refundable_security_deposit_vnd == 1_500_000
    assert breakdown.total_due_before_handover_vnd == 4_500_000


def test_policy_schema_rejects_invalid_percentages_and_negative_amounts() -> None:
    with pytest.raises(ValidationError):
        CreateRentalPolicyDraftRequest(
            title="Bad Percent",
            reservationDepositMode=ReservationDepositMode.PERCENTAGE,
            reservationDepositPercent=Decimal("105.00"),
        )
    with pytest.raises(ValidationError):
        CreateRentalPolicyDraftRequest(
            title="Negative Fixed",
            reservationDepositMode=ReservationDepositMode.FIXED,
            reservationDepositFixedVnd=-50000,
        )
    with pytest.raises(ValidationError):
        CreateRentalPolicyDraftRequest(
            title="Mismatched Rounding",
            pricingMode=RentalPricingMode.PER_SESSION,
            durationRoundingRule=DurationRoundingRule.CEILING_24H_BLOCK,
        )
