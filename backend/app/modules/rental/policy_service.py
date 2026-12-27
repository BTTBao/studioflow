from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from math import ceil
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    InvalidReservationRangeError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import (
    CancellationHandlingMode,
    DamageHandlingMode,
    DurationRoundingRule,
    LateReturnHandlingMode,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalPolicy,
    RentalPolicyVersion,
    RentalPolicyVersionStatus,
    RentalPrepaymentMode,
    RentalPricingMode,
    ReservationDepositMode,
    SecurityDepositMode,
)
from app.modules.rental.policy_schemas import (
    CreateRentalPolicyDraftRequest,
    QuoteLineInput,
    QuotePaymentBreakdown,
    QuotePreviewRequest,
    QuotePreviewResponse,
    UpdateRentalPolicyDraftRequest,
    _validate_policy_coherence,
)
from app.modules.tenancy.context import TenantContext


class PolicyValidationError(AppError):
    status_code = 422
    code = "INVALID_RENTAL_POLICY"
    message = "Rental policy configuration is invalid."


def _lock_tenant_row(db: Session, tenant_id: UUID) -> None:
    db.execute(
        text("SELECT id FROM tenants WHERE id = :tenant_id FOR UPDATE"),
        {"tenant_id": tenant_id},
    )


def _round_vnd(amount: Decimal) -> int:
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calculate_billable_units(
    *,
    starts_at: datetime,
    ends_at: datetime,
    duration_rounding_rule: DurationRoundingRule,
    session_duration_hours: int = 4,
    studio_timezone: str = "Asia/Ho_Chi_Minh",
) -> int:
    """Deterministic billable unit calculation with explicit rounding rules."""
    if ends_at <= starts_at:
        raise InvalidReservationRangeError("endsAt must be strictly greater than startsAt.")

    total_seconds = Decimal(str((ends_at - starts_at).total_seconds()))

    if duration_rounding_rule == DurationRoundingRule.CEILING_24H_BLOCK:
        blocks = total_seconds / Decimal("86400")
        return max(1, ceil(blocks))

    if duration_rounding_rule == DurationRoundingRule.CALENDAR_DATE_SPAN:
        tz = ZoneInfo(studio_timezone)
        local_start = starts_at.astimezone(tz).date()
        local_end = ends_at.astimezone(tz).date()
        return max(1, (local_end - local_start).days + 1)

    if duration_rounding_rule == DurationRoundingRule.SESSION_BLOCK:
        session_secs = Decimal(session_duration_hours * 3600)
        return max(1, ceil(total_seconds / session_secs))

    if duration_rounding_rule == DurationRoundingRule.CEILING_HOUR:
        return max(1, ceil(total_seconds / Decimal("3600")))

    raise PolicyValidationError(f"Unsupported rounding rule: {duration_rounding_rule}")


