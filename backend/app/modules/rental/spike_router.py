from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.rental.schemas import CreateReservationRequest, ReservationResponse
from app.modules.rental.service import create_reservation

# Test-only router preserved for Phase 0 concurrency verification.
# MUST NOT be mounted in production create_app().
spike_router = APIRouter(prefix="/api/v1/spike", tags=["phase0-spike-test-only"])


@spike_router.post(
    "/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Phase 0 test-only reservation concurrency spike endpoint",
)
def create_spike_reservation(
    payload: CreateReservationRequest,
    db: Annotated[Session, Depends(get_db)],
) -> ReservationResponse:
    reservation = create_reservation(db=db, payload=payload)
    return ReservationResponse.model_validate(reservation)
