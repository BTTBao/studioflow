import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    AssetNotFoundError,
    AssetUnavailableError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    OrderNotEditableError,
    PolicyNotApprovedError,
    ReservationConflictError,
    ResourceNotFoundError,
    StaleQuoteError,
    extract_pg_sqlstate,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import (
    AssetConditionGrade,
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    RentalAsset,
    RentalCommandIdempotency,
    RentalIncident,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderStatus,
    ReservationStatus,
)
from app.modules.rental.order_schemas import (
    ConfirmationEligibilityResponse,
    RentalOrderItemResponse,
    RentalOrderResponse,
)
from app.modules.rental.quote_service import get_valid_accepted_quote_for_order
from app.modules.tenancy.context import TenantContext

PG_EXCLUSION_VIOLATION = "23P01"
PG_UNIQUE_VIOLATION = "23505"

_BLOCKING_INCIDENT_TYPES = (
    IncidentType.DAMAGE.value,
    IncidentType.LOST_ASSET.value,
    IncidentType.MAINTENANCE_CONFLICT.value,
    IncidentType.LATE_RETURN.value,
)


def compute_command_request_hash(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def lookup_idempotent_result(
    db: Session,
    *,
    tenant_id: UUID,
    command_name: str,
    idempotency_key: str,
    request_hash: str,
) -> dict[str, object] | None:
    record = db.execute(
        select(RentalCommandIdempotency).where(
            RentalCommandIdempotency.tenant_id == tenant_id,
            RentalCommandIdempotency.command_name == command_name,
            RentalCommandIdempotency.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()
    if record is None:
        return None
    if record.request_hash != request_hash:
        raise IdempotencyConflictError()
    return record.response_body_json


def _check_asset_operational_eligibility(
    db: Session,
    *,
    tenant_id: UUID,
    asset: RentalAsset,
    starts_at: datetime,
    ends_at: datetime,
    now: datetime,
) -> list[str]:
    """Check custody, cleaning/maintenance blocks, and unresolved blocking incidents."""
    reasons: list[str] = []
    if asset.custody_status in (
        AssetCustodyStatus.IN_REPAIR.value,
        AssetCustodyStatus.LOST.value,
    ):
        reasons.append(f"ASSET_CUSTODY_UNAVAILABLE:{asset.asset_code}:{asset.custody_status}")
    if asset.lifecycle_status in (
        AssetLifecycleStatus.DAMAGED.value,
        AssetLifecycleStatus.LOST.value,
        AssetLifecycleStatus.RETIRED.value,
    ) or asset.condition_grade == AssetConditionGrade.DAMAGED.value:
        reasons.append(f"ASSET_LIFECYCLE_UNAVAILABLE:{asset.asset_code}:{asset.lifecycle_status}")

    # Overdue customer custody blocks confirming new rentals on this asset
    if asset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value:
        overdue_res = db.execute(
            select(AssetReservation.id)
            .where(
                AssetReservation.tenant_id == tenant_id,
                AssetReservation.asset_id == asset.id,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.ends_at <= now,
            )
            .limit(1)
        ).scalar_one_or_none()
        if overdue_res is not None:
            reasons.append(f"ASSET_OVERDUE_CUSTODY:{asset.asset_code}")

    open_incident = db.execute(
        select(RentalIncident.incident_type)
        .where(
            RentalIncident.tenant_id == tenant_id,
            RentalIncident.asset_id == asset.id,
            RentalIncident.status == IncidentStatus.OPEN.value,
            RentalIncident.incident_type.in_(_BLOCKING_INCIDENT_TYPES),
        )
        .limit(1)
    ).scalar_one_or_none()
    if open_incident is not None:
        reasons.append(f"OPEN_BLOCKING_INCIDENT:{asset.asset_code}:{open_incident}")

    overlapping_block = db.execute(
        select(AssetOperationalBlock.block_type)
        .where(
            AssetOperationalBlock.tenant_id == tenant_id,
            AssetOperationalBlock.asset_id == asset.id,
            AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            AssetOperationalBlock.starts_at < ends_at,
            AssetOperationalBlock.ends_at > starts_at,
        )
        .limit(1)
    ).scalar_one_or_none()
    if overlapping_block is not None:
        reasons.append(f"OPERATIONAL_BLOCK_OVERLAP:{asset.asset_code}:{overlapping_block}")

    return reasons


def get_confirmation_eligibility(
    db: Session,
    ctx: TenantContext,
    settings: Settings,
    order_id: UUID,
) -> ConfirmationEligibilityResponse:
    """Inspect whether a draft order meets all technical & policy confirmation prerequisites."""
    ctx.require(PermissionCode.RENTAL_ORDER_READ)
    now = datetime.now(UTC)
    order = db.execute(
        select(RentalOrder).where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")

    items = list(
        db.execute(
            select(RentalOrderItem).where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.order_id == order.id,
                RentalOrderItem.status != RentalOrderItemStatus.CANCELLED.value,
            )
        )
        .scalars()
        .all()
    )

    blockers: list[str] = []
    if not settings.rental_confirmation_policy_approved:
        blockers.append("PRODUCTION_CONFIRMATION_POLICY_NOT_APPROVED")
    if order.status != RentalOrderStatus.DRAFT.value:
        blockers.append(f"ORDER_STATUS_NOT_DRAFT:{order.status}")
    if not items:
        blockers.append("NO_ACTIVE_ITEMS")

    accepted_pair = (
        get_valid_accepted_quote_for_order(
            db, tenant_id=ctx.tenant_id, order=order, active_items=items, now=now
        )
        if items
        else None
    )
    if accepted_pair is None:
        blockers.append("NO_VALID_ACCEPTED_QUOTE")

    for item in items:
        asset = db.execute(
            select(RentalAsset).where(
                RentalAsset.id == item.asset_id,
                RentalAsset.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if asset is None:
            blockers.append(f"ASSET_NOT_FOUND:{item.asset_id}")
            continue
        blockers.extend(
            _check_asset_operational_eligibility(
                db,
                tenant_id=ctx.tenant_id,
                asset=asset,
                starts_at=item.starts_at,
                ends_at=item.ends_at,
                now=now,
            )
        )
        overlap_res = db.execute(
            select(AssetReservation.id)
            .where(
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.asset_id == asset.id,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.starts_at < item.ends_at,
                AssetReservation.ends_at > item.starts_at,
            )
            .limit(1)
        ).scalar_one_or_none()
        if overlap_res is not None:
            blockers.append(f"RESERVATION_CONFLICT:{asset.asset_code}")

    technical_blockers = [b for b in blockers if b != "PRODUCTION_CONFIRMATION_POLICY_NOT_APPROVED"]
    return ConfirmationEligibilityResponse(
        order_id=order.id,
        production_policy_approved=settings.rental_confirmation_policy_approved,
        sandbox_confirmation_enabled=settings.is_sandbox_confirmation_allowed,
        has_valid_accepted_quote=accepted_pair is not None,
        accepted_quote_id=accepted_pair[0].id if accepted_pair is not None else None,
        eligible_for_sandbox_confirmation=(
            settings.is_sandbox_confirmation_allowed and len(technical_blockers) == 0
        ),
        blockers=blockers,
    )


def _serialize_order_response(
    order: RentalOrder,
    items: list[RentalOrderItem],
) -> dict[str, object]:
    dto = RentalOrderResponse.model_validate(order)
    dto.items = [RentalOrderItemResponse.model_validate(i) for i in items]
    return dto.model_dump(mode="json", by_alias=False)


def confirm_order_sandbox_atomic(
    db: Session,
    ctx: TenantContext,
    settings: Settings,
    order_id: UUID,
    *,
    expected_version: int,
    idempotency_key: str | None = None,
) -> RentalOrderResponse:
    """Atomic multi-asset confirmation engine guarded by the strict sandbox-only gate.

    - Production endpoint (/confirm) ALWAYS requires RENTAL_CONFIRMATION_POLICY_APPROVED=true.
    - Sandbox endpoint (/confirm-sandbox) requires APP_ENV in (development, test) AND
      RENTAL_SANDBOX_CONFIRMATION_ENABLED=true — fails closed in staging/production.
    - Validates non-stale accepted quote, locks all selected assets in deterministic UUID order,
      checks custody/cleaning/maintenance/incidents, inserts all AssetReservations atomically
      under PostgreSQL GiST exclusion constraints, and records idempotency atomically.
    """
    ctx.require(PermissionCode.RENTAL_ORDER_CONFIRM)
    if not settings.is_sandbox_confirmation_allowed:
        raise PolicyNotApprovedError(
            "Sandbox confirmation is disabled. Keep RENTAL_CONFIRMATION_POLICY_APPROVED=false "
            "in production until financial settlement policies are approved."
        )

    cleaned_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    req_hash = compute_command_request_hash(
        {
            "command": "order_confirm",
            "orderId": str(order_id),
            "expectedVersion": expected_version,
        }
    )

    if cleaned_key is not None:
        cached = lookup_idempotent_result(
            db,
            tenant_id=ctx.tenant_id,
            command_name="order_confirm",
            idempotency_key=cleaned_key,
            request_hash=req_hash,
        )
        if cached is not None:
            return RentalOrderResponse.model_validate(cached)

    now = datetime.now(UTC)

    order = db.execute(
        select(RentalOrder)
        .where(RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")
    if order.status != RentalOrderStatus.DRAFT.value:
        raise OrderNotEditableError("Only draft rental orders can be confirmed.")
    if order.version != expected_version:
        raise OptimisticConcurrencyError()

    items = list(
        db.execute(
            select(RentalOrderItem)
            .where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.order_id == order.id,
            )
            .order_by(RentalOrderItem.created_at, RentalOrderItem.id)
        )
        .scalars()
        .all()
    )
    active_items = [i for i in items if i.status != RentalOrderItemStatus.CANCELLED.value]
    if not active_items:
        raise InvalidStateTransitionError("Cannot confirm an order with no active items.")

    # Must have a valid, non-expired, non-stale accepted quote matching this draft version
    accepted_pair = get_valid_accepted_quote_for_order(
        db, tenant_id=ctx.tenant_id, order=order, active_items=active_items, now=now
    )
    if accepted_pair is None:
        raise StaleQuoteError(
            "Order confirmation requires a valid, unexpired, non-stale accepted quote."
        )
    accepted_quote, _acceptance = accepted_pair

    # Lock all selected physical assets in deterministic UUID order to prevent deadlocks
    asset_ids = sorted({i.asset_id for i in active_items})
    locked_assets = list(
        db.execute(
            select(RentalAsset)
            .where(
                RentalAsset.tenant_id == ctx.tenant_id,
                RentalAsset.id.in_(asset_ids),
            )
            .order_by(RentalAsset.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    assets_by_id = {a.id: a for a in locked_assets}
    if len(assets_by_id) != len(asset_ids):
        raise AssetNotFoundError()

    for item in active_items:
        asset = assets_by_id[item.asset_id]
        op_blockers = _check_asset_operational_eligibility(
            db,
            tenant_id=ctx.tenant_id,
            asset=asset,
            starts_at=item.starts_at,
            ends_at=item.ends_at,
            now=now,
        )
        if op_blockers:
            raise AssetUnavailableError(
                f"Asset '{asset.asset_code}' is operationally unavailable: {', '.join(op_blockers)}"
            )

    # Atomic reservation creation under PostgreSQL excl_asset_reservations_no_overlap
    for item in active_items:
        db.add(
            AssetReservation(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                asset_id=item.asset_id,
                order_item_id=item.id,
                starts_at=item.starts_at,
                ends_at=item.ends_at,
                status=ReservationStatus.ACTIVE.value,
            )
        )
        item.status = RentalOrderItemStatus.RESERVED.value
        item.updated_at = now

    order.status = RentalOrderStatus.CONFIRMED.value
    order.confirmed_quote_id = accepted_quote.id
    order.version += 1
    order.updated_at = now

    response_payload = _serialize_order_response(order, items)
    if cleaned_key is not None:
        db.add(
            RentalCommandIdempotency(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                command_name="order_confirm",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
                response_status_code=200,
                response_body_json=response_payload,
                created_by_user_id=ctx.user_id,
            )
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_EXCLUSION_VIOLATION:
            raise ReservationConflictError(
                "One or more selected assets overlap an existing active reservation. "
                "All reservations for this confirmation were rolled back."
            ) from None
        if sqlstate == PG_UNIQUE_VIOLATION and cleaned_key is not None:
            cached = lookup_idempotent_result(
                db,
                tenant_id=ctx.tenant_id,
                command_name="order_confirm",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
            )
            if cached is not None:
                return RentalOrderResponse.model_validate(cached)
            raise IdempotencyConflictError() from None
        raise

    return RentalOrderResponse.model_validate(response_payload)