def calculate_policy_quote_breakdown(
    *,
    policy: RentalPolicyVersion,
    billable_units: int,
    items: list[QuoteLineInput],
) -> QuotePaymentBreakdown:
    """Compute exact VND integer/Decimal quote breakdown separating all 3 financial concepts.

    1. Reservation deposit (đặt cọc giữ lịch)
    2. Rental prepayment (tiền thuê trả trước)
    3. Refundable security deposit (ký cược / thế chân — separate from rental revenue)
    """
    rental_charge_vnd = sum(
        item.unit_rate_vnd * item.quantity * billable_units for item in items
    )
    total_asset_value_vnd = sum(
        item.asset_declared_value_vnd * item.quantity for item in items
    )

    # 1. Reservation deposit (capped at rental charge so it never exceeds total rental price)
    res_mode = ReservationDepositMode(policy.reservation_deposit_mode)
    if res_mode == ReservationDepositMode.NONE:
        reservation_deposit_vnd = 0
    elif res_mode == ReservationDepositMode.FIXED:
        reservation_deposit_vnd = min(
            rental_charge_vnd, int(policy.reservation_deposit_fixed_vnd or 0)
        )
    else:
        pct = Decimal(policy.reservation_deposit_percent or Decimal("0"))
        reservation_deposit_vnd = min(
            rental_charge_vnd,
            _round_vnd(Decimal(rental_charge_vnd) * pct / Decimal("100")),
        )

    # 2. Rental prepayment (remaining rental charge due prior to handover)
    remaining_after_res = max(0, rental_charge_vnd - reservation_deposit_vnd)
    prep_mode = RentalPrepaymentMode(policy.rental_prepayment_mode)
    if prep_mode == RentalPrepaymentMode.NONE:
        rental_prepayment_vnd = 0
    elif prep_mode == RentalPrepaymentMode.FULL_AT_HANDOVER:
        rental_prepayment_vnd = remaining_after_res
    else:
        prep_pct = Decimal(policy.rental_prepayment_percent or Decimal("0"))
        target_prepayment = _round_vnd(Decimal(rental_charge_vnd) * prep_pct / Decimal("100"))
        rental_prepayment_vnd = min(remaining_after_res, target_prepayment)

    remaining_rental_balance_vnd = max(
        0, rental_charge_vnd - reservation_deposit_vnd - rental_prepayment_vnd
    )

    # 3. Refundable security deposit (kept strictly separate from rental revenue)
    sec_mode = SecurityDepositMode(policy.security_deposit_mode)
    if sec_mode == SecurityDepositMode.NONE:
        security_deposit_vnd = 0
    elif sec_mode == SecurityDepositMode.FIXED:
        security_deposit_vnd = int(policy.security_deposit_fixed_vnd or 0)
    else:
        sec_pct = Decimal(policy.security_deposit_percent or Decimal("0"))
        security_deposit_vnd = _round_vnd(
            Decimal(total_asset_value_vnd) * sec_pct / Decimal("100")
        )

    total_due_before_handover_vnd = (
        reservation_deposit_vnd + rental_prepayment_vnd + security_deposit_vnd
    )

    return QuotePaymentBreakdown(
        currency="VND",
        rental_charge_vnd=rental_charge_vnd,
        reservation_deposit_vnd=reservation_deposit_vnd,
        rental_prepayment_vnd=rental_prepayment_vnd,
        remaining_rental_balance_vnd=remaining_rental_balance_vnd,
        refundable_security_deposit_vnd=security_deposit_vnd,
        total_due_before_handover_vnd=total_due_before_handover_vnd,
    )


def build_policy_snapshot_dict(version: RentalPolicyVersion) -> dict[str, object]:
    """Serialize immutable snapshot of a published policy version for historical orders."""
    return {
        "policyVersionId": str(version.id),
        "versionNumber": version.version_number,
        "title": version.title,
        "pricingMode": version.pricing_mode,
        "durationRoundingRule": version.duration_rounding_rule,
        "sessionDurationHours": version.session_duration_hours,
        "studioTimezone": version.studio_timezone,
        "reservationDepositMode": version.reservation_deposit_mode,
        "reservationDepositFixedVnd": version.reservation_deposit_fixed_vnd,
        "reservationDepositPercent": (
            str(version.reservation_deposit_percent)
            if version.reservation_deposit_percent is not None
            else None
        ),
        "securityDepositMode": version.security_deposit_mode,
        "securityDepositFixedVnd": version.security_deposit_fixed_vnd,
        "securityDepositPercent": (
            str(version.security_deposit_percent)
            if version.security_deposit_percent is not None
            else None
        ),
        "rentalPrepaymentMode": version.rental_prepayment_mode,
        "rentalPrepaymentPercent": (
            str(version.rental_prepayment_percent)
            if version.rental_prepayment_percent is not None
            else None
        ),
        "cancellationHandlingMode": version.cancellation_handling_mode,
        "cancellationPolicySummary": version.cancellation_policy_summary,
        "lateReturnHandlingMode": version.late_return_handling_mode,
        "lateReturnGraceMinutes": version.late_return_grace_minutes,
        "lateReturnPolicySummary": version.late_return_policy_summary,
        "damageHandlingMode": version.damage_handling_mode,
        "damagePolicySummary": version.damage_policy_summary,
    }


