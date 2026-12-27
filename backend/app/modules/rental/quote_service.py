import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidStateTransitionError,
    OrderNotEditableError,
    QuoteExpiredError,
    QuoteMismatchError,
    ResourceNotFoundError,
    StaleQuoteError,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import (
    DurationRoundingRule,
    QuoteStatus,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderQuote,
    RentalOrderStatus,
    RentalPolicyVersion,
    RentalPolicyVersionStatus,
    RentalQuoteAcceptance,
)
from app.modules.rental.policy_schemas import QuoteLineInput
from app.modules.rental.policy_service import (
    _round_vnd,
    build_policy_snapshot_dict,
    calculate_billable_units,
    calculate_policy_quote_breakdown,
    get_current_published_policy,
)
from app.modules.rental.quote_schemas import AcceptOrderQuoteRequest, GenerateOrderQuoteRequest
from app.modules.tenancy.context import TenantContext


def compute_order_quote_hash(
    *,
    order: RentalOrder,
    active_items: list[RentalOrderItem],
    policy_version: RentalPolicyVersion,
) -> str:
    """Canonical SHA-256 fingerprint detecting any drift between quote and draft order."""
    canonical = {
        "orderId": str(order.id),
        "orderVersion": order.version,
        "startsAt": order.starts_at.astimezone(UTC).isoformat(),
        "endsAt": order.ends_at.astimezone(UTC).isoformat(),
        "policyVersionId": str(policy_version.id),
        "items": sorted(
            [
                {
                    "id": str(i.id),
                    "assetId": str(i.asset_id),
                    "startsAt": i.starts_at.astimezone(UTC).isoformat(),
                    "endsAt": i.ends_at.astimezone(UTC).isoformat(),
                    "unitPrice": (
                        str(i.unit_price_snapshot_amount)
                        if i.unit_price_snapshot_amount is not None
                        else "0"
                    ),
                    "currency": i.price_snapshot_currency,
                }
                for i in active_items
            ],
            key=lambda x: x["id"],
        ),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_active_order_items(
    db: Session,
    *,
    tenant_id: UUID,
    order_id: UUID,
) -> list[RentalOrderItem]:
    return list(
        db.execute(
            select(RentalOrderItem)
            .where(
                RentalOrderItem.tenant_id == tenant_id,
                RentalOrderItem.order_id == order_id,
                RentalOrderItem.status != RentalOrderItemStatus.CANCELLED.value,
            )
            .order_by(RentalOrderItem.created_at, RentalOrderItem.id)
        )
        .scalars()
        .all()
    )


def generate_order_quote(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    payload: GenerateOrderQuoteRequest,
    *,
    now: datetime | None = None,
) -> RentalOrderQuote:
    """Generate an immutable quote snapshot for a draft order using a published tenant policy.

    - NEVER creates inventory reservations or financial movements.
    - NEVER mutates previously accepted quotes; supersedes prior active quotes.
    """
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    current_time = now or datetime.now(UTC)

    order = db.execute(
        select(RentalOrder)
        .where(RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")
    if order.status != RentalOrderStatus.DRAFT.value:
        raise OrderNotEditableError("Quotes can only be generated for draft rental orders.")

    active_items = _load_active_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)
    if not active_items:
        raise InvalidStateTransitionError(
            "Cannot generate a quote for a draft order with no items."
        )

    if payload.policy_version_id is not None:
        policy = db.execute(
            select(RentalPolicyVersion).where(
                RentalPolicyVersion.id == payload.policy_version_id,
                RentalPolicyVersion.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if policy is None:
            raise ResourceNotFoundError("Selected rental policy version was not found.")
        if policy.status != RentalPolicyVersionStatus.PUBLISHED.value:
            raise InvalidStateTransitionError(
                "Order quotes must use a published rental policy version."
            )
    else:
        policy = get_current_published_policy(db, tenant_id=ctx.tenant_id)
        if policy is None:
            raise InvalidStateTransitionError(
                "No published rental policy exists for this studio. Publish a policy first."
            )

    # Supersede any prior active quotes (never touch previously accepted snapshots!)
    prior_active = list(
        db.execute(
            select(RentalOrderQuote)
            .where(
                RentalOrderQuote.tenant_id == ctx.tenant_id,
                RentalOrderQuote.order_id == order.id,
                RentalOrderQuote.status == QuoteStatus.ACTIVE.value,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for old_q in prior_active:
        old_q.status = QuoteStatus.SUPERSEDED.value

    max_qver = int(
        db.execute(
            select(func.coalesce(func.max(RentalOrderQuote.quote_version), 0)).where(
                RentalOrderQuote.tenant_id == ctx.tenant_id,
                RentalOrderQuote.order_id == order.id,
            )
        ).scalar_one()
    )

    line_inputs: list[QuoteLineInput] = []
    for item in active_items:
        declared_val = max(0, int(payload.asset_declared_values_vnd.get(str(item.asset_id), 0)))
        line_inputs.append(
            QuoteLineInput(
                label=f"Asset {str(item.asset_id)[:8]}",
                unitRateVnd=_round_vnd(item.unit_price_snapshot_amount or Decimal("0")),
                assetDeclaredValueVnd=declared_val,
                quantity=1,
            )
        )

    billable_units = calculate_billable_units(
        starts_at=order.starts_at,
        ends_at=order.ends_at,
        duration_rounding_rule=DurationRoundingRule(policy.duration_rounding_rule),
        session_duration_hours=policy.session_duration_hours,
        studio_timezone=policy.studio_timezone,
    )
    breakdown = calculate_policy_quote_breakdown(
        policy=policy,
        billable_units=billable_units,
        items=line_inputs,
    )
    qhash = compute_order_quote_hash(
        order=order, active_items=active_items, policy_version=policy
    )

    snapshot: dict[str, object] = {
        "orderId": str(order.id),
        "orderCode": order.order_code,
        "orderVersion": order.version,
        "startsAt": order.starts_at.astimezone(UTC).isoformat(),
        "endsAt": order.ends_at.astimezone(UTC).isoformat(),
        "policy": build_policy_snapshot_dict(policy),
        "billableUnits": billable_units,
        "items": [
            {
                "orderItemId": str(i.id),
                "assetId": str(i.asset_id),
                "unitPriceVnd": _round_vnd(i.unit_price_snapshot_amount or Decimal("0")),
                "currency": i.price_snapshot_currency,
            }
            for i in active_items
        ],
        "breakdown": {
            "rentalChargeVnd": breakdown.rental_charge_vnd,
            "reservationDepositVnd": breakdown.reservation_deposit_vnd,
            "rentalPrepaymentVnd": breakdown.rental_prepayment_vnd,
            "remainingRentalBalanceVnd": breakdown.remaining_rental_balance_vnd,
            "refundableSecurityDepositVnd": breakdown.refundable_security_deposit_vnd,
            "totalDueBeforeHandoverVnd": breakdown.total_due_before_handover_vnd,
        },
        "isReservation": False,
        "isProofOfPayment": False,
    }

    quote = RentalOrderQuote(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        order_id=order.id,
        policy_version_id=policy.id,
        quote_version=max_qver + 1,
        order_version_snapshot=order.version,
        quote_hash=qhash,
        status=QuoteStatus.ACTIVE.value,
        expires_at=current_time + timedelta(hours=payload.expires_in_hours),
        billable_units=billable_units,
        rental_charge_vnd=breakdown.rental_charge_vnd,
        reservation_deposit_vnd=breakdown.reservation_deposit_vnd,
        rental_prepayment_vnd=breakdown.rental_prepayment_vnd,
        remaining_rental_balance_vnd=breakdown.remaining_rental_balance_vnd,
        refundable_security_deposit_vnd=breakdown.refundable_security_deposit_vnd,
        total_due_before_handover_vnd=breakdown.total_due_before_handover_vnd,
        quote_snapshot_json=snapshot,
        created_by_user_id=ctx.user_id,
    )
    db.add(quote)
    db.commit()
    db.refresh(quote)
    return quote


def accept_order_quote(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    quote_id: UUID,
    payload: AcceptOrderQuoteRequest,
    *,
    now: datetime | None = None,
) -> tuple[RentalOrderQuote, RentalQuoteAcceptance]:
    """Record customer acceptance of an active, unexpired, non-stale quote.

    - Strictly validates quote matches current draft order version & hash.
    - NEVER treats acceptance as proof of payment or inventory reservation.
    - NEVER modifies an already-accepted quote snapshot in place.
    """
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    current_time = now or datetime.now(UTC)

    order = db.execute(
        select(RentalOrder)
        .where(RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")
    if order.status != RentalOrderStatus.DRAFT.value:
        raise OrderNotEditableError("Quotes can only be accepted while the order is in draft.")

    quote = db.execute(
        select(RentalOrderQuote)
        .where(
            RentalOrderQuote.id == quote_id,
            RentalOrderQuote.order_id == order.id,
            RentalOrderQuote.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if quote is None:
        raise ResourceNotFoundError("Order quote was not found for this studio.")

    if quote.status == QuoteStatus.ACCEPTED.value:
        raise InvalidStateTransitionError("This quote has already been accepted and is immutable.")
    if quote.status == QuoteStatus.EXPIRED.value or quote.expires_at <= current_time:
        quote.status = QuoteStatus.EXPIRED.value
        db.commit()
        raise QuoteExpiredError()
    if quote.status != QuoteStatus.ACTIVE.value:
        raise StaleQuoteError("This quote has been superseded and can no longer be accepted.")

    policy = db.execute(
        select(RentalPolicyVersion).where(
            RentalPolicyVersion.id == quote.policy_version_id,
            RentalPolicyVersion.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if policy is None:
        raise ResourceNotFoundError("Policy version referenced by quote was not found.")

    active_items = _load_active_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)
    current_hash = compute_order_quote_hash(
        order=order, active_items=active_items, policy_version=policy
    )
    if order.version != quote.order_version_snapshot or current_hash != quote.quote_hash:
        quote.status = QuoteStatus.SUPERSEDED.value
        db.commit()
        raise StaleQuoteError()

    if (
        payload.expected_policy_version_id is not None
        and payload.expected_policy_version_id != quote.policy_version_id
    ):
        raise QuoteMismatchError("Accepted policy version ID does not match the active quote.")
    if (
        payload.expected_quote_hash is not None
        and payload.expected_quote_hash != quote.quote_hash
    ):
        raise QuoteMismatchError("Expected quote hash does not match the active quote.")

    quote.status = QuoteStatus.ACCEPTED.value
    order.policy_version_id = policy.id
    order.policy_snapshot_json = build_policy_snapshot_dict(policy)

    acceptance = RentalQuoteAcceptance(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        order_id=order.id,
        quote_id=quote.id,
        accepted_policy_version_id=policy.id,
        accepted_by_customer_name=payload.accepted_by_customer_name.strip(),
        acceptance_method=payload.acceptance_method.value,
        evidence_reference=payload.evidence_reference.strip(),
        recorded_by_user_id=ctx.user_id,
        accepted_at=current_time,
        payment_received_claimed=False,
    )
    db.add(acceptance)
    db.commit()
    db.refresh(quote)
    db.refresh(acceptance)
    return quote, acceptance


def list_order_quotes(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
) -> list[tuple[RentalOrderQuote, RentalQuoteAcceptance | None]]:
    ctx.require(PermissionCode.RENTAL_ORDER_READ)
    order_exists = db.execute(
        select(RentalOrder.id).where(
            RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id
        )
    ).scalar_one_or_none()
    if order_exists is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")

    quotes = list(
        db.execute(
            select(RentalOrderQuote)
            .where(
                RentalOrderQuote.tenant_id == ctx.tenant_id,
                RentalOrderQuote.order_id == order_id,
            )
            .order_by(RentalOrderQuote.quote_version.desc())
        )
        .scalars()
        .all()
    )
    if not quotes:
        return []

    quote_ids = [q.id for q in quotes]
    acceptances = list(
        db.execute(
            select(RentalQuoteAcceptance).where(
                RentalQuoteAcceptance.tenant_id == ctx.tenant_id,
                RentalQuoteAcceptance.quote_id.in_(quote_ids),
            )
        )
        .scalars()
        .all()
    )
    acc_by_quote = {a.quote_id: a for a in acceptances}
    return [(q, acc_by_quote.get(q.id)) for q in quotes]


def get_valid_accepted_quote_for_order(
    db: Session,
    *,
    tenant_id: UUID,
    order: RentalOrder,
    active_items: list[RentalOrderItem],
    now: datetime | None = None,
) -> tuple[RentalOrderQuote, RentalQuoteAcceptance] | None:
    """Return the latest accepted quote if it still strictly matches the current draft order."""
    current_time = now or datetime.now(UTC)
    quote = db.execute(
        select(RentalOrderQuote)
        .where(
            RentalOrderQuote.tenant_id == tenant_id,
            RentalOrderQuote.order_id == order.id,
            RentalOrderQuote.status == QuoteStatus.ACCEPTED.value,
        )
        .order_by(RentalOrderQuote.quote_version.desc())
        .limit(1)
    ).scalar_one_or_none()
    if quote is None:
        return None
    if quote.expires_at <= current_time:
        return None
    policy = db.execute(
        select(RentalPolicyVersion).where(
            RentalPolicyVersion.id == quote.policy_version_id,
            RentalPolicyVersion.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if policy is None:
        return None
    current_hash = compute_order_quote_hash(
        order=order, active_items=active_items, policy_version=policy
    )
    if order.version != quote.order_version_snapshot or current_hash != quote.quote_hash:
        return None
    acceptance = db.execute(
        select(RentalQuoteAcceptance).where(
            RentalQuoteAcceptance.tenant_id == tenant_id,
            RentalQuoteAcceptance.quote_id == quote.id,
        )
    ).scalar_one_or_none()
    if acceptance is None:
        return None
    return quote, acceptance
