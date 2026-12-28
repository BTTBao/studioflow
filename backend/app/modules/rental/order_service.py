from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    AssetNotFoundError,
    InvalidReservationRangeError,
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    OrderNotEditableError,
    PolicyNotApprovedError,
    ReservationConflictError,
    ResourceConflictError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import Customer
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import (
    AssetReservation,
    RentalAsset,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderStatus,
    ReservationStatus,
)
from app.modules.rental.order_schemas import (
    AddDraftOrderItemRequest,
    CreateDraftOrderRequest,
    UpdateDraftOrderItemRequest,
    UpdateDraftOrderRequest,
)
from app.modules.rental.policy_service import (
    build_policy_snapshot_dict,
    get_current_published_policy,
)
from app.modules.tenancy.context import TenantContext

PG_EXCLUSION_VIOLATION = "23P01"
PG_FOREIGN_KEY_VIOLATION = "23503"
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"

# Valid transitions (no pending_hold; no partial handover; partial return supported)
VALID_ORDER_TRANSITIONS: dict[RentalOrderStatus, frozenset[RentalOrderStatus]] = {
    RentalOrderStatus.DRAFT: frozenset(
        {RentalOrderStatus.CONFIRMED, RentalOrderStatus.CANCELLED}
    ),
    RentalOrderStatus.CONFIRMED: frozenset(
        {RentalOrderStatus.CHECKED_OUT, RentalOrderStatus.CANCELLED}
    ),
    RentalOrderStatus.CHECKED_OUT: frozenset(
        {RentalOrderStatus.PARTIALLY_RETURNED, RentalOrderStatus.RETURNED}
    ),
    RentalOrderStatus.PARTIALLY_RETURNED: frozenset({RentalOrderStatus.RETURNED}),
    RentalOrderStatus.RETURNED: frozenset(),
    RentalOrderStatus.CANCELLED: frozenset(),
}


def validate_order_status_transition(
    current_status: RentalOrderStatus,
    target_status: RentalOrderStatus,
) -> None:
    allowed = VALID_ORDER_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise InvalidStateTransitionError(
            f"Transition from '{current_status.value}' to '{target_status.value}' is not allowed."
        )


def _fetch_order_items(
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
            )
            .order_by(RentalOrderItem.created_at)
        )
        .scalars()
        .all()
    )


def _bump_draft_order_version(
    db: Session,
    *,
    tenant_id: UUID,
    order_id: UUID,
    expected_version: int,
    extra_values: dict[str, object] | None = None,
) -> RentalOrder:
    """Atomically verify draft status + expected version and bump version += 1."""
    values: dict[str, object] = {
        "version": RentalOrder.version + 1,
        "updated_at": datetime.now(UTC),
    }
    if extra_values:
        values.update(extra_values)

    updated_id = db.execute(
        update(RentalOrder)
        .where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == tenant_id,
            RentalOrder.status == RentalOrderStatus.DRAFT.value,
            RentalOrder.version == expected_version,
        )
        .values(**values)
        .returning(RentalOrder.id)
    ).scalar_one_or_none()

    if updated_id is None:
        db.rollback()
        existing = db.execute(
            select(RentalOrder.status, RentalOrder.version).where(
                RentalOrder.id == order_id,
                RentalOrder.tenant_id == tenant_id,
            )
        ).first()
        if existing is None:
            raise ResourceNotFoundError("Rental order was not found for the specified tenant.")
        if existing.status != RentalOrderStatus.DRAFT.value:
            raise OrderNotEditableError()
        raise OptimisticConcurrencyError()

    order = db.execute(
        select(RentalOrder).where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == tenant_id,
        )
    ).scalar_one()
    return order