def _get_or_create_default_policy(
    db: Session,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
) -> RentalPolicy:
    policy = db.execute(
        select(RentalPolicy).where(
            RentalPolicy.tenant_id == tenant_id,
            RentalPolicy.code == "default",
        )
    ).scalar_one_or_none()
    if policy is None:
        policy = RentalPolicy(
            id=uuid4(),
            tenant_id=tenant_id,
            code="default",
            name="Default Studio Rental Policy",
            created_by_user_id=actor_user_id,
        )
        db.add(policy)
        db.flush()
    return policy


def get_current_published_policy(
    db: Session,
    *,
    tenant_id: UUID,
) -> RentalPolicyVersion | None:
    return db.execute(
        select(RentalPolicyVersion).where(
            RentalPolicyVersion.tenant_id == tenant_id,
            RentalPolicyVersion.status == RentalPolicyVersionStatus.PUBLISHED.value,
        )
    ).scalar_one_or_none()


def list_policy_versions(
    db: Session,
    ctx: TenantContext,
) -> list[RentalPolicyVersion]:
    return list(
        db.execute(
            select(RentalPolicyVersion)
            .where(RentalPolicyVersion.tenant_id == ctx.tenant_id)
            .order_by(
                RentalPolicyVersion.version_number.desc(),
                RentalPolicyVersion.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )


def create_policy_draft(
    db: Session,
    ctx: TenantContext,
    payload: CreateRentalPolicyDraftRequest,
) -> RentalPolicyVersion:
    ctx.require(PermissionCode.RENTAL_POLICY_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    policy = _get_or_create_default_policy(
        db, tenant_id=ctx.tenant_id, actor_user_id=ctx.user_id
    )
    max_version = int(
        db.execute(
            select(func.coalesce(func.max(RentalPolicyVersion.version_number), 0)).where(
                RentalPolicyVersion.tenant_id == ctx.tenant_id,
                RentalPolicyVersion.policy_id == policy.id,
            )
        ).scalar_one()
    )

    version = RentalPolicyVersion(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        policy_id=policy.id,
        version_number=max_version + 1,
        status=RentalPolicyVersionStatus.DRAFT.value,
        title=payload.title.strip(),
        pricing_mode=payload.pricing_mode.value,
        duration_rounding_rule=payload.duration_rounding_rule.value,
        session_duration_hours=payload.session_duration_hours,
        studio_timezone=payload.studio_timezone,
        reservation_deposit_mode=payload.reservation_deposit_mode.value,
        reservation_deposit_fixed_vnd=(
            payload.reservation_deposit_fixed_vnd
            if payload.reservation_deposit_mode == ReservationDepositMode.FIXED
            else None
        ),
        reservation_deposit_percent=(
            payload.reservation_deposit_percent
            if payload.reservation_deposit_mode == ReservationDepositMode.PERCENTAGE
            else None
        ),
        security_deposit_mode=payload.security_deposit_mode.value,
        security_deposit_fixed_vnd=(
            payload.security_deposit_fixed_vnd
            if payload.security_deposit_mode == SecurityDepositMode.FIXED
            else None
        ),
        security_deposit_percent=(
            payload.security_deposit_percent
            if payload.security_deposit_mode == SecurityDepositMode.PERCENTAGE_ASSET_VALUE
            else None
        ),
        rental_prepayment_mode=payload.rental_prepayment_mode.value,
        rental_prepayment_percent=(
            payload.rental_prepayment_percent
            if payload.rental_prepayment_mode == RentalPrepaymentMode.PERCENTAGE
            else None
        ),
        cancellation_handling_mode=payload.cancellation_handling_mode.value,
        cancellation_policy_summary=payload.cancellation_policy_summary.strip(),
        late_return_handling_mode=payload.late_return_handling_mode.value,
        late_return_grace_minutes=payload.late_return_grace_minutes,
        late_return_policy_summary=payload.late_return_policy_summary.strip(),
        damage_handling_mode=payload.damage_handling_mode.value,
        damage_policy_summary=payload.damage_policy_summary.strip(),
        created_by_user_id=ctx.user_id,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def update_policy_draft(
    db: Session,
    ctx: TenantContext,
    version_id: UUID,
    payload: UpdateRentalPolicyDraftRequest,
) -> RentalPolicyVersion:
    """Edit a draft policy version; published and retired versions are strictly immutable."""
    ctx.require(PermissionCode.RENTAL_POLICY_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    version = db.execute(
        select(RentalPolicyVersion)
        .where(
            RentalPolicyVersion.id == version_id,
            RentalPolicyVersion.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise ResourceNotFoundError("Rental policy version was not found for this studio.")
    if version.status != RentalPolicyVersionStatus.DRAFT.value:
        raise InvalidStateTransitionError(
            "Published or retired rental policy versions are immutable; create a new draft."
        )

    fields_set = payload.model_fields_set
    new_pricing = (
        payload.pricing_mode
        if "pricing_mode" in fields_set and payload.pricing_mode is not None
        else RentalPricingMode(version.pricing_mode)
    )
    new_rounding = (
        payload.duration_rounding_rule
        if "duration_rounding_rule" in fields_set and payload.duration_rounding_rule is not None
        else DurationRoundingRule(version.duration_rounding_rule)
    )
    new_res_mode = (
        payload.reservation_deposit_mode
        if "reservation_deposit_mode" in fields_set and payload.reservation_deposit_mode is not None
        else ReservationDepositMode(version.reservation_deposit_mode)
    )
    new_res_fixed = (
        payload.reservation_deposit_fixed_vnd
        if "reservation_deposit_fixed_vnd" in fields_set
        else version.reservation_deposit_fixed_vnd
    )
    new_res_pct = (
        payload.reservation_deposit_percent
        if "reservation_deposit_percent" in fields_set
        else version.reservation_deposit_percent
    )
    new_sec_mode = (
        payload.security_deposit_mode
        if "security_deposit_mode" in fields_set and payload.security_deposit_mode is not None
        else SecurityDepositMode(version.security_deposit_mode)
    )
    new_sec_fixed = (
        payload.security_deposit_fixed_vnd
        if "security_deposit_fixed_vnd" in fields_set
        else version.security_deposit_fixed_vnd
    )
    new_sec_pct = (
        payload.security_deposit_percent
        if "security_deposit_percent" in fields_set
        else version.security_deposit_percent
    )
    new_prep_mode = (
        payload.rental_prepayment_mode
        if "rental_prepayment_mode" in fields_set and payload.rental_prepayment_mode is not None
        else RentalPrepaymentMode(version.rental_prepayment_mode)
    )
    new_prep_pct = (
        payload.rental_prepayment_percent
        if "rental_prepayment_percent" in fields_set
        else version.rental_prepayment_percent
    )

    try:
        _validate_policy_coherence(
            pricing_mode=new_pricing,
            duration_rounding_rule=new_rounding,
            reservation_deposit_mode=new_res_mode,
            reservation_deposit_fixed_vnd=new_res_fixed,
            reservation_deposit_percent=new_res_pct,
            security_deposit_mode=new_sec_mode,
            security_deposit_fixed_vnd=new_sec_fixed,
            security_deposit_percent=new_sec_pct,
            rental_prepayment_mode=new_prep_mode,
            rental_prepayment_percent=new_prep_pct,
        )
    except ValueError as exc:
        raise PolicyValidationError(str(exc)) from None

    if "title" in fields_set and payload.title is not None:
        version.title = payload.title.strip()
    version.pricing_mode = new_pricing.value
    version.duration_rounding_rule = new_rounding.value
    if "session_duration_hours" in fields_set and payload.session_duration_hours is not None:
        version.session_duration_hours = payload.session_duration_hours
    if "studio_timezone" in fields_set and payload.studio_timezone is not None:
        version.studio_timezone = payload.studio_timezone

    version.reservation_deposit_mode = new_res_mode.value
    version.reservation_deposit_fixed_vnd = (
        new_res_fixed if new_res_mode == ReservationDepositMode.FIXED else None
    )
    version.reservation_deposit_percent = (
        new_res_pct if new_res_mode == ReservationDepositMode.PERCENTAGE else None
    )

    version.security_deposit_mode = new_sec_mode.value
    version.security_deposit_fixed_vnd = (
        new_sec_fixed if new_sec_mode == SecurityDepositMode.FIXED else None
    )
    version.security_deposit_percent = (
        new_sec_pct if new_sec_mode == SecurityDepositMode.PERCENTAGE_ASSET_VALUE else None
    )

    version.rental_prepayment_mode = new_prep_mode.value
    version.rental_prepayment_percent = (
        new_prep_pct if new_prep_mode == RentalPrepaymentMode.PERCENTAGE else None
    )

    if (
        "cancellation_handling_mode" in fields_set
        and payload.cancellation_handling_mode is not None
    ):
        version.cancellation_handling_mode = CancellationHandlingMode(
            payload.cancellation_handling_mode
        ).value
    if (
        "cancellation_policy_summary" in fields_set
        and payload.cancellation_policy_summary is not None
    ):
        version.cancellation_policy_summary = payload.cancellation_policy_summary.strip()
    if "late_return_handling_mode" in fields_set and payload.late_return_handling_mode is not None:
        version.late_return_handling_mode = LateReturnHandlingMode(
            payload.late_return_handling_mode
        ).value
    if "late_return_grace_minutes" in fields_set and payload.late_return_grace_minutes is not None:
        version.late_return_grace_minutes = payload.late_return_grace_minutes
    if (
        "late_return_policy_summary" in fields_set
        and payload.late_return_policy_summary is not None
    ):
        version.late_return_policy_summary = payload.late_return_policy_summary.strip()
    if "damage_handling_mode" in fields_set and payload.damage_handling_mode is not None:
        version.damage_handling_mode = DamageHandlingMode(payload.damage_handling_mode).value
    if "damage_policy_summary" in fields_set and payload.damage_policy_summary is not None:
        version.damage_policy_summary = payload.damage_policy_summary.strip()

    version.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(version)
    return version


def publish_policy_draft(
    db: Session,
    ctx: TenantContext,
    version_id: UUID,
) -> RentalPolicyVersion:
    """Atomically retire any previous published version and publish this draft.

    Publishing NEVER enables RENTAL_CONFIRMATION_POLICY_APPROVED, NEVER reserves inventory,
    and NEVER alters historical order snapshots.
    """
    ctx.require(PermissionCode.RENTAL_POLICY_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    version = db.execute(
        select(RentalPolicyVersion)
        .where(
            RentalPolicyVersion.id == version_id,
            RentalPolicyVersion.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if version is None:
        raise ResourceNotFoundError("Rental policy version was not found for this studio.")
    if version.status != RentalPolicyVersionStatus.DRAFT.value:
        raise InvalidStateTransitionError(
            f"Only draft policy versions can be published (current status: '{version.status}')."
        )

    now = datetime.now(UTC)
    previous_published = db.execute(
        select(RentalPolicyVersion)
        .where(
            RentalPolicyVersion.tenant_id == ctx.tenant_id,
            RentalPolicyVersion.status == RentalPolicyVersionStatus.PUBLISHED.value,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if previous_published is not None:
        previous_published.status = RentalPolicyVersionStatus.RETIRED.value
        previous_published.retired_at = now
        previous_published.updated_at = now
        db.flush()

    version.status = RentalPolicyVersionStatus.PUBLISHED.value
    version.published_by_user_id = ctx.user_id
    version.published_at = now
    version.updated_at = now

    db.commit()
    db.refresh(version)
    return version


def preview_rental_quote(
    db: Session,
    ctx: TenantContext,
    payload: QuotePreviewRequest,
) -> QuotePreviewResponse:
    """Strictly read-only, non-financial exact-VND quote preview.

    Creates ZERO database writes, ZERO financial movements, and ZERO reservations.
    """
    draft_order: RentalOrder | None = None
    items = list(payload.items)
    starts_at = payload.starts_at
    ends_at = payload.ends_at

    if payload.draft_order_id is not None:
        draft_order = db.execute(
            select(RentalOrder).where(
                RentalOrder.id == payload.draft_order_id,
                RentalOrder.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if draft_order is None:
            raise ResourceNotFoundError("Draft rental order was not found for this studio.")
        starts_at = starts_at or draft_order.starts_at
        ends_at = ends_at or draft_order.ends_at
        if not items:
            order_items = list(
                db.execute(
                    select(RentalOrderItem).where(
                        RentalOrderItem.tenant_id == ctx.tenant_id,
                        RentalOrderItem.order_id == draft_order.id,
                        RentalOrderItem.status != RentalOrderItemStatus.CANCELLED.value,
                    )
                )
                .scalars()
                .all()
            )
            items = [
                QuoteLineInput(
                    label=f"Asset {str(oi.asset_id)[:8]}",
                    unitRateVnd=_round_vnd(oi.unit_price_snapshot_amount or Decimal("0")),
                    assetDeclaredValueVnd=0,
                    quantity=1,
                )
                for oi in order_items
            ]

    if starts_at is None or ends_at is None:
        raise PolicyValidationError(
            "startsAt and endsAt (or a valid draftOrderId) are required for quote preview."
        )

    # Resolve policy version (explicit ID -> draft order's bound policy -> current published policy)
    target_version_id = payload.policy_version_id or (
        draft_order.policy_version_id if draft_order is not None else None
    )
    if target_version_id is not None:
        policy = db.execute(
            select(RentalPolicyVersion).where(
                RentalPolicyVersion.id == target_version_id,
                RentalPolicyVersion.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if policy is None:
            raise ResourceNotFoundError("Selected rental policy version was not found.")
    else:
        policy = get_current_published_policy(db, tenant_id=ctx.tenant_id)
        if policy is None:
            raise ResourceNotFoundError(
                "No published rental policy exists for this studio yet. "
                "Specify a policyVersionId or publish a policy first."
            )

    billable_units = calculate_billable_units(
        starts_at=starts_at,
        ends_at=ends_at,
        duration_rounding_rule=DurationRoundingRule(policy.duration_rounding_rule),
        session_duration_hours=policy.session_duration_hours,
        studio_timezone=policy.studio_timezone,
    )
    breakdown = calculate_policy_quote_breakdown(
        policy=policy,
        billable_units=billable_units,
        items=items,
    )

    return QuotePreviewResponse(
        tenant_id=ctx.tenant_id,
        policy_version_id=policy.id,
        policy_version_number=policy.version_number,
        policy_status=RentalPolicyVersionStatus(policy.status),
        draft_order_id=draft_order.id if draft_order is not None else None,
        starts_at=starts_at,
        ends_at=ends_at,
        pricing_mode=RentalPricingMode(policy.pricing_mode),
        duration_rounding_rule=DurationRoundingRule(policy.duration_rounding_rule),
        billable_units=billable_units,
        breakdown=breakdown,
        cancellation_policy_summary=policy.cancellation_policy_summary,
        late_return_policy_summary=policy.late_return_policy_summary,
        damage_policy_summary=policy.damage_policy_summary,
        is_non_financial_preview=True,
        financial_movement_created=False,
        is_contract_accepted=False,
    )
