from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.rental.schemas import CreateReservationRequest, ReservationResponse
from app.modules.rental.service import create_reservation

router = APIRouter(prefix="/api/v1/spike", tags=["phase0-spike"])


@router.post(
    "/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a spike rental reservation (Phase 0 internal verification only)",
)
def create_spike_reservation(
    payload: CreateReservationRequest,
    db: Annotated[Session, Depends(get_db)],
) -> ReservationResponse:
    """Create an active asset reservation.

    Uses a synchronous handler so FastAPI executes concurrent requests on separate
    worker threads, each with its own independent SQLAlchemy Session.
    """
    reservation = create_reservation(db=db, payload=payload)
    return ReservationResponse.model_validate(reservation)
