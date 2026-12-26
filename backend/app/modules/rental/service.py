from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AssetNotFoundError,
    InvalidReservationRangeError,
    ReservationConflictError,
    extract_pg_sqlstate,
)
from app.modules.rental.models import AssetReservation, RentalAsset, ReservationStatus
from app.modules.rental.schemas import CreateReservationRequest

PG_EXCLUSION_VIOLATION = "23P01"
PG_FOREIGN_KEY_VIOLATION = "23503"
PG_CHECK_VIOLATION = "23514"


def create_reservation(
    db: Session,
    payload: CreateReservationRequest,
) -> AssetReservation:
    """Create an active reservation relying on PostgreSQL's exclusion constraint.

    Transaction flow:
    1. Validate input range (defense-in-depth beyond Pydantic schema).
    2. Verify the target asset belongs to the requested tenant.
    3. Insert the active reservation within the session's transaction.
    4. Commit; rely on PostgreSQL exclusion constraint (SQLSTATE 23P01) for concurrency safety.
    5. Roll back immediately on IntegrityError and map to a safe domain error.
    """
    if payload.ends_at <= payload.starts_at:
        raise InvalidReservationRangeError()

    asset_id = db.execute(
        select(RentalAsset.id).where(
            RentalAsset.id == payload.asset_id,
            RentalAsset.tenant_id == payload.tenant_id,
        )
    ).scalar_one_or_none()

    if asset_id is None:
        raise AssetNotFoundError()

    reservation = AssetReservation(
        tenant_id=payload.tenant_id,
        asset_id=payload.asset_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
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
