from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AssetCodeConflictError,
    AssetInUseError,
    AssetNotFoundError,
    AssetUnavailableError,
    InvalidReservationRangeError,
    InvalidStateTransitionError,
    ReservationConflictError,
    ReservationNotFoundError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import ProductVariant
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
    RentalIncident,
    RentalOrderItem,
    ReservationStatus,
)
from app.modules.rental.schemas import (
    CreateAssetRequest,
    CreateReservationRequest,
    CreateTenantReservationRequest,
    UpdateAssetRequest,
)
from app.modules.tenancy.context import TenantContext

PG_EXCLUSION_VIOLATION = "23P01"
PG_FOREIGN_KEY_VIOLATION = "23503"
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"


def _verify_variant_owned_by_tenant(db: Session, *, tenant_id: UUID, variant_id: UUID) -> None:
    variant_exists = db.execute(
        select(ProductVariant.id).where(
            ProductVariant.id == variant_id,
            ProductVariant.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if variant_exists is None:
        raise ResourceNotFoundError("Product variant was not found for the specified tenant.")


def _insert_active_reservation(
    db: Session,
    *,
    tenant_id: UUID,
    asset_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
) -> AssetReservation:
    if ends_at <= starts_at:
        raise InvalidReservationRangeError()

    owned_asset_id = db.execute(
        select(RentalAsset.id).where(
            RentalAsset.id == asset_id,
            RentalAsset.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()

    if owned_asset_id is None:
        raise AssetNotFoundError()

    reservation = AssetReservation(
        tenant_id=tenant_id,
        asset_id=asset_id,
        starts_at=starts_at,
        ends_at=ends_at,
        status=ReservationStatus.ACTIVE.value,
    )
    db.add(reservation)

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

    db.refresh(reservation)
    return reservation


def create_reservation(
    db: Session,
    payload: CreateReservationRequest,
) -> AssetReservation:
    """Low-level reservation insert used by the Phase 0 test-only spike router."""
    return _insert_active_reservation(
        db=db,
        tenant_id=payload.tenant_id,
        asset_id=payload.asset_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
    )


def list_assets_for_tenant(db: Session, ctx: TenantContext) -> list[RentalAsset]:
    ctx.require(PermissionCode.RENTAL_ASSET_READ)
    return list(
        db.execute(
            select(RentalAsset)
            .where(RentalAsset.tenant_id == ctx.tenant_id)
            .order_by(RentalAsset.asset_code)
        )
        .scalars()
        .all()
    )


def list_assets_paginated_for_tenant(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    variant_id: UUID | None = None,
    lifecycle_status: AssetLifecycleStatus | None = None,
    custody_status: AssetCustodyStatus | None = None,
) -> tuple[list[RentalAsset], int]:
    ctx.require(PermissionCode.RENTAL_ASSET_READ)
    base_stmt = select(RentalAsset).where(RentalAsset.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(RentalAsset.id)).where(RentalAsset.tenant_id == ctx.tenant_id)

    if variant_id is not None:
        base_stmt = base_stmt.where(RentalAsset.variant_id == variant_id)
        count_stmt = count_stmt.where(RentalAsset.variant_id == variant_id)
    if lifecycle_status is not None:
        base_stmt = base_stmt.where(RentalAsset.lifecycle_status == lifecycle_status.value)
        count_stmt = count_stmt.where(RentalAsset.lifecycle_status == lifecycle_status.value)
    if custody_status is not None:
        base_stmt = base_stmt.where(RentalAsset.custody_status == custody_status.value)
        count_stmt = count_stmt.where(RentalAsset.custody_status == custody_status.value)

    total = int(db.execute(count_stmt).scalar_one())
    items = list(
        db.execute(base_stmt.order_by(RentalAsset.asset_code).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return items, total


def get_asset_for_tenant(db: Session, ctx: TenantContext, asset_id: UUID) -> RentalAsset:
    ctx.require(PermissionCode.RENTAL_ASSET_READ)
    asset = db.execute(
        select(RentalAsset).where(
            RentalAsset.id == asset_id,
            RentalAsset.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise AssetNotFoundError()
    return asset


def create_asset_for_tenant(
    db: Session,
    ctx: TenantContext,
    payload: CreateAssetRequest,
) -> RentalAsset:
    ctx.require(PermissionCode.RENTAL_ASSET_WRITE)
    if payload.variant_id is not None:
        _verify_variant_owned_by_tenant(db, tenant_id=ctx.tenant_id, variant_id=payload.variant_id)

    asset = RentalAsset(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        variant_id=payload.variant_id,
        asset_code=payload.asset_code.strip(),
        size_label=payload.size_label.strip() if payload.size_label else None,
        condition_grade=payload.condition_grade.value,
        lifecycle_status=payload.lifecycle_status.value,
        custody_status=AssetCustodyStatus.IN_STUDIO.value,
        notes=payload.notes,
    )
    db.add(asset)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise AssetCodeConflictError() from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise ResourceNotFoundError(
                "Product variant was not found for the specified tenant."
            ) from None
        raise
    db.refresh(asset)
    return asset


def update_asset_for_tenant(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: UpdateAssetRequest,
) -> RentalAsset:
    ctx.require(PermissionCode.RENTAL_ASSET_WRITE)
    asset = db.execute(
        select(RentalAsset).where(
            RentalAsset.id == asset_id,
            RentalAsset.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise AssetNotFoundError()

    if payload.asset_code is not None:
        asset.asset_code = payload.asset_code.strip()
    if "variant_id" in payload.model_fields_set:
        if payload.variant_id is not None:
            _verify_variant_owned_by_tenant(
                db, tenant_id=ctx.tenant_id, variant_id=payload.variant_id
            )
        asset.variant_id = payload.variant_id
    if "size_label" in payload.model_fields_set:
        asset.size_label = payload.size_label.strip() if payload.size_label else None
    if payload.condition_grade is not None:
        asset.condition_grade = payload.condition_grade.value
    if payload.lifecycle_status is not None:
        target_status = payload.lifecycle_status
        if target_status == AssetLifecycleStatus.CHECKED_OUT:
            raise InvalidStateTransitionError(
                "Use the custody handover workflow to transition an asset to checked_out."
            )
        if target_status == AssetLifecycleStatus.AVAILABLE:
            if asset.custody_status != AssetCustodyStatus.IN_STUDIO.value:
                raise AssetUnavailableError(
                    "Cannot mark asset available via metadata update while custody_status is "
                    f"'{asset.custody_status}'."
                )
            if asset.condition_grade == AssetConditionGrade.DAMAGED.value:
                raise AssetUnavailableError(
                    "Cannot mark a damaged asset available via metadata update."
                )
            has_open_blocking = (
                db.execute(
                    select(RentalIncident.id)
                    .where(
                        RentalIncident.tenant_id == ctx.tenant_id,
                        RentalIncident.asset_id == asset.id,
                        RentalIncident.status == IncidentStatus.OPEN.value,
                        RentalIncident.incident_type.in_(
                            (
                                IncidentType.DAMAGE.value,
                                IncidentType.LOST_ASSET.value,
                                IncidentType.MAINTENANCE_CONFLICT.value,
                            )
                        ),
                    )
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            has_active_block = (
                db.execute(
                    select(AssetOperationalBlock.id)
                    .where(
                        AssetOperationalBlock.tenant_id == ctx.tenant_id,
                        AssetOperationalBlock.asset_id == asset.id,
                        AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                    )
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            if has_open_blocking or has_active_block:
                raise AssetUnavailableError(
                    "Cannot mark asset available while active operational blocks or "
                    "open blocking incidents exist."
                )
        if (
            target_status == AssetLifecycleStatus.RETIRED
            and asset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value
        ):
            raise AssetUnavailableError(
                "Cannot retire an asset while it is still with a customer."
            )
        asset.lifecycle_status = target_status.value
    if "notes" in payload.model_fields_set:
        asset.notes = payload.notes
    asset.updated_at = datetime.now(UTC)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise AssetCodeConflictError() from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise ResourceNotFoundError(
                "Product variant was not found for the specified tenant."
            ) from None
        raise
    db.refresh(asset)
    return asset


def delete_asset_for_tenant(db: Session, ctx: TenantContext, asset_id: UUID) -> None:
    """Delete an unreferenced physical asset; refuse deletion if history references exist."""
    ctx.require(PermissionCode.RENTAL_ASSET_WRITE)
    asset = db.execute(
        select(RentalAsset).where(
            RentalAsset.id == asset_id,
            RentalAsset.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise AssetNotFoundError()

    has_reservations = (
        db.execute(
            select(AssetReservation.id)
            .where(
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.asset_id == asset_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )
    has_order_items = (
        db.execute(
            select(RentalOrderItem.id)
            .where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.asset_id == asset_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )
    if has_reservations or has_order_items:
        raise AssetInUseError()

    db.delete(asset)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == PG_FOREIGN_KEY_VIOLATION:
            raise AssetInUseError() from None
        raise


def list_reservations_for_tenant(db: Session, ctx: TenantContext) -> list[AssetReservation]:
    ctx.require(PermissionCode.RENTAL_RESERVATION_READ)
    return list(
        db.execute(
            select(AssetReservation)
            .where(AssetReservation.tenant_id == ctx.tenant_id)
            .order_by(AssetReservation.starts_at)
        )
        .scalars()
        .all()
    )


def get_reservation_for_tenant(
    db: Session,
    ctx: TenantContext,
    reservation_id: UUID,
) -> AssetReservation:
    ctx.require(PermissionCode.RENTAL_RESERVATION_READ)
    reservation = db.execute(
        select(AssetReservation).where(
            AssetReservation.id == reservation_id,
            AssetReservation.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if reservation is None:
        raise ReservationNotFoundError()
    return reservation


def create_reservation_for_tenant(
    db: Session,
    ctx: TenantContext,
    payload: CreateTenantReservationRequest,
) -> AssetReservation:
    """Create an active reservation strictly within the server-derived tenant."""
    ctx.require(PermissionCode.RENTAL_RESERVATION_WRITE)
    return _insert_active_reservation(
        db=db,
        tenant_id=ctx.tenant_id,
        asset_id=payload.asset_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
    )


def release_reservation_for_tenant(
    db: Session,
    ctx: TenantContext,
    reservation_id: UUID,
) -> AssetReservation:
    """Release an active reservation owned by the caller's tenant."""
    ctx.require(PermissionCode.RENTAL_RESERVATION_RELEASE)
    reservation = db.execute(
        select(AssetReservation)
        .where(
            AssetReservation.id == reservation_id,
            AssetReservation.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if reservation is None:
        raise ReservationNotFoundError()

    reservation.status = ReservationStatus.RELEASED.value
    db.commit()
    db.refresh(reservation)
    return reservation
