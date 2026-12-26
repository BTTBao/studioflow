from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AssetCodeConflictError,
    AssetNotFoundError,
    InvalidReservationRangeError,
    ReservationConflictError,
    ReservationNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import AssetReservation, RentalAsset, ReservationStatus
from app.modules.rental.schemas import (
    CreateAssetRequest,
    CreateReservationRequest,
    CreateTenantReservationRequest,
)
from app.modules.tenancy.context import TenantContext

PG_EXCLUSION_VIOLATION = "23P01"
PG_FOREIGN_KEY_VIOLATION = "23503"
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"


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
    asset = RentalAsset(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_code=payload.asset_code.strip(),
    )
    db.add(asset)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == PG_UNIQUE_VIOLATION:
            raise AssetCodeConflictError() from None
        raise
    db.refresh(asset)
    return asset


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