def list_orders(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    status_filter: RentalOrderStatus | None = None,
    customer_id: UUID | None = None,
) -> tuple[list[tuple[RentalOrder, list[RentalOrderItem]]], int]:
    ctx.require(PermissionCode.RENTAL_ORDER_READ)
    base_stmt = select(RentalOrder).where(RentalOrder.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(RentalOrder.id)).where(
        RentalOrder.tenant_id == ctx.tenant_id
    )
    if status_filter is not None:
        base_stmt = base_stmt.where(RentalOrder.status == status_filter.value)
        count_stmt = count_stmt.where(RentalOrder.status == status_filter.value)
    if customer_id is not None:
        base_stmt = base_stmt.where(RentalOrder.customer_id == customer_id)
        count_stmt = count_stmt.where(RentalOrder.customer_id == customer_id)

    total = int(db.execute(count_stmt).scalar_one())
    orders = list(
        db.execute(base_stmt.order_by(RentalOrder.created_at.desc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    if not orders:
        return [], total

    order_ids = [o.id for o in orders]
    all_items = list(
        db.execute(
            select(RentalOrderItem)
            .where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.order_id.in_(order_ids),
            )
            .order_by(RentalOrderItem.created_at)
        )
        .scalars()
        .all()
    )
    items_by_order: dict[UUID, list[RentalOrderItem]] = {oid: [] for oid in order_ids}
    for item in all_items:
        items_by_order[item.order_id].append(item)

    return [(order, items_by_order[order.id]) for order in orders], total


def get_order_detail(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    ctx.require(PermissionCode.RENTAL_ORDER_READ)
    order = db.execute(
        select(RentalOrder).where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for the specified tenant.")
    items = _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)
    return order, items


def create_draft_order(
    db: Session,
    ctx: TenantContext,
    payload: CreateDraftOrderRequest,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Create a rental order in draft status. Draft orders NEVER reserve inventory."""
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    customer_exists = db.execute(
        select(Customer.id).where(
            Customer.id == payload.customer_id,
            Customer.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if customer_exists is None:
        raise ResourceNotFoundError("Customer was not found for the specified tenant.")

    published_policy = get_current_published_policy(db, tenant_id=ctx.tenant_id)
    order = RentalOrder(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        order_code=payload.order_code.strip(),
        status=RentalOrderStatus.DRAFT.value,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        notes=payload.notes,
        policy_version_id=published_policy.id if published_policy is not None else None,
        policy_snapshot_json=(
            build_policy_snapshot_dict(published_policy) if published_policy is not None else None
        ),
        version=1,
        created_by_user_id=ctx.user_id,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise ResourceConflictError(
                "A rental order with this order code already exists for this tenant."
            ) from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise ResourceNotFoundError(
                "Customer was not found for the specified tenant."
            ) from None
        if sqlstate == PG_CHECK_VIOLATION:
            raise InvalidReservationRangeError() from None
        raise
    db.refresh(order)
    return order, []


def create_draft_order_with_items_in_transaction(
    db: Session,
    ctx: TenantContext,
    *,
    customer_id: UUID,
    order_code: str,
    starts_at: datetime,
    ends_at: datetime,
    asset_ids: list[UUID],
    notes: str | None = None,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Atomically create a DressRent DRAFT order with manually chosen draft asset items.

    Caller owns the outer DB commit. NEVER creates AssetReservations, confirms orders,
    or posts financial ledger entries.
    """
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    if ends_at <= starts_at:
        raise InvalidReservationRangeError()

    customer_exists = db.execute(
        select(Customer.id).where(
            Customer.id == customer_id,
            Customer.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if customer_exists is None:
        raise ResourceNotFoundError("Customer was not found for the specified tenant.")

    dedup_asset_ids: list[UUID] = []
    seen_assets: set[UUID] = set()
    for aid in asset_ids:
        if aid not in seen_assets:
            seen_assets.add(aid)
            dedup_asset_ids.append(aid)

    if dedup_asset_ids:
        found = list(
            db.scalars(
                select(RentalAsset).where(
                    RentalAsset.tenant_id == ctx.tenant_id,
                    RentalAsset.id.in_(dedup_asset_ids),
                )
            )
        )
        by_id = {a.id: a for a in found}
        if len(by_id) != len(dedup_asset_ids):
            raise AssetNotFoundError()
        for aid in dedup_asset_ids:
            if by_id[aid].lifecycle_status in ("damaged", "lost", "retired"):
                raise InvalidStateTransitionError(
                    f"Asset '{by_id[aid].asset_code}' is '{by_id[aid].lifecycle_status}' "
                    "and cannot be added to a draft order."
                )

    published_policy = get_current_published_policy(db, tenant_id=ctx.tenant_id)
    order = RentalOrder(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=customer_id,
        order_code=order_code.strip(),
        status=RentalOrderStatus.DRAFT.value,
        starts_at=starts_at,
        ends_at=ends_at,
        notes=notes,
        policy_version_id=published_policy.id if published_policy is not None else None,
        policy_snapshot_json=(
            build_policy_snapshot_dict(published_policy) if published_policy is not None else None
        ),
        version=1,
        created_by_user_id=ctx.user_id,
    )
    db.add(order)
    db.flush()

    created_items: list[RentalOrderItem] = []
    for aid in dedup_asset_ids:
        item = RentalOrderItem(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            order_id=order.id,
            asset_id=aid,
            starts_at=starts_at,
            ends_at=ends_at,
            status=RentalOrderItemStatus.DRAFT.value,
            unit_price_snapshot_amount=None,
            price_snapshot_currency="VND",
        )
        db.add(item)
        created_items.append(item)

    db.flush()
    return order, created_items


def update_draft_order(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    payload: UpdateDraftOrderRequest,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Edit draft order dates/notes using optimistic concurrency control."""
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    existing = db.execute(
        select(RentalOrder).where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        raise ResourceNotFoundError("Rental order was not found for the specified tenant.")
    if existing.status != RentalOrderStatus.DRAFT.value:
        raise OrderNotEditableError()

    new_starts = payload.starts_at if payload.starts_at is not None else existing.starts_at
    new_ends = payload.ends_at if payload.ends_at is not None else existing.ends_at
    if new_ends <= new_starts:
        raise InvalidReservationRangeError()

    extra: dict[str, object] = {
        "starts_at": new_starts,
        "ends_at": new_ends,
    }
    if "notes" in payload.model_fields_set:
        extra["notes"] = payload.notes

    order = _bump_draft_order_version(
        db,
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        expected_version=payload.expected_version,
        extra_values=extra,
    )
    db.commit()
    db.refresh(order)
    return order, _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)


def add_draft_order_item(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    payload: AddDraftOrderItemRequest,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Add an asset line item to a draft order without reserving inventory."""
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    asset_exists = db.execute(
        select(RentalAsset.id).where(
            RentalAsset.id == payload.asset_id,
            RentalAsset.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if asset_exists is None:
        raise AssetNotFoundError()

    order = _bump_draft_order_version(
        db,
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        expected_version=payload.expected_version,
    )
    item_starts = payload.starts_at or order.starts_at
    item_ends = payload.ends_at or order.ends_at
    if item_ends <= item_starts:
        db.rollback()
        raise InvalidReservationRangeError()

    item = RentalOrderItem(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        order_id=order.id,
        asset_id=payload.asset_id,
        starts_at=item_starts,
        ends_at=item_ends,
        status=RentalOrderItemStatus.DRAFT.value,
        unit_price_snapshot_amount=payload.unit_price_snapshot_amount,
        price_snapshot_currency=payload.price_snapshot_currency.upper(),
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise ResourceConflictError(
                "This asset is already an active item on this rental order."
            ) from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise AssetNotFoundError() from None
        if sqlstate == PG_CHECK_VIOLATION:
            raise InvalidReservationRangeError() from None
        raise
    db.refresh(order)
    return order, _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)


def update_draft_order_item(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    item_id: UUID,
    payload: UpdateDraftOrderItemRequest,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Edit dates, asset, price snapshot, or cancel an item on a draft order."""
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    if payload.status is not None and payload.status not in (
        RentalOrderItemStatus.DRAFT,
        RentalOrderItemStatus.CANCELLED,
    ):
        raise InvalidStateTransitionError(
            "Draft order items may only have status 'draft' or 'cancelled'."
        )

    if payload.asset_id is not None:
        asset_exists = db.execute(
            select(RentalAsset.id).where(
                RentalAsset.id == payload.asset_id,
                RentalAsset.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if asset_exists is None:
            raise AssetNotFoundError()

    order = _bump_draft_order_version(
        db,
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        expected_version=payload.expected_version,
    )
    item = db.execute(
        select(RentalOrderItem).where(
            RentalOrderItem.id == item_id,
            RentalOrderItem.order_id == order_id,
            RentalOrderItem.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if item is None:
        db.rollback()
        raise ResourceNotFoundError("Rental order item was not found for this order.")

    new_starts = payload.starts_at if payload.starts_at is not None else item.starts_at
    new_ends = payload.ends_at if payload.ends_at is not None else item.ends_at
    if new_ends <= new_starts:
        db.rollback()
        raise InvalidReservationRangeError()

    if payload.asset_id is not None:
        item.asset_id = payload.asset_id
    item.starts_at = new_starts
    item.ends_at = new_ends
    if payload.status is not None:
        item.status = payload.status.value
    if "unit_price_snapshot_amount" in payload.model_fields_set:
        item.unit_price_snapshot_amount = payload.unit_price_snapshot_amount
    if payload.price_snapshot_currency is not None:
        item.price_snapshot_currency = payload.price_snapshot_currency.upper()
    item.updated_at = datetime.now(UTC)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise ResourceConflictError(
                "This asset is already an active item on this rental order."
            ) from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise AssetNotFoundError() from None
        raise
    db.refresh(order)
    return order, _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)


def remove_draft_order_item(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    item_id: UUID,
    *,
    expected_version: int,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Remove an item from a draft order with optimistic concurrency protection."""
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)
    order = _bump_draft_order_version(
        db,
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        expected_version=expected_version,
    )
    item = db.execute(
        select(RentalOrderItem).where(
            RentalOrderItem.id == item_id,
            RentalOrderItem.order_id == order_id,
            RentalOrderItem.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if item is None:
        db.rollback()
        raise ResourceNotFoundError("Rental order item was not found for this order.")

    db.delete(item)
    db.commit()
    db.refresh(order)
    return order, _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)


def confirm_order_with_policy_gate(
    db: Session,
    ctx: TenantContext,
    settings: Settings,
    order_id: UUID,
    *,
    expected_version: int,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Public confirmation entry point protected by the explicit business-policy gate."""
    ctx.require(PermissionCode.RENTAL_ORDER_CONFIRM)
    if not settings.rental_confirmation_policy_approved:
        raise PolicyNotApprovedError()
    return reserve_order_items_technical(
        db=db,
        ctx=ctx,
        order_id=order_id,
        expected_version=expected_version,
    )


def reserve_order_items_technical(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    *,
    expected_version: int,
) -> tuple[RentalOrder, list[RentalOrderItem]]:
    """Technical atomic reservation service for order confirmation.

    Reserves all active (non-cancelled) order items in a single PostgreSQL transaction
    using the proven excl_asset_reservations_no_overlap constraint. If any item conflicts
    (SQLSTATE 23P01), the entire transaction rolls back cleanly with zero partial holds.
    """
    ctx.require(PermissionCode.RENTAL_ORDER_CONFIRM)
    order = _bump_draft_order_version(
        db,
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        expected_version=expected_version,
        extra_values={"status": RentalOrderStatus.CONFIRMED.value},
    )
    items = _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)
    active_items = [i for i in items if i.status != RentalOrderItemStatus.CANCELLED.value]
    if not active_items:
        db.rollback()
        raise InvalidStateTransitionError("Cannot confirm an order with no active items.")

    now = datetime.now(UTC)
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

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_EXCLUSION_VIOLATION:
            raise ReservationConflictError() from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise AssetNotFoundError() from None
        if sqlstate == PG_CHECK_VIOLATION:
            raise InvalidReservationRangeError() from None
        raise

    db.refresh(order)
    return order, _fetch_order_items(db, tenant_id=ctx.tenant_id, order_id=order.id)
